"""Statistiques des candidatures : fermées avant cinq envois, puis chiffres, rythme et détail par source."""

import datetime as dt
from html import unescape

import pytest
from fastapi.testclient import TestClient

from conftest import annonce
from jobsearch import statistiques

LUNDI = dt.date(2026, 12, 14)          # un lundi


def _envoyer(reg, n, debut=0, **champs):
    for i in range(debut, debut + n):
        f = {"titre": "Poste %d" % i, "statut": "candidature", "postulee_le": "2026-12-01"}
        f.update(champs)
        annonce(reg, **f)


@pytest.fixture
def web(reg, monkeypatch):
    from jobsearch.web import app as appmod
    monkeypatch.setattr(appmod, "_reg", lambda: type(reg)(reg.chemin))
    return TestClient(appmod.app)


def test_fermees_avant_le_seuil(reg):
    annonce(reg, titre="Retenue", statut="retenue")                  # pas envoyée : ne compte pas
    annonce(reg, titre="Nouvelle", statut="nouvelle")
    _envoyer(reg, statistiques.SEUIL - 1)
    assert statistiques.etat(reg) == {"ouvertes": False, "envoyees": 4, "seuil": 5, "manque": 1}
    assert statistiques.calculer(reg, LUNDI) is None
    annonce(reg, titre="Refusée", statut="refus", postulee_le="2026-12-02")   # un refus a été envoyé
    assert statistiques.ouvertes(reg) and statistiques.etat(reg)["manque"] == 0


def test_base_vide(reg):
    assert statistiques.etat(reg) == {"ouvertes": False, "envoyees": 0, "seuil": 5, "manque": 5}
    assert statistiques.calculer(reg) is None


def test_chiffres(reg):
    _envoyer(reg, 3, sources=["jobup"], canal_envoi="courriel")
    annonce(reg, titre="Entretien", statut="entretien", postulee_le="2026-12-01", reponse_le="2026-12-08",
            sources=["job-room"])
    annonce(reg, titre="Offre", statut="offre", postulee_le="2026-11-20", reponse_le="2026-11-24",
            sources=["job-room", "jobup"])
    annonce(reg, titre="Refus", statut="refus", postulee_le="2026-12-03", reponse_le="2026-12-05", sources=[])
    annonce(reg, titre="Accusé", statut="candidature", postulee_le="2026-12-10", reponse_le="2026-12-11")
    s = statistiques.calculer(reg, LUNDI)
    assert s["envoyees"] == 7 and s["reponses"] == 4 and s["taux_reponse"] == 57
    assert s["entretiens"] == 2 and s["taux_entretien"] == 29 and s["offres"] == 1 and s["refus"] == 1
    assert s["en_attente"] == 3
    assert s["delai_median"] == 3                                      # 7, 4, 2 et 1 jours
    sources = {l["nom"]: l for l in s["par_source"]}
    assert sources["jobup"]["envoyees"] == 5 and sources["jobup"]["entretiens"] == 1     # une offre multi-sources
    assert sources["job-room"] == {"nom": "job-room", "envoyees": 2, "reponses": 2, "entretiens": 2,
                                   "taux_reponse": 100, "taux_entretien": 100}
    assert sources["inconnue"]["envoyees"] == 1                       # sans source
    assert s["par_source"][0]["nom"] == "jobup"                        # la plus fournie d'abord
    assert s["par_canal"] == [{"nom": "courriel", "envoyees": 3, "reponses": 0, "entretiens": 0,
                               "taux_reponse": 0, "taux_entretien": 0}]


def test_delai_median_ignore_les_dates_illisibles_ou_inversees(reg):
    _envoyer(reg, 3)
    annonce(reg, titre="Illisible", statut="refus", postulee_le="bientôt", reponse_le="2026-12-05")
    annonce(reg, titre="Inversée", statut="refus", postulee_le="2026-12-10", reponse_le="2026-12-01")
    s = statistiques.calculer(reg, LUNDI)
    assert s["delai_median"] is None and s["reponses"] == 2


def test_rythme_des_semaines(reg):
    _envoyer(reg, 2, postulee_le="2026-12-14")                          # cette semaine (lundi)
    _envoyer(reg, 4, debut=2, postulee_le="2026-12-09T10:00:00")        # la semaine du 7
    _envoyer(reg, 1, debut=6, postulee_le="2026-10-01")                 # trop ancienne
    _envoyer(reg, 1, debut=7, postulee_le="2026-12-20")                 # dans le futur : ignorée
    _envoyer(reg, 1, debut=8, postulee_le=None)                         # sans date
    r = statistiques.calculer(reg, LUNDI)["rythme"]
    assert len(r) == statistiques.SEMAINES and r[0]["debut"] == "2026-10-26" and r[-1]["debut"] == "2026-12-14"
    assert r[-1] == {"debut": "2026-12-14", "n": 2, "part": 50, "en_cours": True}
    assert r[-2] == {"debut": "2026-12-07", "n": 4, "part": 100, "en_cours": False}
    assert sum(x["n"] for x in r) == 6


def test_page_fermee(web, reg):
    _envoyer(reg, 2)
    html = unescape(web.get("/statistiques").text)
    assert '<h1 class="titre-vide" id="etat-vide-titre">Tes statistiques arrivent bientôt</h1>' in html
    assert "tu en as envoyé 2, encore 3" in html and "<table" not in html.split("<main>")[1]
    assert 'href="/statistiques"' not in html.split("</aside>")[0]       # pas dans le menu


def test_page_ouverte_et_menu(web, reg):
    _envoyer(reg, 4, sources=["jobup"])
    annonce(reg, titre="Entretien", statut="entretien", postulee_le="2026-12-01", reponse_le="2026-12-04",
            sources=["<script>x</script>"], canal_envoi="formulaire")
    r = web.get("/statistiques")
    assert r.status_code == 200
    html = r.text
    menu, contenu = html.split("</aside>")[0], html.split("<main>")[1]
    assert '<a href="/statistiques" class="actif" aria-current="page">' in menu
    assert "<h1>Statistiques</h1>" in contenu and 'class="chiffres"' in contenu and "etat-vide" not in contenu
    assert "<h2>Par source</h2>" in contenu and "<h2>Par canal d&#39;envoi</h2>" in contenu
    assert "<script>x</script>" not in contenu and "&lt;script&gt;" in contenu      # échappé
    assert 'class="progression" role="progressbar"' in contenu
    assert 'href="/statistiques"' in web.get("/candidatures").text.split("</aside>")[0]


def test_menu_sans_base_lisible(web, monkeypatch):
    from jobsearch.web import app as appmod
    def cassee():
        raise RuntimeError("base illisible")
    monkeypatch.setattr(appmod.stats_mod, "ouvertes", lambda reg: cassee())
    assert appmod._stats_ouvertes() is False
