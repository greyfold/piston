"""Une annonce ajoutée à la main : lien de plateforme, page quelconque, texte collé."""

import re
from urllib.parse import unquote

import httpx
import pytest
from fastapi.testclient import TestClient

from conftest import annonce, fixture
from jobsearch import ajout
from jobsearch.moteur import FauxMoteur
from jobsearch.sources.base import Client

TEXTE = ("Exemple SA recherche un ou une Product Manager pour son équipe à Lausanne. Vous définissez la "
         "feuille de route du produit avec les équipes et les clients, et vous suivez les indicateurs. "
         "Nous offrons un poste à 100 %, un cadre de travail agréable et des possibilités de formation. ") * 2
PAGE = ("<html><nav>Accueil Carrières Contact</nav><main><h1>Product Manager (80-100 %)</h1><p>" + TEXTE +
        "</p></main><footer>© Exemple SA</footer></html>")


def client(reponses):
    def repondre(req):
        for frag, corps in reponses.items():
            if frag in str(req.url):
                if isinstance(corps, str):
                    return httpx.Response(200, text=corps, headers={"Content-Type": "text/html"})
                return httpx.Response(200, json=corps)
        return httpx.Response(404)
    return Client(pause=0, transport=httpx.MockTransport(repondre))


@pytest.fixture(autouse=True)
def jamais_chrome(monkeypatch):
    from jobsearch.sources import page_ia, base
    def interdit(url, attente_ms=5000):
        raise base.RouteCassee("Chrome interdit en test")
    monkeypatch.setattr(page_ia, "html_rendu", interdit)


def test_lien_job_room_par_la_route(reg):
    brut = fixture("jobroom_detail.json")
    url = "https://www.job-room.ch/job-detail/%s" % brut["id"]
    r = ajout.ajouter(reg, url, client=client({"/jobAdvertisements/": brut}))
    f = reg.get(r["empreinte"])
    # Rien à trancher : l'avoir ajoutée, c'est l'avoir choisie.
    assert r["nouvelle"] and r["retenue"] and f["statut"] == "retenue" and "retenue" in r["message"]
    assert f["sources"] == ["job-room"] and f["ids_source"] == ["job-room:%s" % brut["id"]]
    assert f["texte_origine"] == "plateforme" and f["extra"]["ajout_manuel"]
    assert any("ajoutée à la main · route job-room" in j["texte"] for j in reg.journal(r["empreinte"]))
    # Le même lien une seconde fois : rien n'est dupliqué.
    r2 = ajout.ajouter(reg, url, client=client({"/jobAdvertisements/": brut}))
    assert r2["empreinte"] == r["empreinte"] and not r2["nouvelle"] and "déjà au registre" in r2["message"]
    assert reg.stats()["total"] == 1


def test_lien_jobs_ch(reg):
    doc = fixture("jobup_detail.json")
    url = "https://www.jobs.ch/fr/offres-emplois/detail/%s/" % doc["job_id"]
    a = ajout.plateforme(url, client({"jobs.ch/api/v1/public/search/job/": doc}))
    assert a.source == "jobs-ch" and a.id_source == doc["job_id"] and a.texte
    assert ajout.plateforme("https://www.exemple.ch/offre/1", client({})) is None


def test_texte_colle_avec_employeur_et_intitule_sans_ia(reg):
    r = ajout.ajouter(reg, texte=TEXTE, entreprise="Exemple SA", titre="Product Manager", lieu="Lausanne")
    f = reg.get(r["empreinte"])
    assert f["sources"] == ["ajout-manuel"] and f["ids_source"][0].startswith("ajout-manuel:texte-")
    assert f["canton"] == "VD" and f["texte"] == TEXTE.strip() and f["requetes"] == ["ajout manuel"]


def test_page_quelconque_lue_par_le_moteur(reg):
    lu = ajout.Lecture(est_une_annonce=True, entreprise="Exemple SA", titre="Product Manager (80-100 %)",
                       lieu="Lausanne", taux_min=80, taux_max=100, duree="indéterminée", publiee_le="",
                       debut="Product Manager (80-100 %) Exemple SA recherche un ou une",
                       fin="un cadre de travail agréable et des possibilités de formation.")
    c = FauxMoteur([lu])
    url = "https://www.exemple.ch/carrieres/pm"
    r = ajout.ajouter(reg, url, client=client({"exemple.ch": PAGE}), c=c)
    f = reg.get(r["empreinte"])
    assert f["titre"] == "Product Manager (80-100 %)" and f["entreprise"] == "Exemple SA"
    assert f["taux_min"] == 80 and f["permanent"] is True and f["url_postuler"] == url
    assert f["texte"].startswith("### Product Manager") and "Accueil Carrières" not in f["texte"]
    assert f["texte"].endswith("possibilités de formation.") and "©" not in f["texte"]
    assert "Accueil Carrières" not in c.appels[0][1]                 # menus retirés avant l'envoi


def test_intitule_invente_ecarte(reg):
    lu = ajout.Lecture(est_une_annonce=True, entreprise="Exemple SA", titre="Chief Product Officer", lieu="",
                       taux_min=0, taux_max=0, duree="", publiee_le="", debut="", fin="")
    with pytest.raises(ajout.AjoutRefuse, match="intitulé introuvable"):
        ajout.ajouter(reg, texte=TEXTE, c=FauxMoteur([lu]))
    assert reg.stats()["total"] == 0


def test_sans_ia_il_faut_employeur_et_intitule(reg):
    with pytest.raises(ajout.AjoutRefuse, match="à indiquer"):
        ajout.ajouter(reg, texte=TEXTE)                    # moteur absent (conftest)


def test_linkedin_demande_le_texte(reg):
    with pytest.raises(ajout.AjoutRefuse, match="LinkedIn ne se lit pas ici"):
        ajout.ajouter(reg, "https://www.linkedin.com/jobs/view/123", client=client({}))
    r = ajout.ajouter(reg, "https://www.linkedin.com/jobs/view/123", TEXTE, "Exemple SA", "Product Manager")
    assert reg.get(r["empreinte"])["url"] == "https://www.linkedin.com/jobs/view/123"


def test_le_pre_tri_n_ecarte_pas_une_annonce_choisie(reg):
    r = ajout.ajouter(reg, texte=TEXTE, entreprise="Exemple SA", titre="Senior Software Engineer")
    f = reg.get(r["empreinte"])
    assert f["statut"] == "retenue" and r["pre_tri"]
    assert "Le pré-tri l'aurait écartée" in r["message"]
    assert any("aurait été écartée" in j["texte"] for j in reg.journal(r["empreinte"]))


def test_annonce_ecartee_par_le_pre_tri_retenue(reg):
    e = annonce(reg, entreprise="Exemple SA", titre="Product Manager", statut="C", passe_ecart=1, motif="Hors région")
    r = ajout.ajouter(reg, texte=TEXTE, entreprise="Exemple SA", titre="Product Manager")
    f = reg.get(e)
    assert r["empreinte"] == e and r["retenue"] and f["statut"] == "retenue"
    assert f["motif"] is None and f["passe_ecart"] is None and "« non »" in r["message"]
    assert any("était écartée : Hors région" in j["texte"] for j in reg.journal(e))


def test_tri_pas_encore_ouvert_remise_a_trancher(reg):
    # Profil incomplet (tri fermé) : rien n'est retenu, l'annonce écartée revient seulement à trancher.
    e = annonce(reg, entreprise="Exemple SA", titre="Product Manager", statut="C", passe_ecart=1, motif="Hors région")
    r = ajout.ajouter(reg, texte=TEXTE, entreprise="Exemple SA", titre="Product Manager", retenir=False)
    assert r["empreinte"] == e and not r["retenue"] and reg.get(e)["statut"] == "nouvelle"
    assert "remise à trancher" in r["message"]
    r = ajout.ajouter(reg, texte=TEXTE, entreprise="Autre SA", titre="Product Manager", retenir=False)
    assert reg.get(r["empreinte"])["statut"] == "nouvelle" and not r["retenue"]


@pytest.mark.parametrize("statut", ["nouvelle", "A", "B", "C"])
def test_deja_au_registre_retenue(reg, statut):
    # Même une annonce dite « non » plus tôt : l'ajouter à nouveau est la décision la plus récente.
    e = annonce(reg, entreprise="Exemple SA", titre="Product Manager", statut=statut, passe_ecart=3 if statut == "C" else None)
    r = ajout.ajouter(reg, texte=TEXTE, entreprise="Exemple SA", titre="Product Manager")
    assert r["empreinte"] == e and r["retenue"] and reg.get(e)["statut"] == "retenue" and not r["nouvelle"]


@pytest.mark.parametrize("statut", ["retenue", "candidature", "entretien", "refus"])
def test_candidature_engagee_inchangee(reg, statut):
    e = annonce(reg, entreprise="Exemple SA", titre="Product Manager", statut=statut)
    r = ajout.ajouter(reg, texte=TEXTE, entreprise="Exemple SA", titre="Product Manager")
    assert r["empreinte"] == e and not r["retenue"] and reg.get(e)["statut"] == statut
    assert "rien n'est dupliqué" in r["message"]


def test_decouper_garde_le_texte_si_les_bornes_manquent():
    assert ajout.decouper(TEXTE, "mots absents du texte ici", "autres mots absents") == TEXTE
    assert ajout.decouper(TEXTE, "", "") == TEXTE


@pytest.fixture
def web(reg, monkeypatch):
    from jobsearch.web import app as appmod
    monkeypatch.setattr(appmod, "_reg", lambda: type(reg)(reg.chemin))
    return TestClient(appmod.app)


def test_page_et_formulaire(web, reg):
    assert 'action="/offres/ajouter"' in web.get("/offres/ajouter").text
    # Sur Offres et Aujourd'hui, « Ajouter une annonce » ouvre une modale qui porte le formulaire.
    for page in (web.get("/offres").text, web.get("/").text):
        assert 'data-ouvrir-modale="ajout-annonce"' in page and '<dialog class="modale large" id="ajout-annonce"' in page
        assert 'action="/offres/ajouter" data-occupe=' in page and 'href="/offres/ajouter"' not in page
        # Divulgation progressive : seul le lien se voit ; le texte s'ouvre à la demande, l'évaluation suit toujours.
        modale = page.split('id="ajout-annonce"')[1].split("</dialog>")[0]
        assert 'id="ajout-annonce-bloc-texte" hidden' in modale and 'data-afficher="ajout-annonce-bloc-texte"' in modale
        assert 'name="entreprise"' not in modale and 'type="checkbox"' not in modale
        assert '<input type="hidden" name="evaluer" value="1">' in modale
        assert 'data-vide-desactive' in modale    # « Ajouter » désactivé tant que rien n'est saisi (champs.js)
    r = web.post("/offres/ajouter", data={"texte": TEXTE, "entreprise": "Exemple SA", "titre": "Product Manager"},
                 follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/annonce/")
    reg.cx.rollback()
    assert reg.stats()["par_statut"] == {"retenue": 1}
    refus = web.post("/offres/ajouter", data={"texte": TEXTE, "lieu": "Morges"})
    assert refus.status_code == 200 and "Refusé" in refus.text and "Morges" in refus.text
    # Le refus n'ouvre que ce qui manque : le texte pour un lien LinkedIn, l'employeur et l'intitulé sinon.
    refus = web.post("/offres/ajouter", data={"url": "https://www.linkedin.com/jobs/view/1"}).text
    assert "Refusé" in refus and 'id="ajout-annonce-bloc-texte">' in refus and 'name="entreprise"' not in refus


def test_ajout_retenu_puis_evaluation_puis_dossier(web, reg, monkeypatch):
    # Rien à trancher : la note se calcule, puis le dossier se prépare, sans autre clic.
    from jobsearch import dossier
    from jobsearch.web import app as appmod
    lances, evaluees = [], []
    monkeypatch.setattr(dossier, "produire_en_tache", lambda emp, reg=None: lances.append(emp))
    monkeypatch.setattr(ajout, "a_evaluer", lambda reg, emp: True)
    monkeypatch.setattr(ajout, "evaluer_en_tache", lambda emp, puis=None: (evaluees.append(emp), puis and puis()))
    monkeypatch.setattr(appmod, "_refus_retenir", lambda p: None)
    r = web.post("/offres/ajouter", data={"texte": TEXTE, "entreprise": "Exemple SA", "titre": "Product Manager",
                                          "evaluer": "1"}, follow_redirects=False)
    reg.cx.rollback()
    e = r.headers["location"].split("/annonce/")[1].split("?")[0]
    assert reg.get(e)["statut"] == "retenue" and evaluees == [e] and lances == [e]
    assert "puis le dossier" in unquote(r.headers["location"])
    # Sans évaluation à faire, le dossier part tout de suite.
    monkeypatch.setattr(ajout, "a_evaluer", lambda reg, emp: False)
    autre = TEXTE.replace("Exemple SA", "Autre SA").replace("Lausanne", "Sion")
    r = web.post("/offres/ajouter", data={"texte": autre, "entreprise": "Autre SA", "titre": "Data Analyst",
                                          "evaluer": "1"}, follow_redirects=False)
    assert len(lances) == 2 and len(evaluees) == 1 and "dossier se prépare" in unquote(r.headers["location"])


def test_ajout_tri_ferme_reste_a_trancher(web, reg, monkeypatch):
    from jobsearch import dossier
    from jobsearch.web import app as appmod
    lances = []
    monkeypatch.setattr(dossier, "produire_en_tache", lambda emp, reg=None: lances.append(emp))
    monkeypatch.setattr(appmod, "_refus_retenir", lambda p: "renseigne d'abord ton parcours")
    web.post("/offres/ajouter", data={"texte": TEXTE, "entreprise": "Exemple SA", "titre": "Product Manager"},
             follow_redirects=False)
    reg.cx.rollback()
    assert reg.stats()["par_statut"] == {"nouvelle": 1} and not lances


def test_evaluation_en_cours_affichee(web, reg):
    e = annonce(reg, texte=TEXTE)
    ajout.EN_COURS.add(e)
    try:
        assert "Évaluation en cours" in web.get("/annonce/" + e).text
    finally:
        ajout.EN_COURS.discard(e)


@pytest.mark.parametrize("brut, propre", [
    ("https://www.manpower.ch/en/job/641204//linkedin?utm_source=linkedin&igbTracker=978977973&referer=linkedin.com",
     "https://www.manpower.ch/en/job/641204//linkedin"),
    ("https://jobs.exemple.ch/offre?id=42&utm_campaign=x&gclid=abc", "https://jobs.exemple.ch/offre?id=42"),
    ("https://www.exemple.ch/carrieres/pm", "https://www.exemple.ch/carrieres/pm"),
])
def test_lien_sans_parametres_de_suivi(brut, propre):
    assert ajout.nettoyer(brut) == propre


def test_lien_garde_sans_suivi(reg):
    r = ajout.ajouter(reg, "https://www.exemple.ch/pm?utm_source=linkedin&id=7", TEXTE, "Exemple SA", "Product Manager")
    f = reg.get(r["empreinte"])
    assert f["url"] == f["url_postuler"] == "https://www.exemple.ch/pm?id=7"
    assert f["ids_source"] == ["ajout-manuel:https://www.exemple.ch/pm?id=7"]


def test_meme_poste_deja_postule_rejoint_la_candidature(reg):
    # 05.11 : l'OMPI ajoutée à la main sous son nom français, déjà postulée le 29.10 (Indeed, en anglais).
    a = annonce(reg, entreprise="World Intellectual Property Organization", titre="UX Lead",
                statut="candidature", postulee_le="2026-10-29")
    texte = TEXTE.replace("Exemple SA", "L'OMPI").replace("Product Manager", "UX Lead")
    r = ajout.ajouter(reg, texte=texte, entreprise="Organisation Mondiale de la Propriété Intellectuelle (OMPI / WIPO)",
                      titre="UX Lead")
    assert r["empreinte"] == a and not r["nouvelle"] and "Même poste déjà au registre" in r["message"]
    doublon = [f for f in reg.liste(["doublon"])]
    assert len(doublon) == 1 and doublon[0]["extra"]["doublon_de"] == a


@pytest.mark.parametrize("url, valide", [
    ("https://www.exemple.ch/offre/42", True), ("http://exemple.ch", True), ("https://jobs.exemple.co.uk/pm?id=7", True),
    ("https://exemple", False), ("www.exemple.ch", False), ("exemple.ch", False), ("https://", False),
    ("ftp://exemple.ch", False), ("https://www.", False), ("https://exemple.c", False),
])
def test_lien_valide(url, valide):
    """Un lien d'annonce : http(s)://, www. ou non, un domaine avec son extension ; refusé sinon, avant toute lecture."""
    assert bool(ajout.URL_VALIDE.match(url)) is valide
    if not valide:
        with pytest.raises(ajout.AjoutRefuse, match="lien incomplet"):
            ajout.preparer(url)


def test_meme_regle_de_lien_dans_la_page():
    """champs.js garde « Ajouter » désactivé avec la même règle que le serveur."""
    from pathlib import Path
    js = (Path(ajout.__file__).parent / "web" / "static" / "champs.js").read_text(encoding="utf-8")
    regle = re.search(r"var LIEN = /(.+)/i;", js).group(1).replace("\\/", "/")
    assert regle == ajout.URL_VALIDE.pattern


def test_evaluation_en_tache_puis_la_suite_meme_en_echec(reg, monkeypatch):
    """Le texte collé : l'évaluation tourne, puis le dossier, que l'évaluation ait réussi ou non."""
    import threading
    from jobsearch import evaluation
    e = annonce(reg, statut="retenue", texte="x")
    monkeypatch.setattr(ajout, "Registre", lambda: type(reg)(reg.chemin))
    def en_panne(r, lot):
        raise RuntimeError("IA absente (test)")
    monkeypatch.setattr(evaluation, "evaluer_lot", en_panne)
    fait = threading.Event()
    ajout.evaluer_en_tache(e, puis=fait.set)
    assert fait.wait(5)
    assert e not in ajout.EN_COURS
    assert any("évaluation impossible" in j["texte"] for j in reg.journal(e))
