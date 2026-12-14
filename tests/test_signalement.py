"""Signalements : accord demandé une fois, anonymisation de tout ce qui part, aperçu, puis envoi au relais du
projet, qui publie l'issue sur GitHub ; jamais ailleurs, jamais sans accord. Le relais lui-même :
test_relais_signalements.py."""
import base64
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from conftest import annonce
from jobsearch import profil, signalement

IDENTITE = {"prenom": "Camille", "nom": "Exemple", "adresse": "Rue d'Exemple 1", "npa": "1000", "ville": "Lausanne",
            "telephone": "+41 79 000 00 00", "email": "camille@example.ch"}


@pytest.fixture
def web(reg, monkeypatch):
    from jobsearch.web import app as appmod
    monkeypatch.setattr(appmod, "_reg", lambda: type(reg)(reg.chemin))
    signalement.oublier_erreurs()
    return TestClient(appmod.app)


def _anonymiseur(reg):
    annonce(reg, entreprise="Fabrique Horlogère Delta", titre="Responsable logistique régional", lieu="Yverdon-les-Bains")
    return signalement.Anonymiseur(IDENTITE, registre=reg, postes=["Cheffe de projet digital"])


def test_anonymiseur_retire_ce_qui_designe_la_personne_et_sa_recherche(reg):
    a = _anonymiseur(reg)
    t = a("Camille Exemple (camille@example.ch, +41 79 000 00 00, autre@ailleurs.ch, 079 123 45 67) habite "
          "Rue d'Exemple 1, 1000 Lausanne (près de Lausanne) ; AVS 756.1234.5678.97 ; IBAN CH93 0076 2011 6238 5295 7. "
          "Postulé chez Fabrique Horlogère Delta pour Responsable logistique régional à Yverdon-les-Bains, "
          "cherche Cheffe de projet digital. Voir https://jobs.exemple.ch/offre/123?ref=camille et "
          "/Users/camille/Library/x.db, C:\\Users\\camille\\AppData, jeton abcdefABCDEF0123456789abcdefABCDEF0123.")
    for fuite in ("Camille", "Exemple", "camille@", "autre@ailleurs.ch", "079 123 45 67", "000 00 00", "Lausanne", "1000",
                  "756.1234", "CH93", "Fabrique Horlogère", "Responsable logistique", "Yverdon", "Cheffe de projet",
                  "/offre/123", "ref=", "/Users/camille", "\\camille", "abcdefABCDEF0123456789"):
        assert fuite not in t, fuite
    for balise in ("{EMAIL", "{TELEPHONE", "{VILLE}", "{IBAN}", "{EMPLOYEUR}", "{INTITULE}", "{LIEU}", "{POSTE}", "{JETON}"):
        assert balise in t, balise
    assert "https://jobs.exemple.ch/…" in t and "~/Library/x.db" in t and "%USERPROFILE%" in t


def test_anonymiseur_laisse_le_texte_de_l_application(reg):
    a = _anonymiseur(reg)
    assert a("Le bouton « Relire avant d'envoyer » ne répond pas.") == "Le bouton « Relire avant d'envoyer » ne répond pas."
    assert a("") == "" and a(None) == ""
    assert a("http://127.0.0.1:8775/annonce/abc") == "(l'application)"


def _preparer(reg, donnees, **kw):
    contexte = {"version": "9.9.9", "systeme": "macos (arm64)", "ia": "Claude",
                "passage": [{"etape": "sourcing", "statut": "echec", "erreur": "Erreur chez Fabrique Horlogère Delta"}]}
    kw.setdefault("erreurs", [])
    return signalement.preparer(donnees, kw.pop("route", "/annonce/{emp}"), lambda c: "/route" if c else "?",
                                _anonymiseur(reg), contexte, **kw)


def test_preparer_rend_une_issue_anonymisee(reg):
    r = _preparer(reg, {
        "genre": "amelioration", "titre": "Le tri de Camille", "description": "Écrire à camille@example.ch",
        "parametres": ["onglet", "x=1<script>"],
        "element": {"selecteur": "main > div.carte > button.go", "balise": "button", "role": "bouton",
                    "texte": "Trancher maintenant", "libelle": ""},
        "erreurs_page": ["Profil incomplet (Lausanne)"],
        "erreurs_navigateur": [{"message": "TypeError: x is undefined", "source": "/static/champs.js:12", "page": "/offres"},
                               {"message": "boum", "source": "https://ailleurs.ch/x.js", "page": "/"}],
        "requetes_echouees": [{"methode": "POST", "chemin": "/dossier/abc/commentaire", "statut": 500},
                              {"methode": "post; rm", "chemin": "/x", "statut": 1}],
        "fenetre": {"largeur": 1280, "hauteur": 800, "theme": "sombre"}},
        erreurs=[{"le": "2026-12-10T10:00:00", "requete": "GET /reglages", "type": "KeyError",
                  "message": "camille@example.ch", "lignes": ["web/app.py:12 page"]}])
    assert r["titre"] == "Amélioration : Le tri de {PRENOM}" and r["etiquette"] == "enhancement"
    corps = r["corps"]
    assert "Camille" not in corps and "camille@example.ch" not in corps and "Lausanne" not in corps
    assert "Fabrique Horlogère" not in corps and "{EMPLOYEUR}" in corps
    assert "`/annonce/{emp}`" in corps and "`onglet`" in corps and "<script>" not in corps
    assert "`main > div.carte > button.go` (button bouton) — « Trancher maintenant »" in corps
    assert "/static/champs.js:12" in corps and "(externe, /route)" in corps
    assert "`POST /route` → 500" in corps and "post; rm" not in corps
    assert "9.9.9 · macos (arm64) · IA : Claude" in corps and "1280×800, mode sombre" in corps
    assert "`GET /reglages`" in corps and "web/app.py:12 page" in corps and "`sourcing` (echec)" in corps
    assert "sans compte" in corps and "### Capture" not in corps


def test_preparer_cas_limites(reg, monkeypatch):
    with pytest.raises(signalement.SignalementRefuse):
        _preparer(reg, {"titre": "  ", "description": ""})
    with pytest.raises(signalement.SignalementRefuse):
        _preparer(reg, ["pas", "un", "objet"])
    r = _preparer(reg, {"genre": "inconnu", "titre": "a`b", "element": "pas un objet", "erreurs_page": "pas une liste",
                        "fenetre": {"largeur": "abc", "theme": "rose"}})
    assert r["titre"] == "Erreur : a`b" and r["etiquette"] == "bug" and "0×0, mode ?" in r["corps"]
    r = _preparer(reg, {"titre": "", "description": "Première ligne\nseconde"})
    assert r["titre"] == "Erreur : Première ligne"
    # Le plus long possible tient dans une issue GitHub.
    r = _preparer(reg, {"titre": "Long", "description": "é" * 9000,
                        "erreurs_page": ["message %d %s" % (i, "x" * 900) for i in range(30)]})
    assert len(r["corps"]) <= signalement.MAX_CORPS and r["corps"].count("- message") == signalement.MAX_LISTE


def test_noter_erreur_garde_les_lignes_du_code_seulement():
    signalement.oublier_erreurs()
    try:
        profil.lire({"a": 1}, None)
    except Exception as e:
        signalement.noter_erreur("GET", "/x", e)
    e = signalement.erreurs_serveur()[-1]
    assert e["requete"] == "GET /x" and e["type"] == "AttributeError"
    assert any(l.startswith("profil.py:") for l in e["lignes"]) and not any("/" == l[0] for l in e["lignes"])
    for i in range(30):
        signalement.noter_erreur("GET", "/y", ValueError(i))
    assert len(signalement.erreurs_serveur()) == 20


def test_accord_une_fois_puis_signalement(web, reg):
    page = web.get("/reglages").text
    assert 'id="signalement"' in page and 'data-accord="0"' in page and "data-ouvrir-signalement" in page
    assert "Tu vas nous transmettre des informations, anonymisées." in page
    assert '/static/signalement.js' in page
    donnees = {"genre": "erreur", "titre": "Ça plante", "description": "Camille ne peut pas trier",
               "chemin": "/annonce/abc123def", "parametres": ["onglet"]}
    r = web.post("/signalement/preparer", json=donnees)
    assert r.status_code == 403 and "Accepte" in r.json()["erreur"]
    assert web.post("/signalement/accord").json() == {"accord": True}
    assert signalement.accord()["version"] == signalement.VERSION_ACCORD
    assert 'data-accord="1"' in web.get("/reglages").text
    r = web.post("/signalement/preparer", json=donnees)
    assert r.status_code == 200
    d = r.json()
    assert set(d) == {"titre", "corps", "etiquette"}
    assert "Camille" not in d["corps"] and "abc123def" not in d["corps"] and "`/annonce/{emp}`" in d["corps"]
    # Retirer l'accord (page Confidentialité) : redemandé au prochain signalement.
    assert "Retirer mon accord" in web.get("/confidentialite").text
    r = web.post("/signalement/accord/retirer", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/confidentialite?")
    assert signalement.accord() is None
    assert web.post("/signalement/preparer", json=donnees).status_code == 403


def test_signalement_requetes_refusees(web):
    web.post("/signalement/accord")
    assert web.post("/signalement/preparer", content=b"{pas du json", headers={"content-type": "application/json"}).status_code == 400
    assert web.post("/signalement/preparer", json=[1, 2]).status_code == 400
    assert web.post("/signalement/preparer", json={"titre": "", "description": ""}).status_code == 400
    assert web.post("/signalement/preparer", content=b"x" * (65 * 1024)).status_code == 413
    # Origine étrangère : refusée comme tout POST du tableau de bord.
    r = web.post("/signalement/accord", headers={"origin": "https://ailleurs.example"})
    assert r.status_code == 403


def test_sans_relais_pas_de_volet(web, monkeypatch):
    monkeypatch.setattr(signalement, "relais", lambda: None)
    page = web.get("/reglages").text
    assert 'id="signalement"' not in page and "data-ouvrir-signalement" not in page
    assert web.post("/signalement/accord").status_code == 404
    assert web.post("/signalement/preparer", json={"titre": "x"}).status_code == 404
    assert web.post("/signalement/envoyer", json={"titre": "x"}).status_code == 404
    with pytest.raises(signalement.RelaisIndisponible):
        signalement.envoyer({"titre": "x", "corps": "y"})


def test_relais_lu_dans_la_configuration(monkeypatch):
    from types import SimpleNamespace
    assert signalement.relais() == "https://relais.exemple.invalid/signalements/"    # tests/fixtures/config
    assert signalement.hote_relais() == "relais.exemple.invalid"
    for valeur, attendu in (("http://exemple.ch/x", None), ("", None), ("javascript:alert(1)", None), (None, None),
                            ("https://exemple.ch/a b", None), ("https://exemple.ch", "https://exemple.ch")):
        monkeypatch.setattr(signalement, "config", SimpleNamespace(reglages=lambda v=valeur: {"signalements": {"relais": v}}))
        assert signalement.relais() == attendu


def test_erreur_du_serveur_gardee_pour_le_signalement(web, monkeypatch):
    from jobsearch.web import app as appmod

    def casse(*a, **k):
        raise RuntimeError("panne chez camille@example.ch")
    page = appmod.page
    monkeypatch.setattr(appmod, "page", casse)
    client = TestClient(appmod.app, raise_server_exceptions=False)
    assert client.get("/reglages").status_code == 500
    e = signalement.erreurs_serveur()[-1]
    assert e["requete"] == "GET /reglages" and e["type"] == "RuntimeError"
    assert any(l.startswith("web/app.py:") for l in e["lignes"])
    monkeypatch.setattr(appmod, "page", page)
    web.post("/signalement/accord")
    corps = web.post("/signalement/preparer", json={"titre": "x"}).json()["corps"]
    assert "Erreurs récentes du serveur" in corps and "RuntimeError" in corps and "camille@example.ch" not in corps


def test_route_de():
    from jobsearch.web.app import route_de
    assert route_de("/annonce/abc?onglet=dossier#x") == "/annonce/{emp}"
    assert route_de("/") == "/" and route_de("/nulle-part/la") == "(adresse inconnue)"
    assert route_de("https://ailleurs.ch/") == "?" and route_de(None) == "?"


def test_boutons_dans_les_ecrans_sans_menu(web):
    """Mode concentré et accueil : le bouton rond dans la bande du haut, le volet dans la page."""
    from jobsearch.web.app import tpl
    html = tpl.env.get_template("_macros.html").module.bouton_signaler({"relais": "https://a.ch/", "accord": False})
    assert 'data-ouvrir-signalement' in str(html) and 'aria-label="Signaler une erreur ou une idée"' in str(html)
    assert str(tpl.env.get_template("_macros.html").module.bouton_signaler(None)).strip() == ""


def test_conditions_decrivent_les_signalements(web):
    fr = web.get("/conditions").text
    assert "7. Signalements" in fr and "suivi public du projet" in fr and "11. Droit applicable" in fr
    assert "(relais.exemple.invalid)" in fr and "Voir ce qui part" in fr and "compte GitHub" not in fr
    assert "7. Reports" in web.get("/conditions?langue=en").text
    assert "7. Meldungen" in web.get("/conditions?langue=de").text
    assert json.dumps(profil.VERSION_CONDITIONS) > json.dumps("2026-11-26")


PNG_MINI = signalement.PNG + b"\x00\x00\x00\rIHDR" + b"\x00" * 40


def test_capture_libelles_anonymises_puis_telechargee(web, reg):
    """La capture : le navigateur ne dessine que les libellés rendus anonymisés ; l'image est gardée en mémoire
    jusqu'à l'envoi ; la suivante la remplace."""
    annonce(reg, entreprise="Fabrique Horlogère Delta", titre="Responsable logistique régional")
    assert web.post("/signalement/anonymiser", json={"textes": ["x"]}).status_code == 403
    assert web.post("/signalement/capture", content=PNG_MINI).status_code == 403
    web.post("/signalement/accord")
    r = web.post("/signalement/anonymiser", json={"textes": ["Fabrique Horlogère Delta", "Trier", 42, "écrire à a@b.ch"]})
    assert r.status_code == 200
    textes = r.json()["textes"]
    assert len(textes) == 4 and textes[1] == "Trier" and textes[2] == ""
    assert "Fabrique" not in textes[0] and "a@b.ch" not in textes[3]
    assert web.post("/signalement/anonymiser", json={"textes": "Trier"}).status_code == 400
    assert web.post("/signalement/anonymiser", json=["Trier"]).status_code == 400
    assert web.post("/signalement/anonymiser", content=b"x" * (257 * 1024)).status_code == 413
    assert len(web.post("/signalement/anonymiser", json={"textes": ["a"] * 1000}).json()["textes"]) == signalement.MAX_LIBELLES

    # Que du PNG, et pas trop lourd.
    assert web.post("/signalement/capture", content=b"<svg onload=alert(1)>").status_code == 400
    assert web.post("/signalement/capture", content=b"").status_code == 400
    lourd = signalement.PNG + b"\x00" * signalement.MAX_CAPTURE
    assert web.post("/signalement/capture", content=lourd).status_code == 413
    ident = web.post("/signalement/capture", content=PNG_MINI).json()["capture"]
    assert signalement.capture(ident) == PNG_MINI
    nouvelle = web.post("/signalement/capture", content=PNG_MINI + b"2").json()["capture"]
    assert nouvelle != ident and signalement.capture(ident) is None and signalement.capture(nouvelle) == PNG_MINI + b"2"
    assert signalement.capture(None) is None and signalement.capture(["x"]) is None
    signalement.oublier_capture()


def test_issue_porte_la_section_capture_et_la_portee(web):
    web.post("/signalement/accord")
    base = {"titre": "Bouton cassé", "chemin": "/reglages"}
    avec = web.post("/signalement/preparer", json=dict(base, capture=True)).json()["corps"]
    assert "### Capture" in avec and signalement.LIGNE_CAPTURE in avec and "- Portée : toute la page" in avec
    assert avec.index("### Capture") < avec.index("### Contexte")
    for valeur in (False, "oui", 1, None):
        assert "### Capture" not in web.post("/signalement/preparer", json=dict(base, capture=valeur)).json()["corps"]
    element = {"selecteur": "main > h1", "balise": "h1", "role": "titre", "texte": "Réglages"}
    corps = web.post("/signalement/preparer", json=dict(base, element=element)).json()["corps"]
    assert "Portée" not in corps and "Élément montré" in corps


class Relais:
    """Un faux relais : garde ce qu'il reçoit, répond comme on le lui dit."""

    def __init__(self, statut=201, reponse=None):
        self.recues, self.statut = [], statut
        self.reponse = {"numero": 7, "url": "https://github.com/exemple/projet/issues/7"} if reponse is None else reponse

    def __call__(self, requete):
        self.recues.append({"url": str(requete.url), "entetes": dict(requete.headers), "corps": json.loads(requete.content)})
        return httpx.Response(self.statut, json=self.reponse)

    def client(self):
        return httpx.Client(transport=httpx.MockTransport(self))


def test_envoyer_au_relais_avec_la_capture(web, monkeypatch, reg):
    """« Envoyer » : le serveur anonymise de nouveau, joint la capture gardée et remet le tout au relais, qui rend
    l'issue publiée ; la capture est ensuite oubliée."""
    profil.ecrire(dict(profil.charger(), identite=IDENTITE))
    relais = Relais()
    monkeypatch.setattr(signalement, "_client", relais.client)
    donnees = {"genre": "question", "titre": "Pour Camille", "description": "Écrire à camille@example.ch",
               "chemin": "/offres", "capture": "inconnue"}
    assert web.post("/signalement/envoyer", json=donnees).status_code == 403
    web.post("/signalement/accord")
    r = web.post("/signalement/envoyer", json=donnees)
    assert r.status_code == 400 and "Capture introuvable" in r.json()["erreur"] and not relais.recues
    donnees["capture"] = web.post("/signalement/capture", content=PNG_MINI).json()["capture"]
    r = web.post("/signalement/envoyer", json=donnees)
    assert r.status_code == 200 and r.json() == {"numero": 7, "url": "https://github.com/exemple/projet/issues/7"}
    envoi = relais.recues[-1]
    assert envoi["url"] == "https://relais.exemple.invalid/signalements/"
    assert envoi["entetes"]["x-piston"] == "signalement" and envoi["entetes"]["user-agent"].startswith("Piston/")
    charge = envoi["corps"]
    assert set(charge) == {"titre", "corps", "etiquette", "version", "capture"}
    assert charge["etiquette"] == "question" and charge["titre"] == "Question : Pour {PRENOM}"
    assert base64.b64decode(charge["capture"]) == PNG_MINI and signalement.LIGNE_CAPTURE in charge["corps"]
    assert "Camille" not in json.dumps(charge) and "camille@example.ch" not in json.dumps(charge)
    assert signalement.capture(donnees["capture"]) is None                    # oubliée une fois partie
    # Sans capture : ni image ni section.
    r = web.post("/signalement/envoyer", json=dict(donnees, capture=None))
    assert r.status_code == 200 and relais.recues[-1]["corps"]["capture"] is None
    assert "### Capture" not in relais.recues[-1]["corps"]["corps"]


@pytest.mark.parametrize("statut,reponse,message", [
    (429, {"erreur": "trop"}, "trop de signalements"),
    (502, {"erreur": "GitHub a refusé"}, "refusé (502)"),
    (201, {"numero": 1, "url": "https://ailleurs.example/issues/1"}, "refusé (201)"),
    (201, "pas du json", "refusé (201)"),
    (503, {}, "refusé (503)"),
])
def test_envoyer_quand_le_relais_refuse(web, monkeypatch, statut, reponse, message):
    relais = Relais(statut, reponse)
    monkeypatch.setattr(signalement, "_client", relais.client)
    web.post("/signalement/accord")
    r = web.post("/signalement/envoyer", json={"titre": "x"})
    assert r.status_code == 502 and message in r.json()["erreur"] and r.json()["erreur"].startswith("Pas envoyé")


def test_envoyer_relais_injoignable(web):
    """Le relais par défaut des tests (conftest) ne répond pas : l'application le dit, rien n'est perdu."""
    web.post("/signalement/accord")
    r = web.post("/signalement/envoyer", json={"titre": "x"})
    assert r.status_code == 502 and "refusé (503)" in r.json()["erreur"]
    assert web.post("/signalement/envoyer", json={"titre": "", "description": ""}).status_code == 400

    def panne(requete):
        raise httpx.ConnectError("injoignable")
    with pytest.raises(signalement.RelaisIndisponible, match="ne répond pas"):
        signalement.envoyer({"titre": "x", "corps": "y"}, client=httpx.Client(transport=httpx.MockTransport(panne)))


def test_action_github_etiquette_selon_le_genre():
    """L'action .github/workflows/signalements.yml reconnaît les signalements à la mention du pied de page et pose
    l'étiquette selon le libellé en tête du titre : les deux doivent suivre preparer() et GENRES."""
    from pathlib import Path
    action = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "signalements.yml").read_text()
    corps = signalement.preparer({"titre": "x"}, "/", str, str, {})["corps"]
    assert "Envoyé depuis l''application" in action and "Envoyé depuis l'application" in corps
    for libelle, etiquette in signalement.GENRES.values():
        assert '"%s :"*) etiquette=%s ;;' % (libelle, etiquette) in action


def test_diagnostic_du_demarrage_de_la_vm_anonymise(reg):
    """PIS-04 : un échec du démarrage part avec l'hyperviseur, l'étape, les durées et l'erreur, anonymisée."""
    contexte = {"version": "9.9.9", "systeme": "windows 10.0.26100 (AMD64)", "ia": "", "passage": [],
                "vm": {"hyperviseur": "wsl", "premiere": True, "etat": "échec", "etape": "installation",
                       "etape_s": 1500, "duree_s": 2700, "durees": {"creation": 240, "systeme": 960},
                       "erreur": "commande en échec dans la VM : /Users/camille/x camille@example.ch"}}
    r = signalement.preparer({"titre": "La VM ne démarre pas"}, "/demarrage", lambda c: c, _anonymiseur(reg), contexte)
    corps = r["corps"]
    assert "### Démarrage de la machine virtuelle" in corps
    assert "`wsl` · premier démarrage · échec à l'étape `installation` (depuis 25 min), en tout 45 min" in corps
    assert "`creation` 4 min, `systeme` 16 min" in corps
    assert "camille" not in corps.lower() and "windows 10.0.26100 (AMD64)" in corps
    sans = signalement.preparer({"titre": "x"}, "/", lambda c: c, _anonymiseur(reg), dict(contexte, vm=None))
    assert "machine virtuelle" not in sans["corps"]


def test_diagnostic_vm_lu_du_dernier_demarrage(tmp_path, monkeypatch):
    from jobsearch import vm
    from jobsearch.travailleur import client
    monkeypatch.setattr(vm, "DATA", tmp_path)
    monkeypatch.setattr(vm, "HYPERVISEUR", "wsl")
    monkeypatch.setattr(vm, "en_demarrage", lambda: False)
    monkeypatch.setattr(client, "distant", lambda: True)
    assert signalement.contexte_vm() is None                                 # aucun démarrage suivi
    a = vm.Avancement(["creation", "systeme"], True, lambda t: None)
    a.etape("creation")
    a.etape("systeme")
    a.finir(erreur="apt en échec")
    d = signalement.contexte_vm()
    assert d["hyperviseur"] == "wsl" and d["etat"] == "échec" and d["etape"] == "systeme" and d["premiere"]
    assert set(d["durees"]) == {"creation"} and d["erreur"] == "apt en échec"
    monkeypatch.setattr(client, "distant", lambda: False)                    # sans VM : rien
    assert signalement.contexte_vm() is None
