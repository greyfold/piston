from pathlib import Path

import pytest

from conftest import annonce
from jobsearch import dossier
from jobsearch.moteur import FauxMoteur

ANALYSE = "## Angle proposé\nProduit et IA.\n## Écarts assumés\nAucun.\n"
CV = "# Camille Exemple\n## AI Product Manager\n- Led AI adoption for 300 employees\n- Launched e-commerce in 2 weeks\n"
LETTRE = "Note : anecdote P-03.\n---\nLausanne, le 24 octobre 2026\n\nDear Hiring Team,\n\nYour AI roadmap needs a product lead who can frame problems and drive adoption across teams.\n\nKind regards,\nCamille Exemple\n"
ENVOI = "## 0. Avant d'envoyer\n## 1. Formulaire\n## 2. Pièces\n## 3. Réponses aux questions standard\n## 4. Prétentions salariales\n## 5. Job-Room\n"


FluxFaux = FauxMoteur          # rend les pièces dans l'ordre, garde (tâche, message)
LANCER_FILE = dossier.lancer_file       # la vraie : conftest la remplace pendant les tests


@pytest.fixture
def isole(tmp_path, monkeypatch):
    monkeypatch.setattr(dossier, "DATA", tmp_path)
    monkeypatch.setattr(dossier, "contexte_fixe", lambda: "Preuves : 300 employés formés.")
    monkeypatch.setattr("jobsearch.apercu.en_pdf", lambda docx, langue="fr": None)   # Chrome : test à part
    return tmp_path


def test_dossier_complet(reg, isole):
    e = annonce(reg, entreprise="Exemple SA", titre="AI Product Manager", statut="retenue",
                texte="We are looking for an AI Product Manager to own the roadmap. " * 5, langue="en")
    c = FluxFaux([ANALYSE, CV, LETTRE, ENVOI])
    etat = dossier.produire(reg, e, c=c)
    d = dossier.etat(reg, e)
    noms = {p.name for p in (isole / "dossiers").iterdir().__next__().iterdir()}
    assert {"Annonce.md", "Analyse.md", "CV.md", "Lettre.md", "Envoi.md"} <= noms
    assert any(n.startswith("Camille-Exemple-CV-Exemple") and n.endswith(".docx") for n in noms)
    assert any(n.startswith("Camille-Exemple-Cover-Letter-") for n in noms)
    controles = {x["cq"][:5]: x for x in d["controles"]}
    assert controles["CQ-04"]["ok"] and controles["CQ-01"]["ok"] and controles["CQ-11"]["ok"]
    assert controles["CQ-07"]["ok"]                                   # « 300 » figure dans le profil
    f = reg.get(e)
    assert f["cv_genere"] and f["statut"] == "retenue"                                     # le dossier n'envoie rien
    assert c.appels[0][0].modele == "claude-opus-5-5" and c.appels[1][1].count("<analyse>") == 1
    assert c.appels[0][0].outils == [] and c.appels[0][0].contexte == "Preuves : 300 employés formés."
    assert etat in ("pret", "a_revoir")


def test_avancement_etape_par_etape(reg, isole):
    e = annonce(reg, statut="retenue", texte="We are looking for an AI Product Manager. " * 5, langue="en")
    vues = []
    c = FluxFaux([ANALYSE, CV, LETTRE, ENVOI])
    executer = c.executer
    c.executer = lambda t, m: (vues.append(dossier.etat(reg, e)["etape"]), executer(t, m))[1]
    dossier.produire(reg, e, c=c)
    assert vues == ["1/5 · analyse de l'annonce", "2/5 · CV adapté", "3/5 · lettre", "4/5 · fiche d'envoi"]
    assert dossier.etat(reg, e)["etape"] == "5/5 · Word, PDF et contrôles"
    assert dossier.libelle(dossier.etat(reg, e)).startswith("Dossier ")


def test_en_cours_trop_vieux_est_interrompu_et_rattrape(reg, isole):
    e = annonce(reg, statut="retenue", texte="x")
    dossier.demarrer(reg, e)
    d = dossier.etat(reg, e)
    assert d["etat"] == "en_cours" and dossier.libelle(d).startswith("Dossier en préparation · démarrage · depuis ")
    assert dossier.a_produire(reg) == []
    reg.cx.execute("UPDATE dossiers SET debut='2026-01-01 08:00' WHERE empreinte=?", (e,))
    assert dossier.etat(reg, e)["etat"] == "interrompu"
    assert [f["empreinte"] for f in dossier.a_produire(reg)] == [e]


def test_go_sans_texte_se_dit_au_clic(reg, isole):
    e = annonce(reg, statut="retenue", texte="")
    with pytest.raises(dossier.evaluation.EvaluationImpossible):
        dossier.produire_en_tache(e, reg)
    assert dossier.etat(reg, e) is None


def test_notification_quand_le_dossier_est_fait(reg, isole, monkeypatch, tmp_path):
    from jobsearch import notify
    from jobsearch.db import Registre
    e = annonce(reg, entreprise="JTI", titre="UX Manager", statut="retenue", texte="x")
    reg.commit()
    envoyees = []
    monkeypatch.setattr(dossier, "Registre", lambda: Registre(tmp_path / "test.db"))
    monkeypatch.setattr(dossier.moteur, "ouvrir", lambda: "moteur")
    monkeypatch.setattr(dossier, "produire", lambda r, emp, c=None: "a_revoir")
    monkeypatch.setattr(notify, "notifier", lambda titre, texte, urgent=False, **k: envoyees.append((titre, texte)))
    dossier.produire_en_tache(e, reg)
    assert dossier.etat(reg, e)["etat"] == "en_file" and dossier.LANCEMENTS
    dossier._ouvrier()
    assert envoyees == [("Dossier à revoir avant envoi", "JTI · UX Manager")]


def test_cv_trop_long_raccourci_jusqu_a_deux_pages(reg, isole, monkeypatch):
    e = annonce(reg, statut="retenue", texte="We are looking for an AI Product Manager. " * 5, langue="en")
    pages = [3, 2]                                          # rendu du CV : 3 pages, puis 2 après raccourci
    monkeypatch.setattr("jobsearch.apercu.en_pdf", lambda docx, langue="fr": docx)
    monkeypatch.setattr(dossier, "nombre_pages", lambda pdf: pages.pop(0))
    monkeypatch.setattr(dossier, "lignes_par_page", lambda pdf: [52, 55, 1])
    court = CV.replace("- Launched e-commerce in 2 weeks\n", "")
    c = FluxFaux([ANALYSE, CV, LETTRE, ENVOI, court])
    dossier.produire(reg, e, c=c)
    d = dossier.etat(reg, e)
    chemin = isole / "dossiers" / next((isole / "dossiers").iterdir()).name
    assert (chemin / "CV.md").read_text() == court and (chemin / "CV.3-pages.md").read_text() == CV
    assert {x["cq"]: x for x in d["controles"]}["CQ-13 CV sur 2 pages au plus"] == {
        "cq": "CQ-13 CV sur 2 pages au plus", "ok": True, "detail": "2 pages"}
    consigne = c.appels[4][1]
    assert "fait 3 pages" in consigne and "guide de CV de Harvard" in consigne
    assert "portent 1 ligne(s) : supprime 4 lignes entières du rendu, pas beaucoup plus" in consigne   # une ligne déborde
    assert any("CV raccourci · 3 → 2 pages" in j["texte"] for j in reg.journal(e))


def test_cv_toujours_trop_long_signale(reg, isole, monkeypatch):
    e = annonce(reg, statut="retenue", texte="We are looking for an AI Product Manager. " * 5, langue="en")
    monkeypatch.setattr("jobsearch.apercu.en_pdf", lambda docx, langue="fr": docx)
    monkeypatch.setattr(dossier, "nombre_pages", lambda pdf: 3)
    c = FluxFaux([ANALYSE, CV, LETTRE, ENVOI, CV, CV])
    assert dossier.produire(reg, e, c=c) == "a_revoir"
    assert len(c.appels) == 4 + dossier.RACCOURCIS_MAX                # deux raccourcis, pas davantage
    cq = {x["cq"][:5]: x for x in dossier.etat(reg, e)["controles"]}["CQ-13"]
    assert not cq["ok"] and cq["detail"] == "3 pages"


def test_aucune_ecriture_ouverte_pendant_les_appels_au_moteur(reg, isole, monkeypatch):
    # Deux dossiers en parallèle : le premier gardait la base verrouillée pendant son second
    # raccourci (journal écrit sans commit), le second échouait sur « database is locked ».
    e = annonce(reg, statut="retenue", texte="We are looking for an AI Product Manager. " * 5, langue="en")
    reg.commit()
    monkeypatch.setattr("jobsearch.apercu.en_pdf", lambda docx, langue="fr": docx)
    monkeypatch.setattr(dossier, "nombre_pages", lambda pdf: 3)
    ouvertes = []
    appel = dossier._appel
    monkeypatch.setattr(dossier, "_appel", lambda *a: ouvertes.append(reg.cx.in_transaction) or appel(*a))
    dossier.produire(reg, e, c=FluxFaux([ANALYSE, CV, LETTRE, ENVOI, CV, CV]))
    assert len(ouvertes) == 4 + dossier.RACCOURCIS_MAX and not any(ouvertes)


# 10.12 : « Refaire » sert à appliquer les règles actuelles ou un nouveau modèle, pas à changer le contenu.


def test_premier_dossier_sans_version_precedente(reg, isole):
    e = annonce(reg, statut="retenue", texte="We are looking for an AI Product Manager. " * 5, langue="en")
    c = FluxFaux([ANALYSE, CV, LETTRE, ENVOI])
    dossier.produire(reg, e, c=c)
    assert not any("_precedent>" in m or "pas pour en changer le contenu" in m for _, m in c.appels)
    assert not list(Path(dossier.etat(reg, e)["chemin"]).glob("*.avant-refaire.md"))


@pytest.mark.parametrize("autre_jour", [False, True])
def test_refaire_part_de_la_version_d_avant(reg, isole, monkeypatch, autre_jour):
    e = annonce(reg, statut="retenue", texte="We are looking for an AI Product Manager. " * 5, langue="en")
    dossier.produire(reg, e, c=FluxFaux([ANALYSE, CV, LETTRE, ENVOI]))
    avant = Path(dossier.etat(reg, e)["chemin"])
    if autre_jour:                                              # refait un autre jour : un nouveau dossier
        monkeypatch.setattr(dossier, "nom_dossier", lambda f: "2026-12-11 - refait")
    dossier.demarrer(reg, e)                                   # le clic sur Refaire
    dossier.demarrer(reg, e)                                   # puis la tâche : la copie n'est pas refaite
    nouveau = Path(dossier.etat(reg, e)["chemin"])
    assert (nouveau != avant) == autre_jour
    assert (nouveau / "CV.avant-refaire.md").read_text() == CV and (nouveau / "Analyse.avant-refaire.md").read_text() == ANALYSE
    c = FluxFaux([ANALYSE, CV.replace("2 weeks", "two weeks"), LETTRE, ENVOI])
    dossier.produire(reg, e, c=c)
    for (tache, message), piece, texte in zip(c.appels, ("analyse", "cv", "lettre", "envoi"), (ANALYSE, CV, None, None)):
        assert "<%s_precedent>" % piece in message and "pas pour en changer le contenu" in message
        assert "<tache>" in message and message.index("pas pour en changer") > message.index("<tache>")
        if texte:
            assert texte.strip() in message.split("<%s_precedent>" % piece)[1]
    assert "<cv_precedent>" not in c.appels[0][1] and "<analyse_precedent>" not in c.appels[1][1]
    assert (nouveau / "CV.avant-refaire.md").read_text() == CV                 # la version d'avant reste là
    assert "two weeks" in (nouveau / "CV.md").read_text()


def test_refaire_ecarte_la_copie_d_une_piece_disparue(reg, isole):
    e = annonce(reg, statut="retenue", texte="We are looking for an AI Product Manager. " * 5, langue="en")
    dossier.produire(reg, e, c=FluxFaux([ANALYSE, CV, LETTRE, ENVOI]))
    chemin = Path(dossier.etat(reg, e)["chemin"])
    dossier.demarrer(reg, e)
    reg.cx.execute("UPDATE dossiers SET etat='echec' WHERE empreinte=?", (e,))
    (chemin / "Lettre.md").unlink()                             # un dossier en échec sans lettre
    dossier.demarrer(reg, e)
    assert not (chemin / "Lettre.avant-refaire.md").exists() and (chemin / "CV.avant-refaire.md").exists()


# 10.12 : un nouveau modèle de CV s'applique aussi aux dossiers déjà écrits, pas encore envoyés, sans IA.


def _modele_du_cv(reg, e):
    from jobsearch import apercu
    f, d = reg.get(e), dossier.etat(reg, e)
    return apercu.modele_du_docx(Path(d["chemin"]) / dossier.nom_fichier(f, "cv"))


def test_remise_en_page_avec_le_nouveau_modele(reg, isole):
    from jobsearch import profil
    pret = annonce(reg, entreprise="Pret SA", statut="retenue", texte="We need an AI Product Manager. " * 5, langue="en")
    envoye = annonce(reg, entreprise="Envoye SA", statut="retenue", texte="We need an AI Product Manager. " * 5, langue="en")
    for e in (pret, envoye):
        dossier.produire(reg, e, c=FluxFaux([ANALYSE, CV, LETTRE, ENVOI]))
    reg.maj(envoye, statut="candidature")
    importe = annonce(reg, entreprise="Ancien SA", statut="retenue", texte="x")
    reg.cx.execute("INSERT INTO dossiers (empreinte, etat, chemin) VALUES (?, 'importe', ?)", (importe, str(isole)))
    assert dossier.a_remettre_en_page(reg) == [pret]                   # ni envoyé, ni repris de l'ancienne recherche
    assert _modele_du_cv(reg, pret) == "classique"
    profil.poser_modele_cv("moderne")
    cv = (Path(dossier.etat(reg, pret)["chemin"]) / "CV.md").read_text()
    assert dossier.remettre_en_page(reg, pret) in ("pret", "a_revoir")
    assert _modele_du_cv(reg, pret) == "moderne" and _modele_du_cv(reg, envoye) == "classique"
    assert (Path(dossier.etat(reg, pret)["chemin"]) / "CV.md").read_text() == cv            # le texte ne change pas
    assert any(j["texte"].startswith("CV remis en page · modèle Moderne") for j in reg.journal(pret))
    assert dossier.remettre_en_page(reg, envoye) is None


def test_remise_en_page_saute_un_dossier_en_preparation(reg, isole):
    e = annonce(reg, statut="retenue", texte="We need an AI Product Manager. " * 5, langue="en")
    dossier.produire(reg, e, c=FluxFaux([ANALYSE, CV, LETTRE, ENVOI]))
    dossier.demarrer(reg, e)                                           # « Refaire » vient d'être cliqué
    assert dossier.a_remettre_en_page(reg) == [] and dossier.remettre_en_page(reg, e) is None
    assert dossier.etat(reg, e)["etat"] == "en_cours"


def test_remise_en_page_en_tache_et_notification(reg, isole, monkeypatch, tmp_path):
    import threading
    from jobsearch import notify, profil
    from jobsearch.db import Registre
    bon = annonce(reg, entreprise="Bon SA", statut="retenue", texte="We need an AI Product Manager. " * 5, langue="en")
    casse = annonce(reg, entreprise="Casse SA", statut="retenue", texte="We need an AI Product Manager. " * 5, langue="en")
    for e in (bon, casse):
        dossier.produire(reg, e, c=FluxFaux([ANALYSE, CV, LETTRE, ENVOI]))
    (Path(dossier.etat(reg, casse)["chemin"]) / "Envoi.md").unlink()     # une pièce manquante : on passe au suivant
    reg.commit()
    assert dossier.remettre_en_page_en_tache(Registre(tmp_path / "vide.db")) == 0     # rien à faire, aucune tâche
    profil.poser_modele_cv("compact")
    envoyees = []
    monkeypatch.setattr(dossier, "Registre", lambda: Registre(tmp_path / "test.db"))
    monkeypatch.setattr(notify, "notifier", lambda titre, texte, **k: envoyees.append((titre, texte)))
    assert dossier.remettre_en_page_en_tache(reg) == 2
    for t in threading.enumerate():
        if t.name == "remise-en-page":
            t.join(10)
    assert envoyees and envoyees[0][0] == "CV remis en page" and envoyees[0][1].startswith("1 dossier avec le nouveau modèle")
    assert _modele_du_cv(reg, bon) == "compact" and _modele_du_cv(reg, casse) == "classique"


def test_harvard_dans_chaque_ecriture_du_cv():
    v = dossier._valeurs()
    for consigne in (dossier.pieces_a_ecrire()["cv"], dossier.RACCOURCIR % dict(v, pages=3, mots=1000, cible=800, debord=""),
                     dossier.REVISION % v):
        assert "guide de CV de Harvard" in consigne and "verbe d'action" in consigne
    assert "2 pages A4 au plus" in dossier.pieces_a_ecrire()["cv"]
    cv = dossier.pieces_a_ecrire()["cv"]
    assert "profil, expérience, compétences" in cv and "sans « je »" in cv and "de nationalité" in cv
    assert "Règles des guides de Harvard pour la lettre" in dossier.pieces_a_ecrire()["lettre"]
    assert "usage de l'IA" in dossier.pieces_a_ecrire()["envoi"]


def test_titre_sans_mention_de_genre():
    f = {"titre": "Website & UX Capability Manager (m/f/d)", "langue": "en"}
    pieces = {"cv": "# X\n## Website & UX Capability Manager\n", "lettre": "", "analyse": "## Angle proposé", "envoi": ""}
    cq = {x["cq"][:5]: x for x in dossier.controler(f, Path("."), pieces, 90, "")}
    assert cq["CQ-04"]["ok"]
    assert not dossier._titre_comparable("AI Lead") == dossier._titre_comparable("Data/AI Lead")


def test_format_du_cv_fige():
    cv = dossier.pieces_a_ecrire()["cv"]
    assert "**<employeur>** | <lieu> | MM.AAAA – MM.AAAA" in cv and "le séparateur est toujours « | »" in cv
    assert "toutes lettres suivies du sigle si elle l'écrit en toutes lettres" in cv


def test_mots_cles_en_gras_demandes_a_chaque_ecriture():
    v = dossier._valeurs()
    for consigne in (dossier.pieces_a_ecrire()["cv"], dossier.RACCOURCIR % dict(v, pages=3, mots=1000, cible=800, debord=""),
                     dossier.REVISION % v):
        assert "Mots-clés en gras" in consigne and "au plus deux passages par puce" in consigne
        assert "- <puce, ses termes clés pour l'annonce en **gras**>" in consigne
        assert "le gras seulement sur l'employeur" not in consigne.replace(
            "le gras seulement sur l'employeur, le nom des blocs de compétences et les termes clés", "")


@pytest.mark.parametrize("ligne, attendu", [
    # Puce : deux passages gardés, le troisième redevient du texte.
    ("- Piloté la **gestion de projet** et le **budget** avec **Jira**",
     "- Piloté la **gestion de projet** et le **budget** avec Jira"),
    # Une phrase entière en gras n'est plus un mot-clé.
    ("- **Conduit la migration complète du parc applicatif vers le nuage**",
     "- Conduit la migration complète du parc applicatif vers le nuage"),
    # Nom d'un bloc de compétences : gardé, et ne compte pas dans les deux passages.
    ("- **Outils :** **SAP**, **Power BI**, **Excel**", "- **Outils :** **SAP**, **Power BI**, Excel"),
    ("- **Outils** : SAP, Excel", "- **Outils** : SAP, Excel"),
    # Profil : trois passages.
    ("Spécialiste **UX** et **accessibilité**, **design system** et **recherche utilisateur**.",
     "Spécialiste **UX** et **accessibilité**, **design system** et recherche utilisateur."),
    # L'employeur, l'en-tête, les intitulés restent tels quels.
    ("**Employeur** | Lieu | 01.2022 – 12.2024", "**Employeur** | Lieu | 01.2022 – 12.2024"),
    ("## Expérience", "## Expérience"),
    # Un « ** » orphelin ne met pas la fin de la ligne en gras ; aucun mot n'est perdu.
    ("- Lancé le **service en ligne", "- Lancé le service en ligne"),
    ("- **Métier :** conseil, **vente", "- **Métier :** conseil, vente"),
    ("- ****", "- "),
    ("", ""),
])
def test_doser_gras(ligne, attendu):
    assert dossier.doser_gras(ligne) == attendu


def test_mots_cles_en_gras_dans_le_word(isole):
    from docx import Document
    cv = ("# Camille Exemple\n## Product Manager\nRue 1 | +41 79 000 00 00 | c@exemple.ch\n## Profil\n"
          "Product manager orienté **adoption de l'IA**.\n## Expérience\n### Product Manager\n"
          "**Employeur** | Lausanne | 01.2022 – 12.2024\n- Mené l'**adoption de l'IA** auprès de 300 personnes, "
          "en **gestion du changement**, avec **Jira**\n## Compétences\n- **Outils :** Jira, Figma\n")
    cible = isole / "cv.docx"
    dossier.rendre_docx(cv, cible, "cv")
    gras = [r.text for p in Document(str(cible)).paragraphs for r in p.runs if r.bold]
    assert gras == ["adoption de l'IA", "Employeur", "adoption de l'IA", "gestion du changement", "Outils :"]
    texte = "\n".join(p.text for p in Document(str(cible)).paragraphs)
    assert "**" not in texte and "avec Jira" in texte
    # La lettre n'est pas dosée : son texte est rendu tel quel.
    lettre = isole / "lettre.docx"
    dossier.rendre_docx("Note\n---\nUn **a** **b** **c** d", lettre, "lettre")
    assert [r.text for p in Document(str(lettre)).paragraphs for r in p.runs if r.bold] == ["a", "b", "c"]


def test_le_gras_ne_change_pas_la_mesure_des_mots_cles():
    from jobsearch.motscles import analyser
    annonce_ = ("Nous cherchons un product manager. Vos missions : gestion de projet, gestion de projet agile, "
                "adoption de l'IA, adoption de l'IA auprès des équipes, conduite du changement.")
    cv = "## Profil\nGestion de projet et adoption de l'IA, conduite du changement.\n"
    cv_gras = "## Profil\n**Gestion de projet** et **adoption de l'IA**, **conduite du changement**.\n"
    assert analyser(cv, annonce_)["taux"] == analyser(cv_gras, annonce_)["taux"]


def test_nombre_pages(tmp_path):
    pdf = tmp_path / "x.pdf"
    pdf.write_bytes(b"<< /Type /Pages /Count 2 >> << /Type /Page >> << /Type/Page >>")
    assert dossier.nombre_pages(pdf) == 2 and dossier.nombre_pages(None) is None


def test_controle_tiret_cadratin_et_titre(reg, isole):
    e = annonce(reg, entreprise="Exemple SA", titre="Head of Product", statut="retenue", texte="Texte. " * 50)
    dossier.produire(reg, e, c=FluxFaux([ANALYSE, CV.replace("AI Product Manager", "Product Lead — AI"), LETTRE, ENVOI]))
    controles = {x["cq"][:5]: x for x in dossier.etat(reg, e)["controles"]}
    assert not controles["CQ-02"]["ok"] and not controles["CQ-04"]["ok"]
    assert dossier.etat(reg, e)["etat"] == "a_revoir"


def test_sans_texte_pas_de_dossier(reg, isole):
    e = annonce(reg, statut="retenue", texte="")
    with pytest.raises(Exception):
        dossier.produire(reg, e, c=FluxFaux([]))


def test_chiffres_sans_preuve():
    assert dossier._chiffres_sans_preuve("Formé 300 collègues, 45 % de gain, en 2024", "300 collègues") == ["45 %"]
    lettre = "Service des ressources humaines\nRue de l'Exemple 1\n1400 Exempleville\n\nJ'ai géré 1400 tickets."
    assert dossier._chiffres_sans_preuve(lettre, "Profil.") == ["1400"]      # l'adresse oui, la phrase non


def test_cq07_accepte_un_chiffre_de_l_annonce(tmp_path):
    """« plus de 300 professionnels » vient de l'annonce : pas inventé. Un chiffre absent des deux l'est."""
    f = {"titre": "Chef de projet", "entreprise": "Exemple SA", "langue": "fr",
         "texte": "Notre équipe de plus de 300 professionnels."}
    pieces = {"cv": "## Chef de projet\n", "lettre": "Votre équipe de plus de 300 professionnels, et 45 % de gain.",
              "analyse": "## Angle proposé\n", "envoi": ""}
    cq = {x["cq"][:5]: x for x in dossier.controler(f, tmp_path, pieces, 90, "Profil sans chiffre.")}
    assert not cq["CQ-07"]["ok"] and cq["CQ-07"]["detail"] == "45 %"


def test_a_produire(reg, isole):
    e = annonce(reg, statut="retenue", texte="x")
    annonce(reg, entreprise="Autre", statut="retenue", texte="x", cv_genere=True)
    assert [f["empreinte"] for f in dossier.a_produire(reg)] == [e]


def test_sans_texte_attend_la_personne_au_lieu_d_echouer_chaque_matin(reg, isole):
    """16.12 : trois annonces Indeed retenues sans texte échouaient à chaque passage du matin."""
    e = annonce(reg, statut="retenue", texte="x")
    vide = annonce(reg, entreprise="Indeed SA", statut="retenue", texte="", sources=["indeed"])
    assert [f["empreinte"] for f in dossier.a_produire(reg)] == [e]
    assert [f["empreinte"] for f in dossier.en_attente_du_texte(reg)] == [vide]
    with pytest.raises(dossier.evaluation.EvaluationImpossible, match="Coller le texte"):
        dossier.produire_en_tache(vide, reg)


def test_revision_du_cv_avec_mots_coches(reg, isole):
    e = annonce(reg, entreprise="Exemple SA", titre="AI Product Manager", statut="retenue",
                texte="We need machine learning and stakeholder management skills. " * 5, langue="en")
    dossier.produire(reg, e, c=FluxFaux([ANALYSE, CV, LETTRE, ENVOI]))
    nouveau = CV + "- Stakeholder management across business units\n"
    c = FluxFaux([nouveau])
    assert dossier.reviser_cv(reg, e, ["stakeholder management"], "vrai chez Eaton", c=c) in ("pret", "a_revoir")
    chemin = dossier.etat(reg, e)["chemin"]
    import os
    assert "Stakeholder management" in open(os.path.join(chemin, "CV.md")).read()
    assert any(n.startswith("CV.avant-") for n in os.listdir(chemin))           # l'ancienne version reste
    envoye = c.appels[0][1]
    assert "stakeholder management" in envoye and "vrai chez Eaton" in envoye
    with pytest.raises(Exception):
        dossier.reviser_cv(reg, e, [], c=FluxFaux([]))


def test_apercu_word_en_page_a4(isole):
    from jobsearch import apercu
    cible = isole / "cv.docx"
    dossier.rendre_docx(CV, cible, "cv")
    h = apercu.docx_en_html(cible, "en")
    assert 'class="feuille"' in h and "AI Product Manager" in h and "<li>" in h and "• " not in h
    assert '<html lang="en">' in h


def test_apercu_pdf_page_par_page(isole):
    """Un PDF s'affiche une page à la fois, en image : la taille de chaque page, puis chacune en PNG."""
    import pypdf
    from jobsearch import apercu
    w = pypdf.PdfWriter()
    w.add_blank_page(595, 842)
    w.add_blank_page(595, 842)
    cible = isole / "cv.pdf"
    with open(cible, "wb") as fh:
        w.write(fh)
    assert apercu.pages_pdf(cible) == ((595, 842), (595, 842))
    png = apercu.page_png(cible, 1)
    assert png.startswith(b"\x89PNG\r\n\x1a\n") and b"IEND" in png[-12:]
    largeur, hauteur = int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")
    assert abs(largeur - apercu.LARGEUR_PAGE) <= 1 and abs(hauteur / largeur - 842 / 595) < .01
    assert apercu.page_png(cible, 2) is None


def test_motscles_ignore_marque_et_pronoms():
    from jobsearch.motscles import a_ignorer
    ig = a_ignorer("Banque Cantonale de Fribourg (BCF)")
    assert {"bcf", "fribourg", "vous", "vos missions"} <= ig


def test_lettre_datee_du_jour_puis_figee_a_l_envoi(reg, isole):
    import datetime as dt
    from jobsearch import actions
    from jobsearch.lettre import date_du_docx
    e = annonce(reg, entreprise="Exemple SA", titre="AI Product Manager", statut="retenue",
                texte="Texte de l'annonce. " * 20, langue="fr")
    lettre = "Note.\n---\n\nLausanne, novembre 2026\n\n**Objet** : candidature\n\nMadame, Monsieur,\n"
    dossier.produire(reg, e, c=FluxFaux([ANALYSE, CV, lettre, ENVOI]))
    chemin = dossier.etat(reg, e)["chemin"]
    import os
    docx = os.path.join(chemin, dossier.nom_fichier(reg.get(e), "lettre"))
    auj = dt.date.today()
    assert "Lausanne, le %s" % (auj.day if auj.day > 1 else "1er") in open(os.path.join(chemin, "Lettre.md")).read()
    assert date_du_docx(docx).startswith("Lausanne, le ")
    actions.appliquer(reg, e, "candidature", {"date": "2026-10-20", "canal": "portail"})
    assert dossier.mettre_a_date(reg, e) == dt.date(2026, 10, 20)
    assert date_du_docx(docx) == "Lausanne, le 20 octobre 2026"
    assert dossier.mettre_a_date(reg, e) == dt.date(2026, 10, 20)        # figée : ne bouge plus


def test_lettres_datees_d_avance_et_pdf_rate_refait(reg, isole, monkeypatch):
    """L'échéance du jour date les lettres (l'onglet Dossier n'attend plus le PDF de la VM) ; un PDF que
    la VM n'a pas pu faire est refait à la lecture suivante, même si la date n'a pas bougé."""
    e = annonce(reg, entreprise="Exemple SA", titre="AI Product Manager", statut="retenue",
                texte="Texte de l'annonce. " * 20, langue="fr")
    lettre = "Note.\n---\n\nLausanne, novembre 2026\n\n**Objet** : candidature\n\nMadame, Monsieur,\n"
    dossier.produire(reg, e, c=FluxFaux([ANALYSE, CV, lettre, ENVOI]))
    docx = Path(dossier.etat(reg, e)["chemin"]) / dossier.nom_fichier(reg.get(e), "lettre")
    assert dossier.pdf_en_retard(docx)                                   # VM éteinte : pas de PDF
    assert dossier.dater_lettres(reg) == {"lettres": 1, "pdf_en_retard": 1, "erreurs": 0}
    faits = []
    monkeypatch.setattr("jobsearch.apercu.en_pdf", lambda d, langue="fr": faits.append(d) or d.with_suffix(".pdf").write_bytes(b"%PDF"))
    assert dossier.dater_lettres(reg) == {"lettres": 1, "pdf_en_retard": 0, "erreurs": 0}
    assert faits == [docx]
    dossier.dater_lettres(reg)
    assert faits == [docx]                                               # à jour : rien à refaire


def test_date_avec_mois_accentue_reconnue_et_non_doublee():
    # 1.12 : « Lausanne, le 1er décembre 2026 » n'était pas reconnu, une seconde date s'ajoutait.
    import datetime as dt
    from jobsearch.lettre import dater_markdown, est_ligne_date
    for l in ("Lausanne, le 1er décembre 2026", "Genève, le 3 février 2027", "Lausanne, le 14 août 2026",
              "Zürich, 3. März 2027", "Lausanne, le 1er decembre 2026"):
        assert est_ligne_date(l), l
    texte = "Note.\n---\nExpéditeur\n\nLausanne, le 1er décembre 2026\n\nObjet\n"
    sortie = dater_markdown(texte, dt.date(2027, 2, 3))
    assert sortie.count("Lausanne, le") == 1
    assert "Lausanne, le 3 février 2027" in sortie


def test_ligne_date_reconnue_tous_les_mois():
    # Mois accentués (décembre, février, août, März) compris : sinon la lettre n'est plus redatée ce mois-là.
    import datetime as dt
    from jobsearch import lettre
    for langue in ("fr", "en", "de"):
        for mois in range(1, 13):
            for jour in (1, 15):
                ligne = lettre.ligne_date("Ville", dt.date(2026, mois, jour), langue)
                assert lettre.est_ligne_date(ligne), ligne
                assert lettre.nouvelle_ligne(ligne, dt.date(2027, 1, 2), langue).startswith("Ville, ")


# --- Reprise à la réouverture de l'application --------------------------------------------


@pytest.fixture
def reprise(reg, isole, monkeypatch, tmp_path):
    """Le fil de reprise ouvre sa propre connexion à la base de test ; les notifications sont gardées."""
    import threading
    from jobsearch import notify
    from jobsearch.db import Registre
    envoyees = []
    monkeypatch.setattr(dossier, "Registre", lambda: Registre(tmp_path / "test.db"))
    monkeypatch.setattr(notify, "notifier", lambda titre, texte, urgent=False, **k: envoyees.append(titre))

    def attendre():
        for t in threading.enumerate():
            if t.name.startswith("dossier-"):
                t.join(10)
        reg.cx.rollback()                       # relire ce que le fil a écrit
    return envoyees, attendre


def test_reprise_garde_les_pieces_deja_ecrites(reg, isole, monkeypatch, reprise):
    envoyees, attendre = reprise
    e = annonce(reg, entreprise="Exemple SA", statut="retenue",
                texte="We are looking for an AI Product Manager. " * 5, langue="en")
    _, chemin = dossier.demarrer(reg, e)                  # l'application est quittée après deux pièces
    (chemin / "Analyse.md").write_text(ANALYSE, encoding="utf-8")
    (chemin / "CV.md").write_text(CV, encoding="utf-8")
    reg.commit()
    c = FluxFaux([LETTRE, ENVOI])
    monkeypatch.setattr(dossier.moteur, "ouvrir", lambda: c)
    assert dossier.reprendre(reg) == [e]
    attendre()
    assert len(c.appels) == 2 and "<cv>" in c.appels[0][1]          # seules la lettre et la fiche sont écrites
    assert (chemin / "CV.md").read_text(encoding="utf-8") == CV
    assert dossier.etat(reg, e)["etat"] in ("pret", "a_revoir")
    assert envoyees and envoyees[0].endswith(" · repris")
    assert any("repris après l'arrêt" in j["texte"] for j in reg.journal(e))


def test_reprise_ne_garde_pas_une_piece_d_avant_le_debut(reg, isole):
    import os
    e = annonce(reg, statut="retenue", texte="x")
    _, chemin = dossier.demarrer(reg, e)
    (chemin / "Analyse.md").write_text(ANALYSE, encoding="utf-8")
    (chemin / "CV.md").write_text(CV, encoding="utf-8")
    vieux = (chemin / "CV.md").stat().st_mtime - 3600 * 24
    os.utime(chemin / "Analyse.md", (vieux, vieux))         # d'une préparation précédente : refaite
    assert dossier._deja_ecrites(reg, e) == {}
    (chemin / "Analyse.md").write_text("", encoding="utf-8")
    assert dossier._deja_ecrites(reg, e) == {}              # une pièce vide se réécrit


def test_reprise_attend_l_ia_puis_renonce(reg, isole, monkeypatch, reprise):
    envoyees, attendre = reprise
    e = annonce(reg, statut="retenue", texte="x")
    dossier.demarrer(reg, e)
    vu = []

    def absent():
        vu.append(1)
        raise dossier.moteur.MoteurImpossible("VM éteinte")
    monkeypatch.setattr(dossier.moteur, "ouvrir", absent)
    assert dossier.reprendre(reg, attente_s=0.2, pause_s=0.05) == [e]
    attendre()
    d = dossier.etat(reg, e)
    assert len(vu) >= 2                                     # l'application a réessayé
    assert d["etat"] == "echec" and "reprise impossible : VM éteinte" in d["erreur"]
    assert envoyees == ["Dossier en échec"]


def test_un_dossier_prepare_ailleurs_n_est_pas_repris(reg, isole, monkeypatch):
    from jobsearch import hote
    e = annonce(reg, statut="retenue", texte="x")
    dossier.demarrer(reg, e)
    reg.commit()
    monkeypatch.setattr(dossier.moteur, "ouvrir", lambda: pytest.fail("le passage le prépare déjà"))
    with hote.verrou(isole / "verrous" / ("dossier-%s.lock" % e)) as pris:
        assert pris
        assert dossier.reprendre(reg) == []
        with pytest.raises(dossier.DossierOccupe):
            dossier.produire(reg, e, c=FluxFaux([]))
    assert dossier.etat(reg, e)["etat"] == "en_cours"       # ni en échec, ni recommencé


def test_revision_interrompue_est_refinie(reg, isole, monkeypatch, reprise):
    _, attendre = reprise
    e = annonce(reg, statut="retenue", texte="x")
    dossier.demarrer(reg, e)
    reg.cx.execute("UPDATE dossiers SET etape=? WHERE empreinte=?", (dossier.ETAPE_REVISION, e))
    reg.commit()
    finis = []
    monkeypatch.setattr(dossier.moteur, "ouvrir", lambda: "moteur")
    monkeypatch.setattr(dossier, "finir", lambda r, emp, c=None: finis.append((emp, c)) or "pret")
    monkeypatch.setattr(dossier, "_produire", lambda *a: pytest.fail("la révision ne réécrit pas tout le dossier"))
    assert dossier.reprendre(reg) == [e]
    assert dossier.etat(reg, e)["etape"] == dossier.ETAPE_REVISION
    attendre()
    assert finis == [(e, "moteur")]


def test_rien_a_reprendre(reg, isole):
    e = annonce(reg, statut="retenue", texte="We are looking for an AI Product Manager. " * 5, langue="en")
    dossier.produire(reg, e, c=FluxFaux([ANALYSE, CV, LETTRE, ENVOI]))
    assert dossier.reprendre(reg) == []


# --- File des dossiers : l'un après l'autre, quand l'IA répond -------------------------------


@pytest.fixture
def file_(reg, isole, monkeypatch, tmp_path):
    """L'ouvrier de la file tourne dans le test même, sur la base de test ; les notifications sont gardées."""
    from jobsearch import notify
    from jobsearch.db import Registre
    envoyees = []
    monkeypatch.setattr(dossier, "Registre", lambda: Registre(tmp_path / "test.db"))
    monkeypatch.setattr(notify, "notifier", lambda titre, texte, urgent=False, **k: envoyees.append((titre, texte)))
    return envoyees


def test_go_met_en_file_et_la_file_prepare_dans_l_ordre(reg, file_, monkeypatch):
    emps = [annonce(reg, entreprise="Employeur %d" % i, titre="Chef de projet", statut="retenue", texte="x")
            for i in range(3)]
    for e in emps:
        dossier.produire_en_tache(e, reg)
    assert [dossier.etat(reg, e)["etat"] for e in emps] == ["en_file"] * 3
    assert dossier.file_attente(reg) == emps and len(dossier.LANCEMENTS) == 3
    assert [dossier.libelle(dossier.etat(reg, e)) for e in emps] == [
        "Dossier en file d'attente · le prochain", "Dossier en file d'attente · 1 avant lui",
        "Dossier en file d'attente · 2 avant lui"]
    assert dossier.mettre_en_file(reg, emps[0]) is False           # pas deux fois dans la file
    monkeypatch.setattr(dossier.moteur, "ouvrir", lambda: "moteur")
    ordre = []

    def produire(r, emp, c=None):
        assert c == "moteur" and dossier.file_attente(r) == emps[len(ordre):]   # un seul à la fois, dans l'ordre
        ordre.append(emp)
        r.cx.execute("UPDATE dossiers SET etat='pret' WHERE empreinte=?", (emp,))
        r.commit()
        return "pret"
    monkeypatch.setattr(dossier, "produire", produire)
    dossier._ouvrier()
    reg.cx.rollback()
    assert ordre == emps and dossier.file_attente(reg) == []
    assert [t for t, _ in file_] == ["Dossier prêt"] * 3


def test_la_file_attend_que_la_machine_virtuelle_ait_demarre(reg, file_, monkeypatch):
    e = annonce(reg, statut="retenue", texte="x")
    dossier.produire_en_tache(e, reg)
    essais = []

    def ouvrir():
        essais.append(dossier.etat(reg, e)["etape"])
        if len(essais) < 3:
            raise dossier.moteur.MoteurImpossible("la machine virtuelle démarre encore (58 %, encore environ 1 min)")
        return "moteur"
    monkeypatch.setattr(dossier.moteur, "ouvrir", ouvrir)
    monkeypatch.setattr(dossier, "produire", lambda r, emp, c=None: "pret")
    dossier._ouvrier(attente_s=5, pause_s=0.01)
    assert len(essais) == 3 and essais[0] == dossier.ETAPE_ATTENTE_IA     # pas d'échec pendant le démarrage
    assert [t for t, _ in file_] == ["Dossier prêt"]
    d = {"etat": "en_file", "etape": dossier.ETAPE_ATTENTE_IA}
    assert dossier.libelle(d) == "Dossier en attente de l'IA : il commence dès que la machine virtuelle répond"


def test_la_file_renonce_quand_l_ia_ne_repond_pas_a_temps(reg, file_, monkeypatch):
    emps = [annonce(reg, entreprise="Employeur %d" % i, statut="retenue", texte="x") for i in range(2)]
    for e in emps:
        dossier.produire_en_tache(e, reg)

    def absent():
        raise dossier.moteur.MoteurImpossible("la machine virtuelle démarre encore")
    monkeypatch.setattr(dossier.moteur, "ouvrir", absent)
    monkeypatch.setattr(dossier, "produire", lambda *a, **k: pytest.fail("aucun dossier sans IA"))
    dossier._ouvrier(attente_s=0.1, pause_s=0.02)
    reg.cx.rollback()
    for e in emps:
        d = dossier.etat(reg, e)
        assert d["etat"] == "echec" and d["erreur"] == "l'IA n'a pas répondu en 0.1 s : la machine virtuelle démarre encore"
        assert any("dossier en échec · l'IA n'a pas répondu" in j["texte"] for j in reg.journal(e))
    assert [t for t, _ in file_] == ["Dossier en échec"] * 2
    assert dossier.ATTENTE_IA_MIN == 15
    dossier.produire_en_tache(emps[0], reg)                        # « Refaire » le remet dans la file
    assert dossier.etat(reg, emps[0])["etat"] == "en_file" and dossier.etat(reg, emps[0])["erreur"] is None


def test_un_dossier_refait_garde_ses_pieces_jusqu_a_son_tour(reg, isole):
    e = annonce(reg, statut="retenue", texte="We are looking for an AI Product Manager. " * 5, langue="en")
    dossier.produire(reg, e, c=FluxFaux([ANALYSE, CV, LETTRE, ENVOI]))
    avant = dossier.etat(reg, e)["chemin"]
    dossier.produire_en_tache(e, reg)
    d = dossier.etat(reg, e)
    assert d["etat"] == "en_file" and d["chemin"] == avant and (Path(avant) / "CV.md").exists()
    assert dossier.mettre_a_date(reg, e) is None and dossier.a_produire(reg) == []
    dossier.demarrer(reg, e)                                        # son tour : la version d'avant est gardée
    assert (Path(dossier.etat(reg, e)["chemin"]) / (dossier.PRECEDENTE % "CV")).read_text(encoding="utf-8") == CV


def test_un_dossier_en_preparation_n_entre_pas_dans_la_file(reg, isole):
    e = annonce(reg, statut="retenue", texte="x")
    dossier.demarrer(reg, e)
    assert dossier.mettre_en_file(reg, e) is False and dossier.etat(reg, e)["etat"] == "en_cours"
    with pytest.raises(dossier.evaluation.EvaluationImpossible):
        dossier.mettre_en_file(reg, "inconnue")


def test_au_demarrage_les_dossiers_a_faire_entrent_dans_la_file(reg, isole):
    a_faire = annonce(reg, entreprise="A", statut="retenue", texte="x")
    sans_texte = annonce(reg, entreprise="B", statut="retenue", texte="")
    fait = annonce(reg, entreprise="C", statut="retenue", texte="x")
    dossier.produire(reg, fait, c=FluxFaux([ANALYSE, CV, LETTRE, ENVOI]))
    echoue = annonce(reg, entreprise="D", statut="retenue", texte="x")
    reg.cx.execute("INSERT INTO dossiers (empreinte, etat, erreur) VALUES (?, 'echec', 'quota')", (echoue,))
    pas_retenue = annonce(reg, entreprise="E", statut="nouvelle", texte="x")
    assert [f["empreinte"] for f in dossier.a_faire(reg)] == [a_faire, sans_texte]
    assert dossier.remplir_file(reg) == 1
    assert dossier.file_attente(reg) == [a_faire] and dossier.LANCEMENTS
    assert dossier.etat(reg, sans_texte) is None and dossier.etat(reg, echoue)["etat"] == "echec"
    assert dossier.etat(reg, pas_retenue) is None
    assert dossier.remplir_file(reg) == 0                           # déjà dans la file


def test_la_file_se_relance_a_vide_sans_rien_lancer(reg, isole):
    annonce(reg, statut="nouvelle", texte="x")
    assert dossier.remplir_file(reg) == 0 and dossier.LANCEMENTS == []


def test_un_dossier_en_file_se_dit_sur_aujourd_hui(reg, isole):
    from jobsearch import agent_claude
    e = annonce(reg, statut="retenue", texte="x")
    dossier.produire_en_tache(e, reg)
    st = agent_claude.statut_postulation(reg.get(e), dossier.etat(reg, e))
    assert (st["cle"], st["puce"], st["active"]) == ("dossier_en_file", "en file", True)


def test_l_ouvrier_tourne_en_arriere_plan_et_ne_se_double_pas(reg, file_, monkeypatch):
    import threading
    e = annonce(reg, statut="retenue", texte="x")
    dossier.mettre_en_file(reg, e)
    feu = threading.Event()
    monkeypatch.setattr(dossier.moteur, "ouvrir", lambda: feu.wait(5) and "moteur")
    monkeypatch.setattr(dossier, "produire", lambda r, emp, c=None: "pret")
    fil = LANCER_FILE()
    assert fil.name == "dossier-file" and LANCER_FILE() is fil      # un seul ouvrier dans le processus
    feu.set()
    fil.join(5)
    assert not fil.is_alive() and [t for t, _ in file_] == ["Dossier prêt"]


def test_en_tete_du_cv_sur_plusieurs_lignes_en_deux_paragraphes(tmp_path):
    """L'en-tête du CV écrit ligne par ligne : l'adresse en un paragraphe, les moyens de joindre la personne en un
    autre, chacun à lignes simples ; l'en-tête sur une ligne et le reste du CV ne changent pas."""
    from docx import Document
    from jobsearch import apercu
    cv = ("# Camille Exemple\n## Cheffe de projet\nRue 1\n\n1000 Ville\n\n+41 21 000 00 00\n\ncamille@exemple.ch\n\n"
          "www.exemple.ch\nexemple.ch/portfolio\nlinkedin.com/in/exemple/\n## Profil\nUne ligne.\nDeux lignes.\n")
    cible = tmp_path / "cv.docx"
    dossier.rendre_docx(cv, cible, "cv", photo=False)
    assert [p.text for p in Document(str(cible)).paragraphs] == [
        "Camille Exemple", "Cheffe de projet", "Rue 1\n1000 Ville",
        "+41 21 000 00 00\ncamille@exemple.ch\nwww.exemple.ch\nexemple.ch/portfolio\nlinkedin.com/in/exemple/",
        "Profil", "Une ligne.", "Deux lignes."]
    assert "<p>Rue 1<br />1000 Ville</p>" in apercu.docx_en_html(cible)
    dossier.rendre_docx("# A\n## B\nRue 1, 1000 Ville | +41 21 000 00 00 | a@b.ch\n## Profil\nX\n", cible, "cv", photo=False)
    assert [p.text for p in Document(str(cible)).paragraphs][2] == "Rue 1, 1000 Ville | +41 21 000 00 00 | a@b.ch"
    dossier.rendre_docx("Lausanne, le 1er mars 2026\nRue 1\n+41 21 000 00 00\n", cible, "lettre")   # sous la date : ligne à ligne
    assert len(Document(str(cible)).paragraphs) == 3
    dossier.rendre_docx("Sans date\nRue 1\n", cible, "lettre")                              # sans date : rien de regroupé
    assert len(Document(str(cible)).paragraphs) == 2


@pytest.mark.parametrize("ligne, genre", [
    ("+41 21 000 00 00", "contact"), ("camille@exemple.ch", "contact"), ("www.exemple.ch", "contact"),
    ("exemple.ch", "contact"), ("linkedin.com/in/exemple/", "contact"), ("https://exemple.ch/x", "contact"),
    ("Rue du Lac 12", "adresse"), ("1000 Lausanne", "adresse"), ("Case postale 12, 1000 Lausanne", "adresse"),
])
def test_genre_d_une_ligne_d_en_tete(ligne, genre):
    assert dossier.genre_entete(ligne) == genre


IDENTITE = {"prenom": "Camille", "nom": "Exemple", "adresse": "Rue du Lac 1", "npa": "1000", "ville": "Lausanne",
            "telephone": "+41 79 000 00 00", "email": "camille@exemple.ch", "site": "exemple.ch"}


def test_la_lettre_recoit_l_adresse_de_la_personne_et_celle_de_l_employeur(tmp_path):
    from docx import Document
    from jobsearch import lettre
    f = {"entreprise": "Employeur SA", "lieu": "Morges VD",
         "extra": {"adresse_employeur": {"rue": "Avenue de la Gare", "numero": "12", "npa": "1110", "ville": "Morges"}}}
    texte = "Note.\n---\n\nMorges, le 3 mars 2026\n\nMadame, Monsieur,\n\nTexte de 4500 mots.\n"
    pose = lettre.poser_entetes(texte, f, IDENTITE)
    assert pose == ("Note.\n---\n\nCamille Exemple\nRue du Lac 1\n1000 Lausanne\n+41 79 000 00 00\ncamille@exemple.ch\n\n"
                    "Employeur SA\nAvenue de la Gare 12\n1110 Morges\n\nMorges, le 3 mars 2026\n\nMadame, Monsieur,\n\n"
                    "Texte de 4500 mots.\n")
    assert lettre.poser_entetes(pose, f, IDENTITE) == pose                     # déjà là : rien ne change
    ecrite = "Note.\n---\nA. Autre\nRue 2\n\nMorges, le 3 mars 2026\n"
    assert lettre.poser_entetes(ecrite, f, IDENTITE) == ecrite                 # ce qu'on a écrit au-dessus reste
    assert lettre.poser_entetes("Sans date.\n", f, IDENTITE) == "Sans date.\n"
    # Sans adresse connue : le nom de l'employeur et la localité de l'annonce
    assert lettre.destinataire({"entreprise": "Employeur SA", "lieu": "Morges VD, Suisse"}) == ["Employeur SA", "Morges"]
    assert lettre.expediteur({}) == [] and lettre.sans_entetes(pose.split("---", 1)[1]).startswith("Morges, le 3 mars 2026")
    # Le Word : un paragraphe par bloc d'adresse, à lignes simples
    cible = tmp_path / "lettre.docx"
    dossier.rendre_docx(pose, cible, "lettre")
    assert [p.text for p in Document(str(cible)).paragraphs][:4] == [
        "Camille Exemple\nRue du Lac 1\n1000 Lausanne\n+41 79 000 00 00\ncamille@exemple.ch",
        "Employeur SA\nAvenue de la Gare 12\n1110 Morges", "Morges, le 3 mars 2026", "Madame, Monsieur,"]


def test_bloc_employeur_complete_quand_son_adresse_arrive():
    from jobsearch import lettre
    f = {"entreprise": "Employeur SA", "lieu": "Morges VD"}
    provisoire = lettre.poser_entetes("Note.\n---\nMorges, le 3 mars 2026\nTexte\n", f, IDENTITE)
    assert "\n\nEmployeur SA\nMorges\n\nMorges, le 3 mars 2026" in provisoire
    f["extra"] = {"adresse_employeur": {"rue": "Avenue de la Gare", "numero": "12", "npa": "1110", "ville": "Morges"}}
    complet = lettre.poser_entetes(provisoire, f, IDENTITE)
    assert "\n\nEmployeur SA\nAvenue de la Gare 12\n1110 Morges\n\nMorges, le 3 mars 2026" in complet
    assert lettre.poser_entetes(complet, f, IDENTITE) == complet
    corrige = complet.replace("Avenue de la Gare 12", "Case postale 5")                    # corrigé à la main : reste
    assert lettre.poser_entetes(corrige, f, IDENTITE) == corrige


FR_ANNONCE = "Nous recherchons une cheffe de projet pour piloter la transformation numérique de nos services. " * 5
# Assez longs pour que leur langue se détecte (prefilter.langue) : le contrôle CQ-05 juge alors vraiment.
EN = "- I have led the teams and the roadmap for our products with the people of the company and their clients\n"
CV_EN, LETTRE_EN = CV + EN * 4, LETTRE.replace("Kind regards", EN * 4 + "Kind regards")


def test_langue_du_dossier_choisie_puis_effacee(reg, isole):
    """La langue du dossier : celle de l'annonce par défaut, celle choisie ensuite ; la langue de l'annonce ou une
    valeur vide efface le choix ; une langue inconnue ou une annonce introuvable est refusée."""
    e = annonce(reg, statut="retenue", texte=FR_ANNONCE, langue="fr")
    assert dossier.langue_dossier(reg.get(e)) == "fr" and dossier.langue_choisie(reg.get(e)) is None
    assert dossier.choisir_langue(reg, e, " EN ") == "en"
    f = reg.get(e)
    assert f["extra"]["langue_dossier"] == "en" and dossier.langue_choisie(f) == "en"
    assert any("dossier · langue : anglais" in j["texte"] for j in reg.journal(e))
    assert dossier.choisir_langue(reg, e, "fr") == "fr" and "langue_dossier" not in reg.get(e)["extra"]
    dossier.choisir_langue(reg, e, "de")
    assert dossier.choisir_langue(reg, e, "") == "fr" and dossier.langue_choisie(reg.get(e)) is None
    for mauvaise in ("it", "xx", "<script>"):
        with pytest.raises(ValueError):
            dossier.choisir_langue(reg, e, mauvaise)
    with pytest.raises(ValueError):
        dossier.choisir_langue(reg, "inconnue", "en")
    # Une valeur gardée qui n'est pas une langue connue ne compte pas.
    assert dossier.langue_dossier({"langue": "fr", "extra": {"langue_dossier": "xx"}}) == "fr"
    assert dossier.langue_dossier({"langue": None, "extra": {}}) is None and dossier.langue_dossier(None) is None


def test_dossier_ecrit_dans_la_langue_choisie(reg, isole, monkeypatch):
    """Annonce en français, dossier choisi en anglais : chaque consigne le dit, le PDF et la date suivent, le
    contrôle de langue vérifie l'anglais, et la couverture des mots-clés n'est pas mesurée contre l'annonce."""
    pdfs = []
    monkeypatch.setattr("jobsearch.apercu.en_pdf", lambda docx, langue="fr": pdfs.append(langue))
    e = annonce(reg, titre="AI Product Manager", statut="retenue", texte=FR_ANNONCE, langue="fr")
    dossier.choisir_langue(reg, e, "en")
    c = FluxFaux([ANALYSE, CV_EN, LETTRE_EN, ENVOI])
    dossier.produire(reg, e, c=c)
    for _, message in c.appels:
        assert "<langue_dossier>" in message and "écrire ce dossier en anglais" in message
    assert pdfs and set(pdfs) == {"en"}
    d = dossier.etat(reg, e)
    controles = {x["cq"][:5]: x for x in d["controles"]}
    assert controles["CQ-05"]["cq"] == "CQ-05 lettre et CV dans la langue du dossier" and controles["CQ-05"]["ok"]
    assert controles["CQ-05"]["detail"] == "dossier en, lettre en, CV en"
    assert controles["CQ-06"]["ok"] and "pas dans la langue de l'annonce" in controles["CQ-06"]["detail"]
    assert d["couverture"] is None and not (Path(d["chemin"]) / "motscles.json").exists()
    lettre = (Path(d["chemin"]) / "Lettre.md").read_text()
    assert "Lausanne, le 24 octobre 2026" not in lettre            # date réécrite au format anglais


def test_dossier_dans_la_langue_de_l_annonce_sans_consigne_de_plus(reg, isole):
    e = annonce(reg, statut="retenue", texte=FR_ANNONCE, langue="fr")
    c = FluxFaux([ANALYSE, CV_EN, LETTRE_EN, ENVOI])
    dossier.produire(reg, e, c=c)
    assert not any("<langue_dossier>" in m for _, m in c.appels)
    controles = {x["cq"][:5]: x for x in dossier.etat(reg, e)["controles"]}
    assert controles["CQ-05"]["cq"] == "CQ-05 lettre et CV dans la langue de l'annonce"
    assert not controles["CQ-05"]["ok"]                 # CV et lettre d'exemple en anglais pour une annonce en français
