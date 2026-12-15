"""Le dossier de candidature se produit avec ce que livre l'application : méthode, modèles Word
et mesure des mots-clés."""

import json
from pathlib import Path

import pytest
from docx import Document

from conftest import annonce
from jobsearch import ats, dossier, evaluation, modeles
from jobsearch.moteur import FauxMoteur

PROFIL = "<document nom=\"Parcours\">\nAlex Exemple. Chef de produit. A formé 300 employés à l'IA.\n</document>"
TEXTE = ("Nous recherchons un Product Manager pour piloter la roadmap produit et la gestion de projet. "
         "Vous maîtrisez la roadmap produit, la gestion de projet agile et l'analyse de données. "
         "Expérience en intelligence artificielle souhaitée. Esprit d'équipe et anglais courant. ") * 3
ANALYSE = "## Angle proposé\nProduit.\n## Exigences\n## Écarts assumés\nAucun.\n## Mots-clés de l'annonce\n"
CV = """# Alex Exemple
## Product Manager
Rue de l'Exemple 1, 1000 Lausanne | +41 79 000 00 00 | alex@example.com
## Profil
Chef de produit, roadmap produit et gestion de projet agile, avec un esprit d'équipe affirmé.
## Expérience
### Chef de produit
**Exemple Services SA** | Lausanne | 01.2022 – 10.2026
- Piloté la roadmap produit de la plateforme et la gestion de projet agile de trois équipes
- Formé 300 employés à l'intelligence artificielle
## Compétences
- **Produit :** roadmap produit, analyse de données, gestion de projet agile
## Langues
- Anglais : courant
"""
LETTRE = ("Note : anecdote de la formation.\n---\nLausanne, le 9 novembre 2026\n\n**Objet** : candidature\n\n"
          "Madame, Monsieur,\n\nVotre roadmap produit demande un pilotage serré.\n\nAlex Exemple\n")
ENVOI = ("## 0. Avant d'envoyer\n## 1. Formulaire\n## 2. Pièces\n## 3. Réponses aux questions standard\n"
         "## 4. Prétentions salariales\n")


@pytest.fixture
def isole(tmp_path, monkeypatch):
    monkeypatch.setattr(dossier, "DATA", tmp_path)
    monkeypatch.setattr(evaluation, "profil", lambda: PROFIL)       # base Parcours (parcours.py)
    monkeypatch.setattr("jobsearch.apercu.en_pdf", lambda docx, langue="fr": None)
    return tmp_path


def test_dossier_de_bout_en_bout(reg, isole):
    e = annonce(reg, entreprise="Exemple SA", titre="Product Manager", statut="retenue", texte=TEXTE, langue="fr")
    c = FauxMoteur([ANALYSE, CV, LETTRE, ENVOI])
    fin = dossier.produire(reg, e, c=c)
    assert fin in ("pret", "a_revoir")
    contexte = c.appels[0][0].contexte
    assert contexte.startswith("<document nom=\"Candidature ciblée.md\">\n# Candidature ciblée (méthode de base")
    assert "Style d'écriture (à défaut" in contexte and contexte.endswith(PROFIL)

    d = dossier.etat(reg, e)
    chemin = Path(d["chemin"])
    mots = json.loads((chemin / "motscles.json").read_text(encoding="utf-8"))
    assert d["couverture"] == mots["taux"] and d["couverture"] >= 80
    assert "roadmap produit" in {t for t, _ in mots["presents"]}
    cq06 = next(x for x in d["controles"] if x["cq"].startswith("CQ-06"))
    assert cq06["ok"] and cq06["detail"] != "non mesurée"

    cv = Document(str(chemin / dossier.nom_fichier(reg.get(e), "cv")))
    s = cv.sections[0]
    assert round(s.page_width.cm, 1) == 21.0 and round(s.page_height.cm, 1) == 29.7
    styles = [(p.style.name, p.text) for p in cv.paragraphs]
    assert styles[:4] == [("Title", "Alex Exemple"), ("Heading 1", "Product Manager"),
                          ("Body Text", "Rue de l'Exemple 1, 1000 Lausanne | +41 79 000 00 00 | alex@example.com"),
                          ("Heading 1", "Profil")]
    assert ("Heading 2", "Chef de produit") in styles
    assert any(n == "Compact" and t.startswith("• Formé 300") for n, t in styles)
    assert cv.styles["Body Text"].font.name == "Arial"
    lettre = Document(str(chemin / dossier.nom_fichier(reg.get(e), "lettre")))
    # L'adresse de la personne, puis celle de l'employeur, puis la date (lettre.poser_entetes)
    assert lettre.paragraphs[0].text.startswith("Camille Exemple\n") and lettre.paragraphs[0].style.name == "Body Text"
    assert lettre.paragraphs[1].text.startswith(reg.get(e)["entreprise"])
    assert lettre.paragraphs[2].text.startswith("Lausanne, le ")


def test_modeles_livres_neutres_et_complets():
    for piece in ("cv", "lettre"):
        doc = Document(str(modeles.chemin(piece)))
        noms = {st.name for st in doc.styles}
        assert set(modeles.STYLES_ATTENDUS) <= noms
        assert not doc.paragraphs and not doc.core_properties.author          # rien de personnel, aucun texte
        assert round(doc.sections[0].page_width.cm, 1) == 21.0
    assert "Candidature ciblée" in modeles.methode()


def test_modeles_refaits_identiques(tmp_path):
    """Les modèles livrés sont ceux que `fabriquer` écrit (mêmes styles, mêmes marges)."""
    for piece in ("cv", "lettre"):
        neuf, livre = Document(str(modeles.fabriquer(tmp_path / "m.docx", piece))), Document(str(modeles.chemin(piece)))
        assert neuf.styles.element.xml == livre.styles.element.xml
        assert neuf.sections[0].left_margin == livre.sections[0].left_margin


def test_modeles_et_methode_de_l_application(monkeypatch):
    monkeypatch.setattr(evaluation, "profil", lambda: PROFIL)
    assert dossier.modele_word("cv") == modeles.chemin("cv") and dossier.modele_word("lettre") == modeles.chemin("lettre")
    fixe = dossier.contexte_fixe()
    assert fixe.startswith("<document nom=\"Candidature ciblée.md\">") and "méthode de base" in fixe
    assert fixe.endswith(PROFIL)


def test_mesure_integree_francais_allemand_anglais():
    presents, absents = ats.couverture("Pilotage de la roadmap produit. Projektleitung. Facilitated workshops.",
                                       "la roadmap produit, la roadmap produit ; Projektleitung und Projektleitung ; "
                                       "facilitate workshops ; gestion budgétaire", 30)
    trouves = {t for t, _ in presents}
    assert {"roadmap produit", "projektleitung", "facilitate workshops"} <= trouves
    assert "gestion budgetaire" in {t for t, _ in absents}
    assert not any(t.split()[0] in ats.VIDES for t in trouves | {t for t, _ in absents})


ANNONCE_BRUITEE = """# Canton Exemple — Chef·fe de projet / Transformation numérique

https://www.exemple.ch/offre/1

## Description de l'emploi ##

L-Unité Pilotage et Méthodes (UPM) de la Direction Générale de l'Exemple (DGEX) recherche son·sa \
**Chef·fe de projet / Transformation numérique&nbsp;**afin de compléter son équipe.

## Responsabilités ##

 *  Conduire les projets de transformation numérique et la mise en œuvre des processus métier&nbsp;;
 *  Modéliser les processus métier, en veillant à leur cohérence&nbsp;;
 *  Coordonner la transformation numérique du système d-information.

Pour de plus amples informations, veuillez consulter le cahier des charges ou contacter Camille Exemplaire, \
Responsable de l-Unité Pilotage et Méthodes, par courriel à camille.exemplaire@exemple.ch .

## Qualifications ##

 *  Expérience professionnelle de 5 ans en gestion de projet, titre jugé équivalent&nbsp;;
 *  Maîtrise de la modélisation des processus métier et de Jira ou outil équivalent.

Les entretiens de recrutement se dérouleront dès mi-janvier 2027.

## QUI SOMMES-NOUS? ##

La Direction générale de l-Exemple (DGEX) œuvre pour la vie sociale. Nos 300 collaborateurs et \
collaboratrices travaillent au quotidien. Vie professionnelle et vie privée, éthique professionnelle.

## Pourquoi nous rejoindre? ##

Équilibre entre vie professionnelle et vie privée, diversité, avantages.
"""


def test_mots_cles_precis_sur_une_annonce_bruitee():
    from jobsearch.motscles import VERSION, analyser
    r = analyser("Gestion de projet. Transformation numérique.", ANNONCE_BRUITEE, "Canton Exemple")
    termes = {t for t, _ in r["presents"] + r["absents"]}
    assert r["version"] == VERSION
    assert {"transformation numerique", "processus metier", "gestion de projet"} <= termes
    tout = " ".join(termes)
    # Entités HTML, apostrophes en tirets, ligatures, noms de personnes, sigles et noms des services,
    # présentation de l'employeur, mots vagues : rien de tout cela n'est un mot-clé.
    for bruit in ("nbsp", "l-unite", "uvre", "camille", "exemplaire", "dgex", "upm", "direction generale",
                  "unite pilotage", "vie", "equivalent", "professionnelle", "collaborateurs", "coherence",
                  "consulter", "entretiens", "maitrise"):
        assert bruit not in tout.split() and bruit not in termes, bruit
    assert not any(t.startswith("direction") or "pilotage et methodes" in t for t in termes)


def test_normaliser_et_passages_du_poste():
    assert ats.normaliser("numérique&nbsp;; l-Unité qu-ils\\-les â--- œuvre") == "numérique ; l'Unité qu'ils-les   œuvre"
    assert ats.mots("mise en œuvre a--- c++ c# ci/cd") == ["mise", "en", "oeuvre", "a", "c++", "c#", "ci/cd"]
    texte = "**Your role:**\n" + "Python data engineering pipelines. " * 8 + "\n**We offer**\nGym, free lunch.\n"
    utile = ats.passages_du_poste(texte)
    assert "Python" in utile and "lunch" not in utile
    assert ats.passages_du_poste("Contact : jo@x.ch") == "Contact : jo@x.ch"   # trop court : l'annonce entière
    assert ats.personnes("Questions : Mme Jeanne Dupont ou paul-henri.martin@x.ch") >= {"jeanne", "dupont",
                                                                                       "paul", "henri", "martin"}
    assert ats.organismes("Office fédéral de la statistique (OFS) et Jira (JIRA)") == (
        {"ofs"}, {"office federal de la statistique"})
    assert ats.organismes("") == (set(), set())


def test_formes_d_un_meme_terme_regroupees():
    presents, absents = ats.couverture("", "client, client ; clients. conduite de projets ; conduite des projets", 30)
    assert dict(absents) == {"client": 3, "conduite de projets": 2}


def test_format_du_cv_mesure():
    alertes = ats.format_cv(CV)
    assert not any("Product Manager" in a or "Profil" in a for a in alertes)    # titre du poste : pas une section
    assert ats.format_cv("# X\n## Poste\n## Mes passions\n") == sorted([
        "Section « Mes passions » : titre non standard, un logiciel de tri peut ne pas la reconnaître.",
        "Aucune adresse e-mail trouvée.", "Aucun numéro de téléphone au format international.",
        "Aucune date au format MM.AAAA : les dates d'emploi doivent être lisibles par une machine."])
    assert any("« OKRS »" in a for a in ats.format_cv("OKRS et Objectives and Key Results")) is True
    assert not any("PMO" in a for a in ats.format_cv("Project Management Office (PMO)"))
