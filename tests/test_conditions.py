"""Les conditions d'utilisation : acceptées une fois par version, avant Aujourd'hui."""
from fastapi.testclient import TestClient


def test_aujourdhui_attend_les_conditions_puis_les_retient(reg, monkeypatch):
    from jobsearch import profil
    from jobsearch.web import app as appmod
    # conftest les tient pour acceptées ; ici, la vraie règle (celle de profil.conditions_a_accepter).
    vraie = lambda p=None: ((p or profil.charger()).get(profil.CONDITIONS) or {}).get("version") != profil.VERSION_CONDITIONS
    monkeypatch.setattr(profil, "conditions_a_accepter", vraie)
    monkeypatch.setattr(appmod, "_reg", lambda: type(reg)(reg.chemin))
    web = TestClient(appmod.app)
    r = web.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/conditions"
    page = web.get("/conditions").text
    assert "Limitation de responsabilité" in page and "art. 100 du Code des obligations" in page
    assert 'action="/conditions/accepter"' in page and 'class="menu-lateral"' not in page   # sans menu
    # La langue : une liste déroulante dans la barre, à gauche de « Signaler », pas des onglets.
    barre = page.split('<div class="outils-barre">', 1)[1].split("</header>", 1)[0]
    assert '<select name="langue"' in barre and '<option value="fr" lang="fr" selected>Français</option>' in barre
    assert "onglets-annonce" not in page
    en, de = web.get("/conditions?langue=en").text, web.get("/conditions?langue=de").text
    assert "Limitation of liability" in en and 'lang="en"' in en and "the French text prevails" in en
    assert "Haftungsbeschränkung" in de and "Art. 100 OR" in de and 'action="/conditions/accepter"' in de
    assert '<option value="de" lang="de" selected>Deutsch</option>' in de
    assert "Limitation de responsabilité" in web.get("/conditions?langue=xx").text       # inconnue : le français
    assert web.post("/conditions/accepter", follow_redirects=False).headers["location"] == "/"
    assert not vraie()
    assert web.get("/", follow_redirects=False).headers.get("location") != "/conditions"
    page = web.get("/conditions").text                    # acceptées : une page de réglage, sans le bouton
    assert 'action="/conditions/accepter"' not in page and 'class="menu-lateral"' in page
    assert '<div class="actions-entete"><form class="choix-langue"' in page   # la langue à droite du titre


def test_nouvelle_installation_accepter_les_conditions_mene_a_l_assistant(reg, monkeypatch, tmp_path):
    """Les conditions créent le profil : l'assistant de bienvenue (et le démarrage de la VM) ne doit pas sauter."""
    from jobsearch import config, profil
    monkeypatch.setattr(config, "CONFIG", config.RACINE / "config")                   # installation neuve
    monkeypatch.setattr("jobsearch.travailleur.client.distant", lambda: False)
    monkeypatch.setenv("JOBSEARCH_PROFIL", str(tmp_path / "neuf" / "profil.yaml"))
    profil.oublier()
    from jobsearch.web import app as appmod
    vraie = lambda p=None: ((p or profil.charger()).get(profil.CONDITIONS) or {}).get("version") != profil.VERSION_CONDITIONS
    monkeypatch.setattr(profil, "conditions_a_accepter", vraie)
    monkeypatch.setattr(appmod, "_reg", lambda: type(reg)(reg.chemin))
    assert not profil.existe()
    web = TestClient(appmod.app)
    assert web.post("/conditions/accepter", follow_redirects=False).headers["location"] == "/"
    assert profil.existe() and profil.en_accueil()
    assert web.get("/", follow_redirects=False).headers["location"] == "/bienvenue"


def test_accepter_une_nouvelle_version_ne_relance_pas_l_assistant(reg):
    """Un profil déjà rempli (sans clé d'accueil) ne repart pas dans l'assistant quand les conditions changent."""
    from jobsearch import profil
    profil.ecrire({"identite": {"prenom": "A"}})
    profil.accepter_conditions()
    assert not profil.en_accueil()
