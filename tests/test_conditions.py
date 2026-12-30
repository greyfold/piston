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


def test_conditions_demandent_l_accord_pour_l_envoi_au_fournisseur_d_ia(reg, monkeypatch):
    """Politique 10.5.2 du Microsoft Store : un accord explicite avant l'envoi, et comment le retirer."""
    from jobsearch.web import app as appmod
    monkeypatch.setattr(appmod, "_reg", lambda: type(reg)(reg.chemin))
    web = TestClient(appmod.app)
    for langue, accord, retrait in [("fr", "tu acceptes que l'application lui envoie", "en te déconnectant"),
                                    ("en", "you agree that the app sends it", "by signing out"),
                                    ("de", "stimmen Sie zu, dass die App ihm", "abmelden")]:
        page = " ".join(web.get("/conditions?langue=" + langue).text.split())
        assert accord in page and retrait in page
        assert all(nom in page for nom in ("Anthropic", "OpenAI", "Google", "xAI"))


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


def test_conditions_une_seule_fois_meme_si_le_profil_est_occupe_a_la_fin_de_l_accueil(reg, monkeypatch, tmp_path):
    """Windows : juste après « Voir mes offres », le profil qu'on vient de remplacer est un instant inaccessible
    (antivirus, autre processus). Il passait pour absent : Aujourd'hui redemandait les conditions."""
    from pathlib import Path
    from jobsearch import config, premiere, profil
    monkeypatch.setattr(config, "CONFIG", config.RACINE / "config")                   # installation neuve
    monkeypatch.setattr("jobsearch.travailleur.client.distant", lambda: False)
    chemin = tmp_path / "neuf" / "profil.yaml"
    monkeypatch.setenv("JOBSEARCH_PROFIL", str(chemin))
    profil.oublier()
    from jobsearch.web import app as appmod
    vraie = lambda p=None: ((p or profil.charger()).get(profil.CONDITIONS) or {}).get("version") != profil.VERSION_CONDITIONS
    monkeypatch.setattr(profil, "conditions_a_accepter", vraie)
    monkeypatch.setattr(appmod, "_reg", lambda: type(reg)(reg.chemin))
    monkeypatch.setattr(premiere, "lancer", lambda *a, **k: True)
    monkeypatch.setattr(premiere, "etat", lambda: {"etat": "finie", "sources": ["Job-Room"], "trouvees": 1, "gardees": 1,
                                                  "ecartees": 0, "motifs": [], "apercu": []})
    web = TestClient(appmod.app)
    assert web.get("/", follow_redirects=False).headers["location"] == "/conditions"
    web.post("/conditions/accepter")
    web.post("/bienvenue/recherche", data={"objectif": "partiel", "poste": "Designer", "cantons": ["GE"], "rythme": "non"})
    web.post("/bienvenue/sources", data={"sources": ["job-room"]})
    assert "Voir mes offres" in web.get("/bienvenue/offres").text
    # Après l'enregistrement de la fin de l'accueil, le fichier refuse deux fois l'accès (os.stat, sur lequel
    # repose Path.exists, puis la lecture).
    import os
    vrais = {"stat": os.stat, "read_text": Path.read_text}
    occupe = {"stat": 0, "read_text": 0}
    vrai_terminer = profil.terminer_accueil

    def terminer():
        vrai_terminer()
        occupe.update(stat=2, read_text=2)

    def refus(methode):
        def f(chose, *a, **k):
            if Path(chose) == chemin and occupe[methode] > 0:
                occupe[methode] -= 1
                raise PermissionError(13, "fichier occupé", str(chose))
            return vrais[methode](chose, *a, **k)
        return f
    monkeypatch.setattr(profil, "terminer_accueil", terminer)
    monkeypatch.setattr(profil, "PAUSE_REESSAI", 0, raising=False)
    monkeypatch.setattr(os, "stat", refus("stat"))
    monkeypatch.setattr(Path, "read_text", refus("read_text"))
    r = web.post("/bienvenue/terminer", data={"suite": "/"}, follow_redirects=False)
    assert r.headers["location"] == "/"
    r = web.get("/", follow_redirects=False)
    assert r.status_code == 200 or r.headers.get("location") not in ("/conditions", "/bienvenue")
    assert not profil.conditions_a_accepter() and not profil.en_accueil()
    assert profil.charger()["recherche"]["postes"] == [{"intitule": "Designer", "variantes": []}]


def test_conditions_avant_toute_page_meme_quand_la_vm_mene_a_demarrage(reg, monkeypatch, tmp_path):
    """Premier lancement : la personne lit les conditions quand le démarrage de la VM mène la fenêtre à /demarrage
    (superviseur, première étape). Elle ne doit ni sauter les conditions, ni les retrouver à la fin de l'accueil."""
    from jobsearch import config, premiere, profil
    monkeypatch.setattr(config, "CONFIG", config.RACINE / "config")                   # installation neuve
    monkeypatch.setattr("jobsearch.travailleur.client.distant", lambda: False)
    monkeypatch.setenv("JOBSEARCH_PROFIL", str(tmp_path / "neuf" / "profil.yaml"))
    profil.oublier()
    from jobsearch.web import app as appmod
    vraie = lambda p=None: ((p or profil.charger()).get(profil.CONDITIONS) or {}).get("version") != profil.VERSION_CONDITIONS
    monkeypatch.setattr(profil, "conditions_a_accepter", vraie)
    monkeypatch.setattr(appmod, "_reg", lambda: type(reg)(reg.chemin))
    monkeypatch.setattr(premiere, "lancer", lambda *a, **k: True)
    monkeypatch.setattr(premiere, "etat", lambda: {"etat": "finie", "sources": ["Job-Room"], "trouvees": 1, "gardees": 1,
                                                  "ecartees": 0, "motifs": [], "apercu": []})
    web = TestClient(appmod.app)
    assert web.get("/?ouverture=1", follow_redirects=False).headers["location"] == "/conditions"
    for page in ("/demarrage", "/bienvenue", "/bienvenue/recherche", "/bienvenue/offres", "/trier", "/profil", "/reglages"):
        r = web.get(page, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/conditions", page
    for libre in ("/conditions", "/conditions?langue=de", "/confidentialite", "/api/etat", "/api/demarrage"):
        assert web.get(libre, follow_redirects=False).status_code == 200, libre
    assert "Origine refusée" not in web.post("/conditions/accepter").text
    assert not profil.conditions_a_accepter()
    r = web.get("/demarrage")                                     # la VM démarre : l'écran d'accueil, cette fois
    assert "Bienvenue dans Piston" in r.text and 'action="/conditions/accepter"' not in r.text
    web.post("/bienvenue/recherche", data={"objectif": "partiel", "poste": "Designer", "cantons": ["GE"], "rythme": "non"})
    web.post("/bienvenue/sources", data={"sources": ["job-room"]})
    assert "Voir mes offres" in web.get("/bienvenue/offres").text
    r = web.post("/bienvenue/terminer", data={"suite": "/"})
    assert "/conditions" not in str(r.url)                        # Aujourd'hui, sans les conditions une seconde fois
    assert 'action="/conditions/accepter"' not in r.text and 'class="menu-lateral"' in r.text
