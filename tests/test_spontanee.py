"""Candidature spontanée : un employeur choisi, sans annonce, retenu d'office et son dossier lancé."""

from urllib.parse import unquote

import httpx
import pytest
from fastapi.testclient import TestClient

from conftest import annonce
from jobsearch import dossier, evaluation, spontanee
from jobsearch.sources.base import Client

PAGE = ("<html><nav>Accueil Contact</nav><main><h1>Exemple SA</h1><p>" +
        "Exemple SA conçoit des outils de planification pour les hôpitaux romands depuis vingt ans. " * 6 +
        "</p></main></html>")


def client(reponses):
    def repondre(req):
        for frag, corps in reponses.items():
            if frag in str(req.url):
                return httpx.Response(200, text=corps, headers={"Content-Type": "text/html"})
        return httpx.Response(404)
    return Client(pause=0, transport=httpx.MockTransport(repondre))


@pytest.fixture(autouse=True)
def jamais_chrome(monkeypatch):
    from jobsearch.sources import page_ia, base
    def interdit(url, attente_ms=5000):
        raise base.RouteCassee("Chrome interdit en test")
    monkeypatch.setattr(page_ia, "html_rendu", interdit)


def test_creee_retenue_avec_le_site_lu(reg):
    r = spontanee.ajouter(reg, "Exemple SA", "Product Manager", lieu="Lausanne", site="https://www.exemple.ch/?utm_source=x",
                          contact="Alex Martin", envoi="rh@exemple.ch", pourquoi="Leur outil m'a servi au travail.",
                          client=client({"exemple.ch": PAGE}))
    f = reg.get(r["empreinte"])
    assert r["nouvelle"] and "Candidature spontanée créée" in r["message"]
    assert f["statut"] == "retenue" and f["sources"] == [spontanee.SOURCE] and spontanee.est_spontanee(f)
    assert f["titre"] == "Product Manager" and f["url"] == "https://www.exemple.ch/" and f["url_postuler"] == ""
    assert f["langue"] == "fr" and f["texte_origine"] == "spontanee" and not f["delai_postulation"]
    cs = f["extra"]["candidature_spontanee"]
    assert cs["contact"] == "Alex Martin" and cs["envoi"] == "rh@exemple.ch" and cs["le"]
    # Le texte rassemble la saisie et la page de l'employeur ; il dit qu'il n'y a pas d'annonce.
    assert "Aucune annonce publiée" in f["texte"] and "Leur outil m'a servi" in f["texte"]
    assert "outils de planification pour les hôpitaux" in f["texte"]
    assert any("candidature spontanée · site lu" in j["texte"] for j in reg.journal(r["empreinte"]))
    # Rien à noter : l'évaluation d'adéquation la laisse de côté.
    assert all(x["empreinte"] != r["empreinte"] for x in evaluation.a_evaluer(reg, texte_profil="P"))


def test_site_illisible_ne_bloque_rien(reg):
    r = spontanee.ajouter(reg, "Exemple SA", "Product Manager", site="https://www.exemple.ch", client=client({}))
    f = reg.get(r["empreinte"])
    assert f["statut"] == "retenue" and "n'a pas pu être lu" in r["message"]
    assert "Ce que dit le site" not in f["texte"]


def test_lien_du_formulaire_et_langue(reg):
    r = spontanee.ajouter(reg, "Beispiel AG", "Produktmanager", envoi="https://jobs.beispiel.ch/initiativ?gclid=1",
                          langue="de", client=client({}))
    f = reg.get(r["empreinte"])
    assert f["url_postuler"] == "https://jobs.beispiel.ch/initiativ" and f["langue"] == "de"
    assert "Initiativbewerbung" in f["texte"] and "Angestrebte Stelle : Produktmanager" in f["texte"]
    # Une langue inconnue retombe sur le français.
    a, _, infos = spontanee.preparer("X SA", "Analyste", langue="xx")
    assert infos["langue"] == "fr" and "Candidature spontanée" in a.texte


@pytest.mark.parametrize("champs, attendu", [
    ({"entreprise": "", "poste": "PM"}, "l'employeur"),
    ({"entreprise": "X", "poste": "  "}, "le poste visé"),
    ({"entreprise": "X", "poste": "PM", "site": "exemple.ch"}, "lien du site incomplet"),
    ({"entreprise": "X", "poste": "PM", "site": "javascript:alert(1)"}, "lien du site incomplet"),
    ({"entreprise": "X", "poste": "PM", "envoi": "pas une adresse"}, "e-mail ou un lien"),
    ({"entreprise": "X" * 201, "poste": "PM"}, "200 caractères"),
])
def test_saisie_refusee(reg, champs, attendu):
    with pytest.raises(spontanee.SpontaneeRefusee, match=attendu):
        spontanee.ajouter(reg, client=client({}), **champs)
    assert reg.stats()["total"] == 0


def test_pas_de_doublon(reg):
    r = spontanee.ajouter(reg, "Exemple SA", "Product Manager", client=client({}))
    r2 = spontanee.ajouter(reg, "Exemple SA", "Product Manager", client=client({}))
    assert r2["empreinte"] == r["empreinte"] and not r2["nouvelle"] and "déjà créée" in r2["message"]
    # Le même poste déjà au registre comme annonce : rien n'y est changé.
    e = annonce(reg, entreprise="Autre SA", titre="Analyste", statut="C", passe_ecart=3, motif="Pas go")
    r3 = spontanee.ajouter(reg, "Autre SA", "Analyste", client=client({}))
    f = reg.get(e)
    assert r3["empreinte"] == e and "déjà au registre" in r3["message"]
    assert f["statut"] == "C" and spontanee.SOURCE not in f["sources"]
    assert reg.stats()["total"] == 2


def test_le_dossier_recoit_la_consigne_spontanee(reg):
    r = spontanee.ajouter(reg, "Exemple SA", "Product Manager", client=client({}))
    donnees = dossier._donnees(reg.get(r["empreinte"]), None, {})
    assert "<candidature_spontanee>" in donnees and "jamais la réponse à une offre" in donnees
    e = annonce(reg, entreprise="Autre SA", titre="Analyste", statut="retenue", texte="Une annonce.")
    assert "<candidature_spontanee>" not in dossier._donnees(reg.get(e), None, {})


@pytest.fixture
def web(reg, monkeypatch):
    from jobsearch.web import app as appmod
    monkeypatch.setattr(appmod, "_reg", lambda: type(reg)(reg.chemin))
    return TestClient(appmod.app)


def test_menu_ajouter_et_modales(web):
    assert 'action="/offres/spontanee"' in web.get("/offres/spontanee").text
    for page in (web.get("/offres").text, web.get("/").text):
        menu = page.split('data-menu-ajout')[1].split("</div>\n</div>")[0]
        assert '<span>Ajouter</span>' in menu and 'aria-expanded="false"' in menu
        assert 'data-ouvrir-modale="ajout-annonce"' in menu and "Une annonce" in menu
        assert 'data-ouvrir-modale="ajout-spontanee"' in menu and "Candidature spontanée" in menu
        assert "Ajouter une annonce" not in page.split("<dialog")[0]
        modale = page.split('id="ajout-spontanee"')[1].split("</dialog>")[0]
        assert 'action="/offres/spontanee"' in modale and "data-vide-desactive" in modale
        assert 'name="entreprise" required' in modale and 'name="poste" required' in modale


def test_creation_par_la_page(web, reg, monkeypatch):
    lances = []
    monkeypatch.setattr(dossier, "produire_en_tache", lambda emp, reg=None: lances.append(emp))
    r = web.post("/offres/spontanee", data={"entreprise": "Exemple SA", "poste": "Product Manager",
                                            "contact": "<script>alert(1)</script>"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/annonce/")
    assert "Dossier en file d'attente" in unquote(r.headers["location"])
    reg.cx.rollback()
    emp = r.headers["location"].split("/annonce/")[1].split("?")[0]
    assert lances == [emp] and reg.get(emp)["statut"] == "retenue"
    sources = web.get("/annonce/%s?onglet=sources" % emp).text
    assert "Candidature spontanée" in sources and "Pas d'annonce publiée" in sources
    assert "<script>alert(1)</script>" not in sources and "&lt;script&gt;" in sources
    assert "Pas de note pour une candidature spontanée" in web.get("/annonce/%s?onglet=adequation" % emp).text


def test_refus_reprend_la_saisie(web, reg):
    refus = web.post("/offres/spontanee", data={"entreprise": "Exemple SA", "lieu": "Morges"})
    assert refus.status_code == 200 and "Refusé" in refus.text and "le poste visé" in refus.text
    assert 'value="Exemple SA"' in refus.text and 'value="Morges"' in refus.text
    reg.cx.rollback()
    assert reg.stats()["total"] == 0


def test_refus_sans_parcours(web, reg, monkeypatch):
    from jobsearch import profil
    monkeypatch.setattr(profil, "peut_trancher", lambda p: False)
    r = web.post("/offres/spontanee", data={"entreprise": "Exemple SA", "poste": "PM"})
    assert "Refusé" in r.text and "parcours" in r.text
    reg.cx.rollback()
    assert reg.stats()["total"] == 0
