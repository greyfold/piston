"""Retouches du CV et de la lettre : demande, vérification, décision, préférences apprises ; accord des intitulés."""

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import annonce
from jobsearch import dossier, profil, retouches
from jobsearch.moteur import FauxMoteur, MoteurImpossible
from jobsearch.retouches import Changement, Lecon, Reponse, RetoucheImpossible

ANALYSE = "## Angle proposé\nProduit et IA.\n## Écarts assumés\nAucun.\n"
CV = ("# Camille Exemple\n## AI Product Manager\n## Experience\n### Product Manager\n**Exemple SA** | Lausanne | 01.2020 – 12.2025\n"
      "- Led AI adoption for 300 employees\n- Launched e-commerce in 2 weeks\n## Skills\n- **Product :** roadmap, discovery\n")
LETTRE = ("Note : anecdote P-03.\n---\nLausanne, le 24 octobre 2026\n\nDear Hiring Team,\n\nYour AI roadmap needs a product "
          "lead who can frame problems.\n\nKind regards,\nCamille Exemple\n")
ENVOI = "## 0. Avant d'envoyer\n## 1. Formulaire\n## 2. Pièces\n## 3. Réponses aux questions standard\n## 4. Prétentions salariales\n"


@pytest.fixture
def isole(tmp_path, monkeypatch):
    monkeypatch.setattr(dossier, "DATA", tmp_path)
    monkeypatch.setattr(dossier, "contexte_fixe", lambda: "Preuves : 300 employés formés, équipe de 6.")
    monkeypatch.setattr("jobsearch.apercu.en_pdf", lambda docx, langue="fr": None)
    return tmp_path


@pytest.fixture
def dos(reg, isole):
    e = annonce(reg, entreprise="Exemple SA", titre="AI Product Manager", statut="retenue",
                texte="We are looking for an AI Product Manager to lead teams and own the roadmap. " * 5, langue="en")
    dossier.produire(reg, e, c=FauxMoteur([ANALYSE, CV, LETTRE, ENVOI]))
    return e


def reponse(document, **k):
    k.setdefault("resume", "La première puce dit la taille de l'équipe.")
    k.setdefault("changements", [Changement(avant="Led AI adoption for 300 employees",
                                            apres="Led AI adoption for 300 employees with a team of 6",
                                            raison="La demande veut l'équipe chiffrée.")])
    k.setdefault("refus", "")
    k.setdefault("lecon", Lecon(texte="Chiffrer la taille des équipes dirigées", portee="generale"))
    k.setdefault("faits_nouveaux", [])
    return Reponse(document=document, **k)


def chemin(reg, e):
    return Path(dossier.etat(reg, e)["chemin"])


CV_EQUIPE = CV.replace("for 300 employees", "for 300 employees with a team of 6")


# --- Retouche : nominal -------------------------------------------------------------------


def test_retouche_du_cv_gardee_et_preference_retenue(reg, dos):
    e = dos
    ident = retouches.demarrer(reg, e, "cv", "Dis la taille de mon équipe", "Led AI adoption for 300 employees",
                               "Les recruteurs veulent voir que je dirige")
    assert dossier.etat(reg, e)["etat"] == "en_cours" and dossier.etat(reg, e)["etape"] == "retouche du CV"
    c = FauxMoteur([reponse(CV_EQUIPE)])
    assert retouches.retoucher(reg, ident, c=c) == "a_valider"
    tache, message = c.appels[0]
    assert tache.nom == "retouche" and tache.schema is Reponse and tache.outils == []
    assert "Rien d'inventé" in tache.consigne and "Tu ne changes que ce que les commentaires visent" in tache.consigne
    assert "Réponds uniquement par le contenu Markdown" not in tache.consigne          # la réponse est en JSON
    assert "<demande>\nDis la taille de mon équipe" in message and 'retrouve="oui"' in message
    assert "<pourquoi>\nLes recruteurs veulent voir que je dirige" in message and "<analyse>" in message
    d = chemin(reg, e)
    assert "with a team of 6" in (d / "CV.md").read_text() and (d / ("CV.avant-retouche-%d.md" % ident)).read_text() == CV
    r = retouches.lire(reg, ident)
    assert r["etat"] == "a_valider" and r["ecart"] == [{"avant": ["- Led AI adoption for 300 employees"],
                                                        "apres": ["- Led AI adoption for 300 employees with a team of 6"]}]
    assert r["changements"][0]["verifie"] and not r["alertes"] and r["controles_avant"] and r["controles_apres"]
    assert dossier.etat(reg, e)["etat"] in ("pret", "a_revoir")
    assert retouches.bloc_preferences(reg, "cv") == ""                    # rien de retenu avant la décision
    assert retouches.decider(reg, ident, True, retenir=True, lecon=" Toujours chiffrer  la taille des équipes ") == "gardee"
    r = retouches.lire(reg, ident)
    assert r["etat"] == "gardee" and r["lecon_active"] == 1 and r["lecon"] == "Toujours chiffrer la taille des équipes"
    bloc = retouches.bloc_preferences(reg, "cv")
    assert "Toujours chiffrer la taille des équipes (explication : Les recruteurs veulent voir que je dirige)" in bloc
    assert retouches.bloc_preferences(reg, "lettre") == ""
    assert any("retouche CV gardée · préférence retenue" in j["texte"] for j in reg.journal(e))
    with pytest.raises(RetoucheImpossible, match="déjà tranchée"):
        retouches.decider(reg, ident, False)


def test_les_preferences_retenues_entrent_dans_le_prochain_dossier(reg, dos):
    ident = retouches.demarrer(reg, dos, "cv", "Dis la taille de mon équipe")
    retouches.retoucher(reg, ident, c=FauxMoteur([reponse(CV_EQUIPE)]))
    retouches.decider(reg, ident, True, retenir=True)
    autre = annonce(reg, entreprise="Autre SA", titre="AI Product Manager", statut="retenue",
                    texte="We need an AI Product Manager. " * 5, langue="en")
    c = FauxMoteur([ANALYSE, CV, LETTRE, ENVOI])
    dossier.produire(reg, autre, c=c)
    messages = [m for _, m in c.appels]
    assert "Chiffrer la taille des équipes dirigées" in messages[1]                 # le CV
    assert "<preferences_apprises" not in messages[0] and "<preferences_apprises" not in messages[2]
    assert "Chiffrer la taille" not in c.appels[1][0].contexte                     # contexte en cache inchangé
    retouches.activer(reg, ident, False)
    assert retouches.bloc_preferences(reg, "cv") == ""


def test_refaire_le_dossier_reprend_ses_retouches(reg, dos):
    # 10.12 : « Refaire » repartait de zéro, les retouches du dossier (même gardées) étaient perdues.
    gardee = retouches.demarrer(reg, dos, "cv", "Dis la taille de mon équipe", "Led AI adoption for 300 employees",
                                "Les recruteurs veulent voir que je dirige")
    retouches.retoucher(reg, gardee, c=FauxMoteur([reponse(CV_EQUIPE)]))
    retouches.decider(reg, gardee, True)                                   # gardée, préférence non retenue
    annulee = retouches.demarrer(reg, dos, "cv", "Retire la deuxième puce")
    retouches.retoucher(reg, annulee, c=FauxMoteur([reponse(CV_EQUIPE.replace("- Launched e-commerce in 2 weeks\n", ""))]))
    retouches.decider(reg, annulee, False)
    a_valider = retouches.demarrer(reg, dos, "cv", "Parle de moi comme AI builder")
    retouches.retoucher(reg, a_valider, c=FauxMoteur([reponse(
        CV_EQUIPE.replace("## Experience", "AI builder.\n## Experience"),
        faits_nouveaux=["Construit lui-même des outils d'IA."])]))
    lettre = retouches.demarrer(reg, dos, "lettre", "Plus court")
    retouches.retoucher(reg, lettre, c=FauxMoteur([reponse(LETTRE.replace(" and drive", ""), changements=[])]))
    assert retouches.bloc_preferences(reg, "cv") == ""                    # rien de retenu pour les autres dossiers

    c = FauxMoteur([ANALYSE, CV, LETTRE, ENVOI])
    dossier.produire(reg, dos, c=c)
    analyse, cv, lettre_, envoi = [m for _, m in c.appels]
    assert "<retouches_du_dossier piece=\"cv\">" in cv
    assert "« Dis la taille de mon équipe » (sur le passage : « Led AI adoption for 300 employees »)" in cv
    assert "Pourquoi : Les recruteurs veulent voir que je dirige" in cv
    assert "« Parle de moi comme AI builder »" in cv and "- Construit lui-même des outils d'IA." in cv
    assert "Retire la deuxième puce" not in cv                             # annulée : ne revient pas
    assert cv.index("Dis la taille") < cv.index("Parle de moi")          # dans l'ordre où elles ont été faites
    assert "<retouches_du_dossier piece=\"lettre\">" in lettre_ and "« Plus court »" in lettre_
    assert "Plus court" not in cv and "<retouches_du_dossier" not in analyse + envoi
    # Reprises dans la nouvelle version : elles ne se tranchent plus, leur version d'avant est remplacée.
    assert retouches.lire(reg, a_valider)["etat"] == "gardee" and retouches.lire(reg, lettre)["etat"] == "gardee"
    assert retouches.lire(reg, annulee)["etat"] == "annulee"
    assert any("2 retouche(s) à valider reprise(s)" in j["texte"] for j in reg.journal(dos))


def test_raccourcir_et_reviser_gardent_les_retouches_du_dossier(reg, dos, monkeypatch):
    ident = retouches.demarrer(reg, dos, "cv", "Dis la taille de mon équipe")
    retouches.retoucher(reg, ident, c=FauxMoteur([reponse(CV_EQUIPE)]))
    monkeypatch.setattr("jobsearch.apercu.en_pdf", lambda docx, langue="fr": docx)
    pages = [3, 2]
    monkeypatch.setattr(dossier, "nombre_pages", lambda pdf: pages.pop(0) if pages else 2)
    monkeypatch.setattr(dossier, "lignes_par_page", lambda pdf: None)
    c = FauxMoteur([CV_EQUIPE, CV_EQUIPE])
    dossier.reviser_cv(reg, dos, ["roadmap"], c=c)
    revision, raccourci = [m for _, m in c.appels]
    assert "« Dis la taille de mon équipe »" in revision and "« Dis la taille de mon équipe »" in raccourci


def test_bloc_du_dossier_vide_et_borne(reg, dos):
    assert retouches.bloc_du_dossier(reg, dos, "cv") == "" and retouches.consignes_apprises(reg, "cv", dos) == ""
    assert retouches.bloc_du_dossier(reg, "inconnu", "cv") == ""
    for i in range(retouches.RETOUCHES_DU_DOSSIER_MAX + 3):
        reg.cx.execute("INSERT INTO retouches (empreinte, piece, demande, commentaires, etat, cree_le) "
                       "VALUES (?,?,?,?,?,?)", (dos, "cv", "demande %d" % i,
                                                '[{"passage": "", "texte": "demande n%d"}]' % i, "gardee", "2026-12-10"))
    bloc = retouches.bloc_du_dossier(reg, dos, "cv")
    assert "« demande n2 »" not in bloc and "« demande n3 »" in bloc        # les plus récentes, dans l'ordre
    assert "« demande n%d »" % (retouches.RETOUCHES_DU_DOSSIER_MAX + 2) in bloc
    assert "Faits affirmés" not in bloc


def test_consignes_du_cv_etoffees():
    # 10.12 : un CV refait n'avait plus qu'une ou deux puces par poste récent.
    cv = dossier.pieces_a_ecrire()["cv"]
    assert "trois à quatre puces" in cv and "jamais en vidant les postes récents" in cv
    racc = dossier.RACCOURCIR % dict(dossier._valeurs(), pages=3, mots=700, cible=600, debord="")
    assert "ne descend jamais sous trois puces" in racc and "couper trop est une faute" in racc


def test_le_second_raccourci_ne_fait_pas_fondre_le_cv(monkeypatch):
    vues = []
    monkeypatch.setattr(dossier, "_appel", lambda c, fixe, consigne, donnees: vues.append(consigne) or "")
    cv = " ".join(["mot"] * 700)
    dossier._raccourcir(None, {"entreprise": "E", "titre": "T"}, cv, 3, "", 2, [50, 50, 20])
    assert "supprime 26 lignes entières" in vues[0]                    # 20 + 3 × 2, et non (20 + 3) × 2 = 46
    assert "ramène-le à 525 mots environ" in vues[0]                    # au plus un quart du CV d'un coup


def test_annuler_retablit_la_version_d_avant(reg, dos):
    ident = retouches.demarrer(reg, dos, "cv", "Dis la taille de mon équipe")
    retouches.retoucher(reg, ident, c=FauxMoteur([reponse(CV_EQUIPE)]))
    assert retouches.decider(reg, ident, False, retenir=True) == "annulee"
    assert (chemin(reg, dos) / "CV.md").read_text() == CV
    r = retouches.lire(reg, ident)
    assert r["etat"] == "annulee" and r["lecon_active"] == 1           # la préférence peut valoir, même mal appliquée


def test_annuler_ne_defait_que_cette_retouche(reg, dos):
    ident = retouches.demarrer(reg, dos, "cv", "Dis la taille de mon équipe")
    retouches.retoucher(reg, ident, c=FauxMoteur([reponse(CV_EQUIPE)]))
    suite = CV_EQUIPE.replace("in 2 weeks", "in two weeks")              # une retouche plus récente, ailleurs
    (chemin(reg, dos) / "CV.md").write_text(suite)
    assert retouches.decider(reg, ident, False) == "annulee"
    assert (chemin(reg, dos) / "CV.md").read_text() == CV.replace("in 2 weeks", "in two weeks")


def test_annuler_refuse_si_la_meme_ligne_a_change_depuis(reg, dos):
    ident = retouches.demarrer(reg, dos, "cv", "Dis la taille de mon équipe")
    retouches.retoucher(reg, ident, c=FauxMoteur([reponse(CV_EQUIPE)]))
    (chemin(reg, dos) / "CV.md").write_text(CV_EQUIPE.replace("team of 6", "team of six"))
    with pytest.raises(RetoucheImpossible, match="mêmes lignes"):
        retouches.decider(reg, ident, False)
    assert retouches.lire(reg, ident)["etat"] == "a_valider"


@pytest.mark.parametrize("avant, apres, courant, attendu", [
    ("a\nb\nc\n", "a\nB\nc\n", "a\nB\nc\n", "a\nb\nc\n"),               # rien d'autre depuis
    ("a\nb\nc\n", "a\nB\nc\n", "A\nB\nc\n", "A\nb\nc\n"),               # une autre ligne changée depuis
    ("a\nb\nc\n", "a\nb\nx\nc\n", "z\na\nb\nx\nc\n", "z\na\nb\nc\n"),  # ajout défait, ligne ajoutée avant
    ("a\nb\n", "a\n", "a\nc\n", "a\nb\nc\n"),                            # suppression défaite
    ("a\nb\nc\n", "a\nB\nc\n", "a\nBB\nc\n", None),                       # même ligne retouchée depuis
])
def test_defaire(avant, apres, courant, attendu):
    assert retouches.defaire(avant, apres, courant) == attendu


def test_retouche_de_la_lettre_garde_la_note_de_travail(reg, dos):
    ident = retouches.demarrer(reg, dos, "lettre", "Accroche plus directe")
    lettre = LETTRE.split("---\n", 1)[1].replace("Your AI roadmap needs", "Your AI roadmap deserves")
    c = FauxMoteur([reponse(lettre, changements=[], lecon=Lecon(texte="", portee="annonce"))])
    assert retouches.retoucher(reg, ident, c=c) == "a_valider"
    texte = (chemin(reg, dos) / "Lettre.md").read_text()
    assert texte.startswith("Note : anecdote P-03.\n---\n") and "deserves" in texte
    assert "<cv>" in c.appels[0][1] and "Le CV est aussi" not in c.appels[0][1]      # le CV à côté, pour la cohérence
    assert retouches.lire(reg, ident)["lecon"] == ""


def test_une_nouvelle_retouche_laisse_la_precedente_a_valider(reg, dos):
    premiere = retouches.demarrer(reg, dos, "cv", "Dis la taille de mon équipe")
    retouches.retoucher(reg, premiere, c=FauxMoteur([reponse(CV_EQUIPE)]))
    seconde = retouches.demarrer(reg, dos, "lettre", "Plus court")
    assert retouches.lire(reg, premiere)["etat"] == "a_valider"
    with pytest.raises(RetoucheImpossible, match="retouche est en cours"):
        retouches.decider(reg, premiere, False)                            # défaire attend la fin de l'autre
    assert retouches.decider(reg, premiere, True) == "gardee"              # garder, oui
    assert retouches.lire(reg, seconde)["etat"] == "en_cours"


# --- Vérification de ce que l'IA rend ----------------------------------------------------------


def test_sans_effet_ne_touche_rien(reg, dos):
    avant = dossier.etat(reg, dos)
    ident = retouches.demarrer(reg, dos, "cv", "Ajoute que j'ai un doctorat")
    c = FauxMoteur([reponse(CV, changements=[], refus="Aucun doctorat dans ton parcours : je n'invente rien.")])
    assert retouches.retoucher(reg, ident, c=c) == "sans_effet"
    r = retouches.lire(reg, ident)
    assert r["etat"] == "sans_effet" and "doctorat" in r["refus"] and not r["version_avant"]
    assert (chemin(reg, dos) / "CV.md").read_text() == CV
    assert dossier.etat(reg, dos)["etat"] == avant["etat"]
    assert not any(n.startswith("CV.avant-retouche") for n in os.listdir(chemin(reg, dos)))


def test_echec_du_moteur_laisse_le_dossier_tel_quel(reg, dos):
    avant = dossier.etat(reg, dos)
    ident = retouches.demarrer(reg, dos, "cv", "Dis la taille de mon équipe")
    with pytest.raises(RetoucheImpossible, match="abonnement"):
        retouches.retoucher(reg, ident, c=FauxMoteur([MoteurImpossible("abonnement épuisé")]))
    assert retouches.lire(reg, ident)["etat"] == "echec"
    apres = dossier.etat(reg, dos)
    assert apres["etat"] == avant["etat"] and apres["etape"] == avant["etape"] and apres["erreur"] == avant["erreur"]
    assert (chemin(reg, dos) / "CV.md").read_text() == CV


def test_cv_hors_format_refuse(reg, dos):
    ident = retouches.demarrer(reg, dos, "cv", "Dis la taille de mon équipe")
    with pytest.raises(RetoucheImpossible, match="format"):
        retouches.retoucher(reg, ident, c=FauxMoteur([reponse("Voici le CV retouché : ...")]))
    assert (chemin(reg, dos) / "CV.md").read_text() == CV


def test_alertes_controle_casse_passage_introuvable_et_ampleur(reg, dos):
    ident = retouches.demarrer(reg, dos, "cv", "Reformule la puce", "Led AI adoption for 300 employees")
    tout = CV.replace("Led AI", "Drove AI").replace("Launched", "Shipped").replace("roadmap, discovery", "roadmap — discovery")
    c = FauxMoteur([reponse(tout, changements=[Changement(avant="phrase inventée", apres="Drove AI", raison="x")])])
    retouches.retoucher(reg, ident, c=c)
    alertes = " ".join(retouches.lire(reg, ident)["alertes"])
    assert "CQ-02" in alertes                         # tiret cadratin : le contrôle passait avant la retouche
    assert "mot pour mot" in alertes and "touche" in alertes


def test_les_sections_du_cv_qui_changent_sont_signalees():
    doc, _, alertes = retouches._verifier_reponse("cv", CV, reponse(CV.replace("## Skills\n", "")))
    assert any("sections" in a for a in alertes)


def test_passage_retrouve_malgre_la_mise_en_forme():
    assert retouches.contient(CV, "Exemple SA | Lausanne")
    assert retouches.contient(CV, "led ai adoption\nfor 300 employees")
    assert not retouches.contient(CV, "Led AI adoption for 400 employees") and not retouches.contient(CV, "  ")


def test_ecart_compte_les_lignes_touchees():
    blocs, part = retouches.ecart("a\nb\nc\nd\n", "a\nB\nc\nd\ne\n")
    assert blocs == [{"avant": ["b"], "apres": ["B"]}, {"avant": [], "apres": ["e"]}] and part == 0.5
    assert retouches.ecart("a\n", "a\n") == ([], 0.0)


# --- Demande : cas limites --------------------------------------------------------------------


@pytest.mark.parametrize("piece, demande, passage, pourquoi, attendu", [
    ("envoi", "x", "", "", "CV ou la lettre"),
    ("cv", "   ", "", "", "ce qu'il faut changer"),
    ("cv", "x" * 2001, "", "", "2000 caractères"),
    ("cv", "x", "y" * 2001, "", "2000 caractères"),
    ("cv", "x", "", "z" * 1001, "1000 caractères"),
    ("cv", "Ajoute mes prétentions : 120 000", "", "", "salaire"),
    ("lettre", "Plus chaleureux", "", "mon salaire actuel est de 95000", "salaire"),
])
def test_demande_refusee(piece, demande, passage, pourquoi, attendu):
    with pytest.raises(RetoucheImpossible, match=attendu):
        retouches.verifier_demande(piece, demande, passage, pourquoi)


def test_un_budget_n_est_pas_un_salaire():
    assert retouches.verifier_demande("cv", "Mets le budget de CHF 2 mio et l'équipe de 12", "", "")
    assert not retouches.montant_salaire("Responsable de la paie de 300 collaborateurs")


def test_demarrer_refuse_dossier_absent_ou_en_cours(reg, dos):
    with pytest.raises(RetoucheImpossible, match="introuvable"):
        retouches.demarrer(reg, "inconnue", "cv", "x")
    retouches.demarrer(reg, dos, "cv", "x")
    with pytest.raises(RetoucheImpossible, match="déjà en préparation"):
        retouches.demarrer(reg, dos, "cv", "y")


def test_retouche_morte_se_lit_en_echec(reg, dos):
    ident = retouches.demarrer(reg, dos, "cv", "x")
    reg.cx.execute("UPDATE dossiers SET etat='pret' WHERE empreinte=?", (dos,))     # tableau de bord redémarré
    reg.commit()
    r = retouches.du_dossier(reg, dos)[0]
    assert r["id"] == ident and r["etat"] == "echec"


def test_preference_sans_salaire_ni_trop_longue(reg, dos):
    ident = retouches.demarrer(reg, dos, "cv", "Dis la taille de mon équipe")
    retouches.retoucher(reg, ident, c=FauxMoteur([reponse(CV_EQUIPE)]))
    with pytest.raises(RetoucheImpossible, match="300"):
        retouches.decider(reg, ident, True, True, "x" * 301)
    with pytest.raises(RetoucheImpossible, match="salaire"):
        retouches.decider(reg, ident, True, True, "Toujours viser un salaire de 120000")
    with pytest.raises(RetoucheImpossible):
        retouches.activer(reg, ident, True)                 # pas encore tranchée


# --- Accord des intitulés (civilité du profil) ------------------------------------------------


@pytest.mark.parametrize("cv, annonce_, ok", [
    ("Cheffe de projet", "Chef de projet (h/f)", True),
    ("Projektleiterin", "Projektleiter/in (m/w/d)", True),
    ("Directrice marketing", "Directeur·rice marketing", True),
    ("Collaboratrice RH", "Collaborateur RH", True),
    ("Kauffrau", "Kaufmann (m/w)", True),
    ("AI Product Manager", "AI Product Manager (m/f/d)", True),
    ("Chef de produit", "Chef de projet", False),
    ("Responsable vente", "Responsable marketing", False),
    ("Product Manager", "Senior Product Manager", False),
    ("", "Chef de projet", False),
])
def test_le_titre_accorde_reste_le_titre_de_l_annonce(cv, annonce_, ok):
    assert dossier._meme_titre(cv, annonce_) is ok


@pytest.mark.parametrize("civilite, attendu", [("Madame", "Cheffe de projet"), ("Monsieur", "Chef de projet"),
                                               ("Neutre", "forme épicène")])
def test_l_accord_suit_la_civilite(civilite, attendu):
    profil._poser_civilite(p := profil.charger(), civilite)
    profil.ecrire(p)
    c = dossier.consigne()
    assert attendu in c and "accordé selon la règle d'accord ci-dessous" in c and "%(" not in c
    assert attendu in dossier.regles_absolues()


def test_sans_civilite_aucun_accord():
    p = profil.charger()
    profil._poser_civilite(p, "")
    profil.ecrire(p)
    assert profil.accord() == "" and "Accord" not in dossier.consigne()


def test_l_accueil_pose_la_civilite(monkeypatch):
    profil.enregistrer_recherche("fixe", "Cheffe de projet", ["VD"], civilite="Madame")
    assert profil.identite()["civilite"] == "Madame" and profil.accord() == "feminin"
    assert profil.identite()["prenom"] == "Camille"                       # le reste de l'identité est gardé
    profil.enregistrer_recherche("fixe", "Cheffe de projet", ["VD"], civilite="")
    assert "civilite" not in profil.identite()
    profil.enregistrer_recherche("fixe", "Cheffe de projet", ["VD"])                     # question non posée
    assert "civilite" not in profil.identite()
    with pytest.raises(profil.ProfilInvalide, match="civilité proposée"):
        profil.enregistrer_recherche("fixe", "Cheffe de projet", ["VD"], civilite="Madame la Présidente")


def test_la_civilite_ne_masque_pas_l_identite_lue_ailleurs(tmp_path, monkeypatch):
    p = {}
    monkeypatch.setattr(profil, "identite", lambda q=None: (q or {}).get("identite") or {"prenom": "Alex", "nom": "Test"})
    profil._poser_civilite(p, "Neutre")
    assert p["identite"] == {"prenom": "Alex", "nom": "Test", "civilite": "Neutre"}


# --- Tableau de bord ------------------------------------------------------------------------


@pytest.fixture
def web(reg, monkeypatch):
    from jobsearch.web import app as appmod
    monkeypatch.setattr(appmod, "_reg", lambda: type(reg)(reg.chemin))
    return TestClient(appmod.app)


def test_onglet_dossier_montre_la_retouche_a_valider(web, reg, dos, monkeypatch):
    page = web.get("/annonce/%s?onglet=dossier" % dos).text
    assert 'id="retouches"' in page and "Commentaire général" in page and 'action="/dossier/%s/commentaire"' % dos in page
    assert "data-bouton-commenter" in page and 'data-commenter="cv"' in page            # sélection dans l'aperçu
    lances = []
    monkeypatch.setattr(retouches, "lancer_file", lances.append)
    r = web.post("/dossier/%s/commentaire" % dos, data={"piece": "cv", "texte": "Dis la taille de mon équipe",
                                                         "retour": "/annonce/%s?onglet=dossier" % dos}, follow_redirects=False)
    assert r.status_code == 303 and "ok=1" in r.headers["location"] and r.headers["location"].endswith("#retouches")
    [(ident, _)] = retouches.traiter_file(reg, dos, c=FauxMoteur([reponse(CV_EQUIPE, faits_nouveaux=["Équipe de 6 personnes"])]),
                                          prevenir=False)
    lances = [ident]
    page = web.get("/annonce/%s?onglet=dossier" % dos).text
    assert "Garder la retouche" in page and "Revenir à la version d'avant" in page
    assert "with a team of 6" in page and "Chiffrer la taille des équipes dirigées" in page
    assert "Absent de ton parcours\u00a0: Équipe de 6 personnes" in page and 'href="/parcours/ajout"' in page
    r = web.post("/dossier/%s/retouche/%d" % (dos, lances[0]),
                 data={"decision": "garder", "retenir": "1", "lecon": "Chiffrer les équipes"}, follow_redirects=False)
    assert "ok=1" in r.headers["location"]
    page = web.get("/annonce/%s?onglet=dossier" % dos).text
    assert "Garder la retouche" not in page and "Retouches précédentes (1)" in page
    page = web.get("/reglages/preferences").text
    assert "Chiffrer les équipes" in page and 'aria-checked="true"' in page and "Aucune préférence pour la lettre" in page
    r = web.post("/reglages/preferences/%d" % lances[0], data={"actif": "0"}, follow_redirects=False)
    assert "ok=1" in r.headers["location"] and retouches.bloc_preferences(reg, "cv") == ""


def test_routes_de_retouche_refusent_l_impossible(web, reg, dos, monkeypatch):
    monkeypatch.setattr(retouches, "lancer_file", lambda emp: None)
    r = web.post("/dossier/%s/commentaire" % dos, data={"piece": "cv", "texte": ""}, follow_redirects=False)
    assert "ok=0" in r.headers["location"]
    r = web.post("/dossier/inconnue/commentaire", data={"piece": "cv", "texte": "x"}, follow_redirects=False)
    assert "ok=0" in r.headers["location"]
    r = web.post("/dossier/%s/retouche/999/lu" % dos)
    assert r.status_code == 204                                                   # sans effet, sans erreur
    ident = retouches.demarrer(reg, dos, "cv", "x")
    retouches.retoucher(reg, ident, c=FauxMoteur([reponse(CV_EQUIPE)]))
    autre = annonce(reg, entreprise="Autre SA", titre="Autre poste")
    r = web.post("/dossier/%s/retouche/%d" % (autre, ident), data={"decision": "garder"}, follow_redirects=False)
    assert "ok=0" in r.headers["location"] and retouches.lire(reg, ident)["etat"] == "a_valider"
    r = web.post("/dossier/%s/retouche/%d" % (dos, ident), data={"decision": "supprimer"}, follow_redirects=False)
    assert "ok=0" in r.headers["location"]
    r = web.post("/reglages/preferences/999", data={"actif": "1"}, follow_redirects=False)
    assert "ok=0" in r.headers["location"]
    r = web.post("/dossier/%s/commentaire" % dos, data={"piece": "cv", "texte": "x", "retour": "https://ailleurs.example"},
                 follow_redirects=False)
    assert r.headers["location"].startswith("/")                         # jamais de retour hors du site


def test_texte_de_la_demande_echappe(web, reg, dos):
    ident = retouches.demarrer(reg, dos, "cv", "<script>alert(1)</script>")
    retouches.retoucher(reg, ident, c=FauxMoteur([reponse(CV_EQUIPE, resume="<img src=x onerror=alert(1)>")]))
    page = web.get("/annonce/%s?onglet=dossier" % dos).text
    assert "<script>alert(1)</script>" not in page and "<img src=x" not in page


# --- Commentaires sur l'aperçu : file du dossier ----------------------------------------------


def test_file_traitee_un_par_un_dans_l_ordre(reg, dos):
    un = retouches.commenter(reg, dos, "cv", "Dis la taille de mon équipe", "Led AI adoption\nfor 300 employees")
    deux = retouches.commenter(reg, dos, "lettre", "Accroche plus directe")
    assert [retouches.lire(reg, i)["etat"] for i in (un, deux)] == ["en_attente", "en_attente"]
    assert dossier.etat(reg, dos)["etat"] != "en_cours"                          # rien n'est parti encore
    lettre = LETTRE.split("---\n", 1)[1].replace("Your AI roadmap needs", "Your AI roadmap deserves")
    c = FauxMoteur([reponse(CV_EQUIPE), reponse(lettre, changements=[])])
    assert retouches.traiter_file(reg, dos, c=c, prevenir=False) == [(un, "a_valider"), (deux, "a_valider")]
    assert 'retrouve="oui"' in c.appels[0][1] and "Accroche plus directe" in c.appels[1][1]
    assert "with a team of 6" in c.appels[1][1]                    # la seconde part de la version laissée par la première
    assert retouches.traiter_file(reg, dos, c=FauxMoteur([]), prevenir=False) == []
    rs = retouches.du_dossier(reg, dos)
    assert all(r["non_lu"] for r in rs)
    fr = retouches.file_affichee(rs)
    assert [r["id"] for r in fr["resultats"]] == [deux, un] and not fr["attente"]   # le dernier arrivé en tête
    retouches.marquer_lu(reg, dos, deux)
    assert not retouches.lire(reg, deux)["non_lu"] and retouches.lire(reg, un)["non_lu"]


def test_file_affichee_et_cle_de_suivi():
    rs = [{"id": 1, "etat": "gardee", "non_lu": False}, {"id": 2, "etat": "sans_effet", "non_lu": True, "fini_le": "b"},
          {"id": 3, "etat": "a_valider", "non_lu": False, "fini_le": "c"}, {"id": 4, "etat": "en_cours", "non_lu": False},
          {"id": 6, "etat": "en_attente", "non_lu": False}, {"id": 5, "etat": "en_attente", "non_lu": False},
          {"id": 7, "etat": "echec", "non_lu": False, "fini_le": "d"}]
    fr = retouches.file_affichee(rs)
    assert [r["id"] for r in fr["resultats"]] == [3, 2] and [r["id"] for r in fr["en_cours"]] == [4]
    assert [r["id"] for r in fr["attente"]] == [5, 6] and [r["id"] for r in fr["passees"]] == [1, 7]
    assert retouches.cle_suivi(rs) == "1:gardee,2:sans_effet,3:a_valider,4:en_cours,5:en_attente,6:en_attente,7:echec"


def test_la_file_attend_un_dossier_en_preparation(reg, dos):
    retouches.commenter(reg, dos, "cv", "x")
    reg.cx.execute("UPDATE dossiers SET etat='en_cours', etape='2/4 · CV', debut=? WHERE empreinte=?",
                   (retouches.maintenant(), dos))
    reg.commit()
    with pytest.raises(retouches.DossierOccupe):
        retouches.traiter_file(reg, dos, c=FauxMoteur([]), prevenir=False)
    with pytest.raises(RetoucheImpossible, match="en préparation"):
        retouches.commenter(reg, dos, "cv", "y")                                  # pas pendant un Refaire


def test_commenter_pendant_une_retouche(reg, dos):
    retouches.demarrer(reg, dos, "cv", "x")
    assert retouches.en_retouche(dossier.etat(reg, dos))
    assert retouches.commenter(reg, dos, "lettre", "Plus court")                  # il attend son tour


def test_un_seul_travailleur_par_dossier_qui_attend_un_dossier_occupe(reg, monkeypatch):
    import threading
    retouches._schema(reg)
    feu, appels = threading.Event(), []

    def traiter(r, emp, c=None, prevenir=True):
        appels.append(emp)
        if len(appels) < 3:
            raise retouches.DossierOccupe()                # un Refaire en cours : la file réessaie
        feu.wait(2)
    monkeypatch.setattr(retouches, "traiter_file", traiter)
    monkeypatch.setattr(retouches, "Registre", lambda: type(reg)(reg.chemin))
    monkeypatch.setattr(retouches, "ATTENTE_DOSSIER_S", 0.01)
    t = retouches.lancer_file("e")
    for _ in range(200):
        if len(appels) >= 3:
            break
        threading.Event().wait(0.01)
    assert retouches.lancer_file("e") is t                 # déjà au travail : pas de second
    feu.set()
    t.join(3)
    assert appels == ["e", "e", "e"] and "e" not in retouches._TRAVAILLEURS


def test_retirer_de_la_file(reg, dos):
    ident = retouches.commenter(reg, dos, "cv", "Un")
    with pytest.raises(RetoucheImpossible, match="n'existe plus"):
        retouches.retirer(reg, "autre", ident)                                    # pas ce dossier
    retouches.retirer(reg, dos, ident)
    assert retouches.lire(reg, ident) is None
    with pytest.raises(RetoucheImpossible, match="n'existe plus"):
        retouches.retirer(reg, dos, ident)


def test_commentaire_refuse(reg, dos):
    with pytest.raises(RetoucheImpossible, match="introuvable"):
        retouches.commenter(reg, "inconnue", "cv", "x")
    with pytest.raises(RetoucheImpossible, match="salaire"):
        retouches.commenter(reg, dos, "cv", "Mets mon salaire de 120 000")
    with pytest.raises(RetoucheImpossible, match="CV ou la lettre"):
        retouches.commenter(reg, dos, "envoi", "x")
    for i in range(retouches.FILE_MAX):
        retouches.commenter(reg, dos, "cv", "c%d" % i)
    with pytest.raises(RetoucheImpossible, match="attendent déjà"):
        retouches.commenter(reg, dos, "cv", "un de trop")


def test_reprise_au_demarrage(reg, dos, monkeypatch):
    morte = retouches.demarrer(reg, dos, "cv", "x")
    d = chemin(reg, dos)
    (d / ("CV.avant-retouche-%d.md" % morte)).write_text(CV)                     # coupée en pleine écriture
    (d / "CV.md").write_text(CV_EQUIPE)
    attend = retouches.commenter(reg, dos, "lettre", "Plus court")
    lances = []
    monkeypatch.setattr(retouches, "lancer_file", lances.append)
    assert retouches.reprendre(reg) == [dos] and lances == [dos]
    r = retouches.lire(reg, morte)
    assert r["etat"] == "echec" and "redémarré" in r["erreur"] and (d / "CV.md").read_text() == CV
    assert dossier.etat(reg, dos)["etat"] in ("pret", "a_revoir") and retouches.lire(reg, attend)["etat"] == "en_attente"


def test_passage_copie_du_pdf_retrouve():
    assert retouches.contient("Takes generative AI to production, including an open-source AI agent connector",
                              "including an open- source AI agent")                   # coupure de fin de ligne
    assert not retouches.contient(CV, "Le dAI")                                          # trop court pour le compact


def test_base_d_avant_les_commentaires(reg):
    reg.cx.execute("CREATE TABLE retouches (id INTEGER PRIMARY KEY AUTOINCREMENT, empreinte TEXT NOT NULL, "
                   "piece TEXT NOT NULL, passage TEXT DEFAULT '', demande TEXT NOT NULL, pourquoi TEXT DEFAULT '', "
                   "etat TEXT NOT NULL, cree_le TEXT NOT NULL, lecon TEXT DEFAULT '', lecon_active INTEGER DEFAULT 0)")
    reg.cx.execute("INSERT INTO retouches (empreinte, piece, passage, demande, etat, cree_le) "
                   "VALUES ('e', 'cv', 'p', 'd', 'gardee', '2026-12-01')")
    retouches._schema(reg)
    assert retouches.lire(reg, 1)["commentaires"] == [{"passage": "p", "texte": "d"}]


def test_routes_des_commentaires(web, reg, dos, monkeypatch):
    lances = []
    monkeypatch.setattr(retouches, "lancer_file", lances.append)
    retour = "/annonce/%s?onglet=dossier" % dos
    r = web.post("/dossier/%s/commentaire" % dos, data={"piece": "cv", "texte": "Dis la taille de mon équipe",
                                                         "passage": "Led AI adoption", "retour": retour}, follow_redirects=False)
    assert "ok=1" in r.headers["location"] and r.headers["location"].endswith("#apercu") and lances == [dos]
    r = web.post("/dossier/%s/commentaire" % dos, data={"piece": "cv", "texte": "<b>Plus court</b>", "retour": retour},
                 follow_redirects=False)
    assert r.headers["location"].endswith("#retouches")
    page = web.get(retour).text
    assert "en attente · 1er" in page and "en attente · 2e" in page and "&lt;b&gt;Plus court&lt;/b&gt;" in page
    assert '<blockquote class="citation-commentaire" lang="en">Led AI adoption</blockquote>' in page
    assert 'data-suivi-retouches="%s"' % dos in page                              # la page suit la file
    un, deux = [x["id"] for x in retouches.file_affichee(retouches.du_dossier(reg, dos))["attente"]]
    assert web.get("/dossier/%s/retouches/suivi" % dos).json() == {
        "cle": "%d:en_attente,%d:en_attente" % (un, deux), "actives": 2}
    r = web.post("/dossier/%s/commentaire/%d/retirer" % (dos, deux), follow_redirects=False)
    assert "ok=1" in r.headers["location"]
    r = web.post("/dossier/%s/commentaire/%d/retirer" % (dos, deux), follow_redirects=False)
    assert "ok=0" in r.headers["location"]
    # Traitée : en tête, non lue ; ouverte, elle est lue
    retouches.traiter_file(reg, dos, c=FauxMoteur([reponse(CV_EQUIPE)]), prevenir=False)
    page = web.get(retour).text
    assert "data-non-lu" in page and "non-lue" in page and "data-suivi-retouches" not in page
    assert web.post("/dossier/%s/retouche/%d/lu" % (dos, un)).status_code == 204
    assert "data-non-lu" not in web.get(retour).text
    r = web.post("/dossier/%s/commentaire" % dos, data={"piece": "cv", "texte": ""}, follow_redirects=False)
    assert "ok=0" in r.headers["location"]


def test_accueil_demande_la_civilite(web):
    p = profil.charger()
    p[profil.ACCUEIL] = "en_cours"
    profil.ecrire(p)
    page = web.get("/bienvenue/recherche").text
    assert 'name="civilite" value="Madame"' in page and "Ne pas préciser" in page
    # Le même champ que le profil, avec les mêmes mots : « Civilité », Madame, Monsieur, Neutre ; plus de « Mx ».
    assert "<legend>Civilité" in page and 'value="Neutre"' in page and "Mx" not in page
    assert "au féminin ou au masculin" not in page


def test_l_ancienne_civilite_mx_se_relit_en_neutre():
    p = profil.charger()
    profil._poser_civilite(p, "Mx")
    profil.ecrire(p)
    profil.charger.cache_clear()
    assert profil.identite()["civilite"] == "Neutre" and profil.accord() == "neutre"


# --- Modification à la main --------------------------------------------------------------------


def test_modifier_a_la_main_une_seance_dans_l_historique_puis_le_rendu(reg, dos):
    d = chemin(reg, dos)
    [docx] = [p for p in d.iterdir() if p.suffix == ".docx" and "-CV-" in p.name]
    avant_docx = docx.read_bytes()
    texte = CV_EQUIPE.replace("- Launched e-commerce in 2 weeks\n", "")
    ident = retouches.modifier(reg, dos, "cv", texte.replace("\n", "\r\n"))
    assert (d / "CV.md").read_text() == texte and docx.read_bytes() == avant_docx      # le rendu vient après
    os.utime(docx, (docx.stat().st_mtime - 10,) * 2)
    assert dossier.rendre_si_besoin(reg, dos) and docx.read_bytes() != avant_docx
    assert not dossier.rendre_si_besoin(reg, dos)                                       # déjà à jour
    r = retouches.lire(reg, ident)
    assert r["etat"] == "manuelle" and r["libelle_etat"] == "à la main" and r["resume"] == "2 lignes changées"
    assert r["ecart"] == [{"avant": ["- Led AI adoption for 300 employees", "- Launched e-commerce in 2 weeks"],
                           "apres": ["- Led AI adoption for 300 employees with a team of 6"]}]
    assert (d / r["version_avant"]).read_text() == CV and (d / r["version_apres"]).read_text() == texte
    assert not r["non_lu"] and dossier.etat(reg, dos)["etat"] in ("pret", "a_revoir")
    # La séance continue : la même entrée, l'écart depuis le début de la séance
    assert retouches.modifier(reg, dos, "cv", texte.replace("Skills", "Key skills")) == ident
    r = retouches.lire(reg, ident)
    assert r["resume"] == "3 lignes changées" and (d / r["version_apres"]).read_text().endswith("## Key skills\n- **Product :** roadmap, discovery\n")
    file = retouches.file_affichee(retouches.du_dossier(reg, dos))
    assert [x["id"] for x in file["passees"]] == [ident] and not file["resultats"]
    with pytest.raises(RetoucheImpossible, match="déjà tranchée"):
        retouches.decider(reg, ident, False)
    assert retouches.modifier(reg, dos, "cv", texte.replace("Skills", "Key skills")) is None   # rien de changé
    assert retouches.modifier(reg, dos, "cv", CV.replace("\n## ", "\n\n## ")) is None        # revenu au début
    assert not retouches.du_dossier(reg, dos) and not list(d.glob("CV.*-modification-*.md"))
    # Après la séance (30 minutes plus tard, ou une retouche entre deux), une nouvelle entrée
    un = retouches.modifier(reg, dos, "cv", texte)
    reg.cx.execute("UPDATE retouches SET fini_le='2026-01-01 10:00' WHERE id=?", (un,))
    deux = retouches.modifier(reg, dos, "cv", CV_EQUIPE)
    assert deux != un and retouches.lire(reg, deux)["ecart"] == [{"avant": [], "apres": ["- Launched e-commerce in 2 weeks"]}]


def test_modifier_la_lettre_garde_la_note_de_travail(reg, dos):
    d = chemin(reg, dos)
    note, corps = retouches.separer_note("lettre", (d / "Lettre.md").read_text())
    assert note == "Note : anecdote P-03.\n---\n" and corps.startswith("Camille Exemple\nRue d'Exemple 1\n")
    retouches.modifier(reg, dos, "lettre", corps.replace("frame problems", "frame hard problems"))
    texte = (d / "Lettre.md").read_text()
    assert texte.startswith("Note : anecdote P-03.\n---\n") and "frame hard problems" in texte
    sources = [b["source"] for b in retouches.blocs("lettre", texte)]
    i = sources.index("Dear Hiring Team,")
    assert sources[i + 1] == "Your AI roadmap needs a product lead who can frame hard problems."


# Des noms courts : pytest met le nom du test dans une variable d'environnement, limitée à 32 767 caractères sous Windows.
@pytest.mark.parametrize("piece, texte, attendu", [
    ("photo", CV, "choisis le CV ou la lettre"),
    ("cv", " \n\n", "vide"),
    ("cv", "Camille Exemple\n## Experience\n", "ton nom en tête"),
    ("cv", "# Camille Exemple\nProduct Manager\n", "titres de section"),
    ("cv", CV + "- Salaire actuel 120 000\n", "salaire"),
    ("cv", CV + "- " + "x" * 40000 + "\n", "dépasse"),
], ids=["autre-piece", "vide", "sans-nom", "sans-sections", "salaire", "trop-long"])
def test_modification_refusee(reg, dos, piece, texte, attendu):
    with pytest.raises(RetoucheImpossible, match=attendu):
        retouches.modifier(reg, dos, piece, texte)
    assert (chemin(reg, dos) / "CV.md").read_text() == CV


def test_modification_refusee_pendant_une_retouche_ou_sans_dossier(reg, dos):
    retouches.demarrer(reg, dos, "cv", "Plus court")
    with pytest.raises(RetoucheImpossible, match="l'IA retouche ce dossier"):
        retouches.modifier(reg, dos, "cv", CV_EQUIPE)
    with pytest.raises(RetoucheImpossible, match="introuvable"):
        retouches.modifier(reg, "inconnue", "cv", CV_EQUIPE)


def test_rendu_differe_apres_la_derniere_modification(reg, dos, monkeypatch):
    rendus = []
    monkeypatch.setattr(dossier, "rendre_si_besoin", lambda reg_, emp: rendus.append(emp))
    monkeypatch.setattr(dossier, "Registre", lambda: type(reg)(reg.chemin))
    for _ in range(3):                                           # chaque modification repousse l'échéance
        t = dossier.rendre_plus_tard(dos, delai=0.2)
    t.join(2)
    import time
    time.sleep(0.1)
    assert rendus == [dos]
    monkeypatch.setattr(dossier, "rendre_si_besoin", lambda reg_, emp: 1 / 0)       # un rendu qui échoue ne lève pas
    dossier.rendre_plus_tard(dos, delai=0).join(2)


def test_rendu_seulement_pour_un_dossier_pret(reg, dos):
    d = chemin(reg, dos)
    (d / "CV.md").write_text(CV_EQUIPE, encoding="utf-8")
    retouches.demarrer(reg, dos, "cv", "Plus court")                                 # en cours : l'IA rendra
    assert not dossier.rendre_si_besoin(reg, dos)
    assert not dossier.rendre_si_besoin(reg, "inconnue")


def test_blocs_de_l_editeur():
    texte = "# Camille <b>\n## AI PM\n\n## Experience\n### PM\n**Exemple SA** | Lausanne\n  - Led **AI** adoption\n* Other\n#### Note\n"
    b = retouches.blocs("cv", texte)
    assert [(x["type"], x["espace"]) for x in b] == [("h1", False), ("h2", False), ("h2", True), ("h3", False), ("p", False),
                                                     ("li", False), ("li", False), ("p", False)]
    assert b[0]["morceaux"] == [("Camille <b>", False)] and b[5]["source"] == "  - Led **AI** adoption"
    assert b[4]["morceaux"] == [("Exemple SA", True), (" | Lausanne", False)]
    assert b[5]["morceaux"] == [("Led ", False), ("AI", True), (" adoption", False)] and b[7]["morceaux"] == [("#### Note", False)]
    assert retouches.blocs("lettre", "Sans note\n\nCher\n") == [
        {"type": "p", "source": "Sans note", "espace": False, "morceaux": [("Sans note", False)], "suite": False},
        {"type": "p", "source": "Cher", "espace": True, "morceaux": [("Cher", False)], "suite": False}]
    entete = retouches.blocs("cv", "# Nom\n## Poste\nRue 1\n\n1000 Ville\n\n+41 21 000 00 00\nnom@exemple.ch\n## Profil\nTexte\n")
    assert [x["suite"] for x in entete] == [False, False, False, True, False, True, False, False]
    lettre = retouches.blocs("lettre", "Note\n---\nA B\nRue 1\n\nEmployeur SA\n1000 Ville\n\nVille, le 3 mars 2026\n\nMadame,\nMerci\n")
    assert [(x["source"], x["suite"]) for x in lettre] == [
        ("A B", False), ("Rue 1", True), ("Employeur SA", False), ("1000 Ville", True), ("Ville, le 3 mars 2026", False),
        ("Madame,", False), ("Merci", False)]


def test_page_de_l_editeur_echappe_le_document(web, reg, dos):
    d = chemin(reg, dos)
    (d / "CV.md").write_text(CV.replace("Camille Exemple", 'Camille <img src=x onerror="alert(1)">'), encoding="utf-8")
    r = web.get("/dossier/%s/edition/cv" % dos)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert "<img src=x" not in r.text and "Camille &lt;img src=x onerror=&quot;alert(1)&quot;&gt;" in r.text
    assert r.text.count("contenteditable") == 2 and '<main class="feuille" contenteditable="true"' in r.text  # la feuille entière
    assert '<h1 class="titre" data-type="h1"' in r.text and '<li data-type="li" data-source="- Led AI adoption for 300 employees"' in r.text
    assert "<strong>Product :</strong> roadmap, discovery" in r.text and 'lang="en"' in r.text
    lettre = web.get("/dossier/%s/edition/lettre" % dos).text
    assert "Note : anecdote" not in lettre and 'data-source="Exemple SA"' in lettre               # sans la note
    for adresse in ("/dossier/%s/edition/analyse" % dos, "/dossier/inconnue/edition/cv", "/dossier/%s/edition/..%%2Fcv" % dos):
        assert web.get(adresse).status_code == 404


def test_routes_de_la_modification(web, reg, dos, monkeypatch):
    lances, rendus = [], []
    monkeypatch.setattr(retouches, "lancer_file", lances.append)
    monkeypatch.setattr(dossier, "rendre_plus_tard", rendus.append)
    retour = "/annonce/%s?onglet=dossier&doc=cv" % dos
    json_ = {"Accept": "application/json"}
    r = web.post("/dossier/%s/modification" % dos, data={"piece": "cv", "contenu": CV_EQUIPE}, headers=json_)
    assert r.status_code == 200 and r.json() == {"ok": True, "message": "Enregistré."} and rendus == [dos]
    assert "with a team of 6" in (chemin(reg, dos) / "CV.md").read_text()
    r = web.post("/dossier/%s/modification" % dos, data={"piece": "cv", "contenu": "sans nom"}, headers=json_)
    assert r.status_code == 409 and not r.json()["ok"] and "ton nom en tête" in r.json()["message"]
    r = web.post("/dossier/%s/modification" % dos, data={"piece": "cv", "contenu": CV_EQUIPE, "retour": retour},
                 follow_redirects=False)                                   # sans JavaScript : retour à la page
    assert "ok=1" in r.headers["location"] and r.headers["location"].endswith("#apercu") and "doc=cv" in r.headers["location"]
    r = web.post("/dossier/%s/modification" % dos, data={"piece": "cv", "contenu": CV, "retour": "https://ailleurs.example"},
                 follow_redirects=False)
    assert r.headers["location"].startswith("/")
    # Télécharger rend d'abord ce qui ne l'est pas encore
    [docx] = [p for p in chemin(reg, dos).iterdir() if p.suffix == ".docx" and "-CV-" in p.name]
    os.utime(docx, (docx.stat().st_mtime - 10,) * 2)
    avant = docx.stat().st_mtime
    assert web.get("/dossier/%s/fichier/%s" % (dos, docx.name)).status_code == 200 and docx.stat().st_mtime > avant
    # Un paragraphe confié à l'IA pendant qu'on écrit : la modification est enregistrée d'abord, puis la consigne
    # par défaut entre dans la file avec le paragraphe.
    r = web.post("/dossier/%s/commentaire" % dos, data={
        "piece": "cv", "passage": "Launched e-commerce in 2 weeks quickly", "texte": "", "retravailler": "1",
        "contenu": CV.replace("in 2 weeks", "in 2 weeks quickly"), "contenu_piece": "cv", "retour": retour},
        follow_redirects=False)
    assert "ok=1" in r.headers["location"] and lances == [dos]
    assert "in 2 weeks quickly" in (chemin(reg, dos) / "CV.md").read_text()
    [attente] = retouches.file_affichee(retouches.du_dossier(reg, dos))["attente"]
    assert attente["commentaires"] == [{"passage": "Launched e-commerce in 2 weeks quickly", "texte": appmod().RETRAVAILLER}]
    # Sans paragraphe, « retravailler » ne remplace pas une consigne vide ; un contenu refusé n'envoie rien
    r = web.post("/dossier/%s/commentaire" % dos, data={"piece": "cv", "texte": "", "retravailler": "1"}, follow_redirects=False)
    assert "ok=0" in r.headers["location"]
    r = web.post("/dossier/%s/commentaire" % dos, data={"piece": "cv", "texte": "x", "contenu": "sans nom"}, follow_redirects=False)
    assert "ok=0" in r.headers["location"] and len(retouches.file_affichee(retouches.du_dossier(reg, dos))["attente"]) == 1


def appmod():
    from jobsearch.web import app
    return app


def test_onglet_dossier_un_onglet_par_document_et_un_seul_telechargement(web, reg, dos):
    d = chemin(reg, dos)
    [cv_docx] = [p.name for p in d.iterdir() if p.suffix == ".docx" and "-CV-" in p.name]
    page = web.get("/annonce/%s?onglet=dossier" % dos).text
    assert '>CV</a>' in page and '>Lettre de motivation</a>' in page and 'aria-current="page"' in page
    assert page.count("Télécharger") == 1 and "Word (.docx)" in page and "/tout.zip" in page
    assert "Plein écran" not in page and "data-modifier" not in page and "Enregistrer" not in page
    assert 'data-edition="cv"' in page and 'src="/dossier/%s/edition/cv"' % dos in page and "data-gras" in page
    assert 'id="modale-retravailler"' in page and "/dossier/%s/apercu/" % dos not in page          # l'éditeur, pas l'aperçu
    page = web.get("/annonce/%s?onglet=dossier&doc=lettre" % dos).text
    assert 'src="/dossier/%s/edition/lettre"' % dos in page and 'name="piece" value="lettre"' in page
    retouches.demarrer(reg, dos, "cv", "Plus court")                         # pendant une retouche : l'aperçu seul
    page = web.get("/annonce/%s?onglet=dossier" % dos).text
    assert "data-edition" not in page and "/dossier/%s/apercu/%s" % (dos, cv_docx) in page


def test_documents_du_dossier_et_pdf_perime(tmp_path):
    from jobsearch.web.app import documents_dossier
    tmp_path = tmp_path / "dossier"
    tmp_path.mkdir()
    for nom in ("P-CV-A.docx", "P-CV-A.pdf", "P-Cover-Letter-A.docx", "P-Cover-Letter-A.pdf", "Autre.pdf"):
        (tmp_path / nom).write_bytes(b"x")
    vieux = (tmp_path / "P-Cover-Letter-A.docx").stat().st_mtime - 60
    os.utime(tmp_path / "P-Cover-Letter-A.pdf", (vieux, vieux))               # la lettre redatée, PDF pas refait
    docs = documents_dossier(sorted(p.name for p in tmp_path.iterdir()), tmp_path)
    assert [(x["piece"], x["libelle"], x["apercu"], x["pdf_perime"]) for x in docs] == [
        ("cv", "CV", "P-CV-A.pdf", False), ("lettre", "Lettre de motivation", "P-Cover-Letter-A.docx", True),
        ("Autre.pdf", "Autre.pdf", "Autre.pdf", False)]
