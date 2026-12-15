import re
import subprocess

import httpx
import pytest

from jobsearch import cles
from jobsearch.hote import macos

CLE = "apify_api_" + "x" * 40 + "abcd"


class FauxSecurity:
    """Le trousseau en mémoire, par la même ligne de commande que `security` (macOS)."""

    def __init__(self, **entrees):
        self.entrees = [(s, v) for s, v in entrees.items()]
        self.commandes = []

    def __call__(self, cmd, input=None, **kw):
        self.commandes.append((cmd, input))
        ok = lambda out="": subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")
        non = subprocess.CompletedProcess(cmd, 44, stdout="", stderr="introuvable")
        if cmd[1] == "find-generic-password":
            v = next((v for s, v in self.entrees if s == cmd[3]), None)
            return ok(v + "\n") if v else non
        if cmd[1] == "delete-generic-password":
            i = next((i for i, (s, _) in enumerate(self.entrees) if s == cmd[3]), None)
            if i is None:
                return non
            del self.entrees[i]
            return ok()
        if cmd[1] == "-i":
            m = re.fullmatch(r'add-generic-password -U -a (\S+) -s (\S+) -w "([^"]+)"\n', input)
            self.entrees.append((m.group(2), m.group(3)))
            return ok()
        return non


def service(code):
    return httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(code, json={})))


def test_enregistrer_remplace_les_anciennes_entrees():
    t = FauxSecurity(**{"jobsearch-apify": "apify_api_ancienne-cle-creee-a-la-main"})
    msg = cles.enregistrer("apify", "  %s  " % CLE, coffre=macos.Coffre(t), client=service(200))
    assert "…abcd" in msg and "acceptée" in msg
    assert t.entrees == [("jobsearch-apify", CLE)]
    # La clé passe par l'entrée standard, jamais par les arguments de la commande.
    assert all(CLE not in " ".join(cmd) for cmd, _ in t.commandes)
    assert cles.etat("apify", macos.Coffre(t)) == dict(cles.SERVICES["apify"], id="apify", presente=True, fin="abcd")


@pytest.mark.parametrize("valeur, motif", [
    ("sk-ant-api03-" + "x" * 30, "commence par"),
    ("apify_api_" + "x" * 30 + '" ; rm -rf ~', "caractères"),
    ("apify_api_court", "caractères"),
])
def test_forme_refusee(valeur, motif):
    t = FauxSecurity()
    with pytest.raises(cles.CleRefusee, match=motif):
        cles.enregistrer("apify", valeur, coffre=macos.Coffre(t), client=service(200))
    assert t.entrees == []


def test_cle_refusee_par_le_service_pas_rangee():
    t = FauxSecurity(**{"jobsearch-apify": "apify_api_" + "a" * 30})
    with pytest.raises(cles.CleRefusee, match="refusée"):
        cles.enregistrer("apify", "apify_api_" + "b" * 30, coffre=macos.Coffre(t), client=service(401))
    assert t.entrees == [("jobsearch-apify", "apify_api_" + "a" * 30)]      # l'ancienne reste


def test_service_injoignable_cle_rangee_quand_meme():
    def panne(req):
        raise httpx.ConnectError("hors ligne")
    t = FauxSecurity()
    msg = cles.enregistrer("apify", "apify_api_" + "b" * 30, coffre=macos.Coffre(t),
                           client=httpx.Client(transport=httpx.MockTransport(panne)))
    assert "injoignable" in msg and t.entrees


def test_retirer():
    t = FauxSecurity(**{"jobsearch-apify": "apify_api_" + "a" * 30})
    cles.retirer("apify", macos.Coffre(t))
    assert t.entrees == [] and cles.lire("apify", macos.Coffre(t)) is None


def test_page_sante_et_saisie_sur_le_mac(monkeypatch, reg):
    from fastapi.testclient import TestClient
    from jobsearch.web import app as appmod
    monkeypatch.setattr(appmod, "_reg", lambda: type(reg)(reg.chemin))
    vues = []
    monkeypatch.setattr(cles, "enregistrer", lambda nom, cle: vues.append((nom, cle)) or "Clé enregistrée.")
    web = TestClient(appmod.app)
    assert "Clés d'accès" not in web.get("/sante").text and 'type="password"' not in web.get("/sante").text
    page = web.get("/sources/linkedin").text                   # le jeton Apify sert à LinkedIn : sur sa page
    assert 'type="password"' in page and "à ajouter" in page and "Settings › API &amp; Integrations" in page
    assert "API Claude" not in page and "sk-ant-" not in page
    ia = web.get("/ia").text
    assert "Fournisseur d'IA" in ia and "Connecté au compte Claude" in ia and "Clés d'accès" not in ia
    r = web.post("/cles/apify/enregistrer", data={"cle": CLE}, follow_redirects=False)
    assert r.status_code == 303 and "ok=1" in r.headers["location"] and vues == [("apify", CLE)]
    assert r.headers["location"].startswith("/sources/linkedin?")
    assert CLE not in r.headers["location"]


def test_saisie_refusee_depuis_le_telephone(monkeypatch, reg):
    from fastapi.testclient import TestClient
    from jobsearch.web import app as appmod
    monkeypatch.setattr(appmod, "_reg", lambda: type(reg)(reg.chemin))
    monkeypatch.setattr(appmod, "depuis_le_mac", lambda req: False)
    monkeypatch.setattr(appmod, "autorise", lambda req: True)
    vues = []
    monkeypatch.setattr(cles, "enregistrer", lambda nom, cle: vues.append(cle))
    web = TestClient(appmod.app)
    assert 'type="password"' not in web.get("/sources/linkedin").text
    r = web.post("/cles/apify/enregistrer", data={"cle": CLE}, follow_redirects=False)
    assert "ok=0" in r.headers["location"] and vues == []


def test_plus_de_cle_api_claude():
    assert "anthropic" not in cles.SERVICES
    with pytest.raises(cles.CleRefusee, match="service inconnu"):
        cles.enregistrer("anthropic", "sk-ant-api03-" + "x" * 40)


def test_ia_deconnexion_et_un_seul_fournisseur(monkeypatch, reg):
    from fastapi.testclient import TestClient
    from jobsearch import moteur, vm
    from jobsearch.travailleur import client as travailleur
    from jobsearch.web import app as appmod
    monkeypatch.setattr(appmod, "_reg", lambda: type(reg)(reg.chemin))
    web = TestClient(appmod.app)
    ia = web.get("/ia").text
    assert "Se déconnecter" in ia and 'action="/ia/claude/deconnecter"' in ia and 'data-connexion-ia="claude"' not in ia

    vues = []
    monkeypatch.setattr(travailleur, "distant", lambda: True)
    # La VM tourne : sans cela, l'état de la VM (hyperviseur, démarrage laissé « en échec » par un test précédent)
    # fait passer le contrôle « la machine virtuelle ne tourne pas » avant celui que ce test vise.
    monkeypatch.setattr(appmod, "_etat_vm", lambda frais=False: None)
    monkeypatch.setattr(vm, "deconnexion", lambda f="claude": vues.append("logout " + f) or "ok")
    r = web.post("/ia/claude/deconnecter", follow_redirects=False)
    assert r.status_code == 303 and "ok=1" in r.headers["location"] and vues == ["logout claude"]
    assert web.post("/ia/autre/deconnecter", follow_redirects=False).headers["location"].endswith("ok=0")

    # Un seul fournisseur à la fois : un second ne se connecte pas tant que Claude l'est.
    monkeypatch.setattr(moteur, "FOURNISSEURS", moteur.FOURNISSEURS + [{"id": "autre", "nom": "Autre", "detail": "Test"}])
    monkeypatch.setattr(appmod, "etat_ia", lambda fid=None, etats_vm=None: {"connecte": True, "message": "Connecté"})
    page = web.get("/ia").text
    assert "déconnecte d'abord Claude" in page and 'data-connexion-ia="autre"' not in page
    r = web.post("/ia/connexion/autre/demarrer")
    assert r.status_code == 409 and "un seul fournisseur" in r.json()["message"]
