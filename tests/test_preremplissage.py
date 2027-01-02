import pytest

from conftest import annonce
from jobsearch import preremplissage
from jobsearch.navigateur import valeurs_jobroom

pytestmark = pytest.mark.usefixtures("jobroom_en_service")   # code des preuves Job-Room, coupé en version 1

ENVOI = """## 5. Job-Room

| Champ | Valeur |
|---|---|
| Raison sociale | Association des Communes Genevoises (ACG) |
| Lieu | Esplanade de Pont-Rouge 3, 1212 Grand-Lancy |
| Désignation exacte du poste | Directeur-trice adjoint-e, « Projets et de l'innovation » |
"""


def test_page_de_confirmation():
    from jobsearch.navigateur import candidature_envoyee
    ok = "https://www.jobup.ch/fr/application/ok/4b981fe4-64e0-4f39-acc1-54d24d5dea2b/de5ce2c9-b93d-4926-9ed6-7ec0211a3a06/"
    assert candidature_envoyee(ok, "", True)
    assert candidature_envoyee("https://career5.successfactors.eu/x", "Your application has been submitted", False)
    assert not candidature_envoyee("https://career5.successfactors.eu/x", "Your application has been submitted", True)
    assert not candidature_envoyee("https://www.jobup.ch/fr/application/create/de5ce2c9/", "Candidature simplifiée", True)
    assert not candidature_envoyee("https://www.jobup.ch/fr/emplois/detail/de5ce2c9/", "Merci pour votre intérêt", False)


def test_noter_envoi_une_seule_fois(reg, monkeypatch):
    from jobsearch import notify
    monkeypatch.setattr("jobsearch.db.chemin_db", lambda: reg.chemin)
    monkeypatch.setattr(notify, "notifier", lambda *a, **k: None)
    e = annonce(reg, statut="retenue")
    msg = preremplissage.noter_envoi(e, "https://www.jobup.ch/fr/application/ok/a/b/")
    reg.cx.rollback()
    f = reg.get(e)
    assert f["statut"] == "candidature" and f["canal_envoi"] == "jobup" and "Notée envoyée" in msg
    assert "Déjà notée" in preremplissage.noter_envoi(e, "https://www.jobup.ch/fr/application/ok/a/b/")
    assert preremplissage.canal_depuis("https://career5.successfactors.eu/careers") == "SuccessFactors"


def test_valeurs_jobroom_date_d_envoi_et_adresse_de_l_annonce():
    f = {"entreprise": "ACG", "titre": "Directeur adjoint", "postulee_le": "2026-10-27", "url_postuler": "https://x.ch/apply"}
    v = valeurs_jobroom(f, ENVOI)
    assert v["date"] == "27.10.2026"                          # la date d'envoi, jamais celle du jour
    assert v["entreprise"].startswith("Association des Communes") and v["poste"].startswith("Directeur-trice")
    assert (v["rue"], v["numero"], v["npa"], v["ville"]) == ("Esplanade de Pont-Rouge", "3", "1212", "Grand-Lancy")
    assert v["lien"] == "https://x.ch/apply"


def test_lien_jobroom_au_format_accepte():
    # Job-Room refuse un lien sans https, avec paramètres de suivi et des « | ».
    brut = ("www.jobs.ch/de/stellenangebote/detail/00000000-0000-4000-8000-000000000000/?utm_source=job-room.ch"
            "&inv=ppd-p&utm_medium=affiliate&utm_campaign=wb:jobs|tg:b2c|cn:ch")
    f = {"entreprise": "Exemple SA", "titre": "Responsable", "postulee_le": "2026-11-23", "url_postuler": brut}
    assert valeurs_jobroom(f, "")["lien"] == \
        "https://www.jobs.ch/de/stellenangebote/detail/00000000-0000-4000-8000-000000000000/"
    # Le reste ne bouge pas : identifiant d'offre gardé, chemin encodé intact.
    assert valeurs_jobroom(dict(f, url_postuler="https://x.ch/job?id=42&utm_source=y#top"), "")["lien"] == \
        "https://x.ch/job?id=42"
    encode = "https://emplois.exemple.ch/job/Responsable-IT-&-Digital-%28CIO%29-%28HF%29/1234/"
    assert valeurs_jobroom(dict(f, url_postuler=encode), "")["lien"] == encode


def test_pas_de_preuve_pour_une_candidature_pas_partie(reg):
    e = annonce(reg, statut="retenue")
    with pytest.raises(preremplissage.PreremplissageImpossible):
        preremplissage.jobroom(reg, e)


def test_pas_de_seconde_preuve(reg):
    e = annonce(reg, statut="candidature", postulee_le="2026-10-20", jobroom_saisie_le="2026-10-21")
    with pytest.raises(preremplissage.PreremplissageImpossible, match="déjà saisie"):
        preremplissage.jobroom(reg, e)


def test_jetons_anti_doublon(reg):
    e = annonce(reg, entreprise="Banque Pictet & Cie SA", titre="Transformation Manager",
                statut="candidature", postulee_le="2026-10-20")
    _, jetons = preremplissage.jobroom(reg, e)
    assert jetons == ["pictet"]


def test_formulaire_sans_go_refuse(reg):
    e = annonce(reg, statut="B", url_postuler="https://x.ch")
    with pytest.raises(preremplissage.PreremplissageImpossible):
        preremplissage.employeur(reg, e)


def test_lettre_en_texte_simple():
    from jobsearch.coordonnees import texte_brut
    md = ("Lausanne, le 26 octobre 2026\n\n**Objet : candidature au poste de Directeur-trice adjoint-e**\n\n"
          "Madame, Monsieur,\n\nVoir [mon portfolio](https://www.camille-exemple.ch) et *mes* projets.\n\n\n\n"
          "* une puce\n\nCamille Exemple")
    t = texte_brut(md)
    assert "**" not in t and "*" not in t and "[" not in t
    assert "Objet : candidature au poste de Directeur-trice adjoint-e" in t
    assert "Voir mon portfolio et mes projets." in t and "- une puce" in t and "\n\n\n" not in t


LETTRE_MD = """Anecdote : note de travail, jamais dans la lettre.

---

Camille Exemple
Rue de l'Exemple 1
1000 Ville
camille@example.ch

Entreprise SA
2000 Autreville

Ville, le 26 octobre 2026

**Objet : candidature au poste de cheffe de projet**

Madame, Monsieur,

Premier paragraphe de la lettre.

Je me réjouis de vous rencontrer.

Avec mes salutations distinguées,

Camille Exemple
"""


def test_corps_de_lettre_sans_entetes_ni_objet():
    from jobsearch.lettre import corps_lettre
    c = corps_lettre(LETTRE_MD)
    assert c.startswith("Madame, Monsieur,\n\nPremier paragraphe") and c.endswith("distinguées,\n\nCamille Exemple")
    for absent in ("Anecdote", "Rue de l'Exemple", "Entreprise SA", "26 octobre", "Objet", "camille@"):
        assert absent not in c


@pytest.mark.parametrize("salutation", ["Dear Hiring Team,", "Sehr geehrte Damen und Herren,", "Monsieur Exemple,",
                                        "Madame la Directrice,", "Chère Madame,", "Gentile Signora,"])
def test_corps_de_lettre_salutations(salutation):
    from jobsearch.lettre import corps_lettre
    md = "Ville, 26 October 2026\n\n**Subject: Application**\n\n%s\n\nBody.\n\nCamille" % salutation
    assert corps_lettre(md) == "%s\n\nBody.\n\nCamille" % salutation


def test_corps_de_lettre_destinataire_sur_une_ligne():
    from jobsearch.lettre import corps_lettre
    # « Madame Exemple » seul sur sa ligne est le destinataire, pas la salutation : date et objet restent dehors.
    md = "Madame Exemple\n\nVille, le 26 octobre 2026\n\n**Objet : poste**\n\nMadame,\n\nCorps.\n\nCamille"
    assert corps_lettre(md) == "Madame,\n\nCorps.\n\nCamille"
    # Date en fin de lettre (lettre faite de paragraphes courts) : la salutation du haut reste le début.
    assert corps_lettre("Bonjour,\n\nCorps.\n\nVille, le 26 octobre 2026\n\nCamille").startswith("Bonjour,")


def test_corps_de_lettre_sans_salutation_ni_entete():
    from jobsearch.lettre import corps_lettre
    # Pas de salutation reconnue : tout ce qui suit l'objet (ou la date).
    assert corps_lettre("Ville, le 26 octobre 2026\n\nObjet : poste\n\nÀ qui de droit\n\nCorps.") \
        == "À qui de droit\n\nCorps."
    assert corps_lettre("Ville, le 26 octobre 2026\n\nCorps.") == "Corps."
    # Ni date, ni objet, ni salutation : la lettre entière ; une salutation plus bas que la tête n'est pas cherchée.
    long_ = "Un long paragraphe. " * 20
    assert corps_lettre("Intro.\n\n%s\n\nBonjour,\n\nFin." % long_).startswith("Intro.")
    assert corps_lettre("") == "" and corps_lettre(None) == ""


def test_formulaire_recoit_le_corps_de_la_lettre(reg, tmp_path, monkeypatch):
    e = annonce(reg, statut="retenue", url_postuler="https://x.ch")
    (tmp_path / "Lettre.md").write_text(LETTRE_MD, encoding="utf-8")
    monkeypatch.setattr(preremplissage, "_dossier", lambda reg, f: tmp_path)
    monkeypatch.setattr(preremplissage.dmod, "mettre_a_date", lambda reg, emp: None)
    monkeypatch.setattr(preremplissage, "documents", lambda chemin, f: {})
    _, valeurs, _ = preremplissage.employeur(reg, e)
    assert valeurs["lettre"].startswith("Madame, Monsieur,") and "Objet" not in valeurs["lettre"]
