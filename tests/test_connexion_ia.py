"""Connexion à l'IA depuis la page (connexion_ia) : une tentative par lancement, qu'un ancien processus
ne peut plus déranger ; adresse lue entière ; un code refusé distingué d'un arrêt ou d'un code non
transmis ; un journal qui aide sans rien garder de secret.

Le moteur est simulé : un petit Python qui se comporte comme `claude auth login` (affiche sa version,
une adresse propre à la tentative, lit le code, l'accepte s'il porte l'état de cette adresse), ou de
faux processus dont on règle le rythme. Aucun vrai moteur n'est lancé (conftest)."""

import io
import subprocess
import sys
import threading
import time

import pytest

from jobsearch import config, connexion_ia

# `claude auth login` simulé : argv = état de la tentative, fichier où noter chaque code reçu.
CLI_SIMULEE = r"""
import sys
etat, recus = sys.argv[1], sys.argv[2]
print("version-cli: 9.9.9 (Claude Code simulé)", flush=True)
print("Browser didn't open? Use the url below to sign in:", flush=True)
print("https://claude.ai/oauth/authorize?code=true&client_id=x&state=%s" % etat, flush=True)
sys.stdout.write("Paste code here if prompted > "); sys.stdout.flush()
code = sys.stdin.readline().strip()
open(recus, "a").write(code + "\n")
if code.endswith("#" + etat):
    print("Login successful.", flush=True)
    sys.exit(0)
print("OAuth error: Invalid code", flush=True)
sys.exit(1)
"""


def attendre(condition, delai=10.0):
    fin = time.time() + delai
    while time.time() < fin:
        if condition():
            return True
        time.sleep(0.01)
    return False


def journal():
    p = config.DATA / "logs" / "connexion.log"
    return p.read_text(encoding="utf-8") if p.exists() else ""


@pytest.fixture
def choisis(monkeypatch):
    vus = []
    monkeypatch.setattr("jobsearch.profil.poser_fournisseur", vus.append)
    connexion_ia.annuler()
    yield vus
    connexion_ia.annuler()


def test_code_refuse_puis_nouvel_essai_puis_succes(choisis, tmp_path):
    recus = tmp_path / "recus.txt"
    etats = iter(["etat1", "etat2"])

    def lancer(cmd, **kw):
        return subprocess.Popen([sys.executable, "-c", CLI_SIMULEE, next(etats), str(recus)], **kw)

    e = connexion_ia.demarrer("claude", popen=lancer)
    t1 = e["tentative"]
    assert t1 and e["etat"] == "preparation"
    assert attendre(lambda: connexion_ia.etat()["etat"] == "attente_code")
    assert connexion_ia.etat()["url"].endswith("state=etat1")

    # Un code d'un autre onglet (autre état) : le moteur le refuse et s'arrête.
    assert connexion_ia.envoyer_code("abc#ancien", t1)
    assert attendre(lambda: connexion_ia.etat()["etat"] == "echec")
    e = connexion_ia.etat()
    assert e["cause"] == "code_refuse" and e["tentative"] == t1 and e.get("url") is None
    assert "Réessayer" in e["message"] and "nouvel onglet" in e["message"]
    assert e["detail"] == "OAuth error: Invalid code"

    # « Réessayer » : une autre tentative, une autre adresse ; rien n'est renvoyé seul.
    e = connexion_ia.demarrer("claude", popen=lancer, nouvelle=True)
    t2 = e["tentative"]
    assert t2 != t1 and e["etat"] == "preparation" and "url" not in e and "cause" not in e
    assert attendre(lambda: connexion_ia.etat()["etat"] == "attente_code")
    assert connexion_ia.etat()["url"].endswith("state=etat2")
    assert connexion_ia.envoyer_code("abc#ancien", t1) is False          # code lié à l'ancienne tentative
    assert connexion_ia.envoyer_code("nouveau#etat2", t2)
    assert attendre(lambda: connexion_ia.etat()["etat"] == "connecte")
    assert attendre(lambda: choisis == ["claude"])         # posé juste après « connecte » et son journal
    assert recus.read_text().splitlines() == ["abc#ancien", "nouveau#etat2"]   # un code par processus

    j = journal()
    assert "tentative %s · claude · début (Piston " % t1 in j and "tentative %s · claude · connecte" % t2 in j
    assert "version du moteur : 9.9.9 (Claude Code simulé)" in j
    assert "paramètres : client_id, code, state" in j
    assert "état différent de celui de l'adresse" in j and "état identique à celui de l'adresse" in j
    assert "échec (code_refuse, statut 1)" in j and "OAuth error: Invalid code" in j
    for secret in ("abc#ancien", "nouveau#etat2", "state=etat1", "state=etat2", "https://"):
        assert secret not in j


class Sortie:
    """La sortie d'un faux processus, morceau par morceau : chaque morceau attend son feu vert."""

    def __init__(self, morceaux):
        self.morceaux = list(morceaux)          # (événement à attendre ou None, octets)
        self.lectures = 0
        self.lecture = threading.Event()

    def read1(self, _n):
        self.lectures += 1
        self.lecture.set()
        if not self.morceaux:
            return b""
        feu, texte = self.morceaux.pop(0)
        if feu is not None:
            feu.wait(10)
        return texte


class Faux:
    """Un processus de connexion simulé : sa sortie, puis son statut une fois `fin` donné."""

    def __init__(self, morceaux, fin=None, statut=0, attendre_code=False):
        self.stdout, self.stdin = Sortie(morceaux), io.BytesIO()
        self.fin, self.statut, self.attendre_code, self.fini, self.pid = fin, statut, attendre_code, None, None
        self.termine = threading.Event()

    def poll(self):
        return self.fini

    def wait(self):
        if self.attendre_code:
            attendre(lambda: self.stdin.getvalue().endswith(b"\n"))
        if self.fin is not None:
            self.fin.wait(10)
        self.fini = self.statut
        self.termine.set()
        return self.statut

    def terminate(self):
        pass                                   # lent à s'arrêter : sa fin arrive après la relance


def test_annulation_puis_relance_immediate_avec_reponse_tardive(choisis):
    libere = threading.Event()
    ancien = Faux([(libere, b"Visit https://claude.ai/oauth/authorize?state=ANCIEN to sign in\n")],
                  fin=libere, statut=1)
    nouveau = Faux([(None, b"Visit https://claude.ai/oauth/authorize?state=NOUVEAU to sign in\n")],
                   attendre_code=True)
    t1 = connexion_ia.demarrer("claude", popen=lambda *a, **k: ancien)["tentative"]
    assert connexion_ia.annuler(t1) and connexion_ia.etat() == {"etat": "annulee", "tentative": t1}
    t2 = connexion_ia.demarrer("claude", popen=lambda *a, **k: nouveau)["tentative"]
    assert t2 != t1
    assert attendre(lambda: connexion_ia.etat()["etat"] == "attente_code")
    assert connexion_ia.annuler(t1) is False                 # l'annulation de l'ancien essai, arrivée tard

    libere.set()                                             # l'ancien processus parle, puis s'arrête en échec
    assert ancien.termine.wait(5)
    time.sleep(0.1)
    e = connexion_ia.etat()
    assert e["tentative"] == t2 and e["etat"] == "attente_code" and e["url"].endswith("state=NOUVEAU")
    assert connexion_ia.envoyer_code("code-de-l-ancien-onglet", t1) is False
    assert nouveau.stdin.getvalue() == b""
    assert connexion_ia.envoyer_code("bon-code", t2)
    assert attendre(lambda: connexion_ia.etat()["etat"] == "connecte")
    assert nouveau.stdin.getvalue() == b"bon-code\n" and attendre(lambda: choisis == ["claude"])
    assert "tentative %s · ? · processus terminé après annulation ou remplacement (statut 1)" % t1 in journal()


def test_reessayer_remplace_une_connexion_encore_en_route(choisis):
    libere = threading.Event()
    premier = Faux([(None, b"https://claude.ai/oauth/authorize?state=UN\n")], fin=libere, statut=1)
    second = Faux([(None, b"https://claude.ai/oauth/authorize?state=DEUX\n")], attendre_code=True)
    t1 = connexion_ia.demarrer("claude", popen=lambda *a, **k: premier)["tentative"]
    assert attendre(lambda: connexion_ia.etat()["etat"] == "attente_code")
    assert connexion_ia.demarrer("claude", popen=lambda *a, **k: second)["tentative"] == t1   # sans « nouvelle » : reprise
    t2 = connexion_ia.demarrer("claude", popen=lambda *a, **k: second, nouvelle=True)["tentative"]
    assert t2 != t1
    assert attendre(lambda: connexion_ia.etat().get("url", "").endswith("state=DEUX"))
    libere.set()
    assert premier.termine.wait(5)
    time.sleep(0.1)
    assert connexion_ia.etat()["etat"] == "attente_code" and connexion_ia.etat()["tentative"] == t2
    assert "tentative %s · claude · remplacée par la tentative %s" % (t1, t2) in journal()


def test_adresse_coupee_entre_deux_lectures(choisis):
    suite = threading.Event()
    p = Faux([(None, b"Visit https://claude.ai/oauth/authorize?code=true&client_id=abc&redi"),
              (suite, b"rect_uri=https%3A%2F%2Fexemple&state=s1 to sign in\n")], attendre_code=True)
    connexion_ia.demarrer("claude", popen=lambda *a, **k: p)
    assert attendre(lambda: p.stdout.lectures >= 2)          # le premier morceau est lu et traité
    assert connexion_ia.etat()["etat"] == "preparation" and "url" not in connexion_ia.etat()
    suite.set()
    assert attendre(lambda: connexion_ia.etat()["etat"] == "attente_code")
    assert connexion_ia.etat()["url"] == ("https://claude.ai/oauth/authorize?code=true&client_id=abc"
                                          "&redirect_uri=https%3A%2F%2Fexemple&state=s1")


def test_adresse_complete_seulement_suivie_d_autre_chose():
    assert connexion_ia.adresse_complete("Visit https://claude.ai/oauth?x=1")[0] is None
    assert connexion_ia.adresse_complete("Visit https://claude.ai/oauth?x=1\n")[0] == "https://claude.ai/oauth?x=1"
    assert connexion_ia.adresse_complete("(https://claude.ai/a). Ensuite")[0] == "https://claude.ai/a"
    assert connexion_ia.adresse_complete("rien")[0] is None


def test_adresse_appareil_coupee_puis_code(choisis):
    """Le flux « appareil » (Codex, Grok) suit la même règle et ne change pas."""
    suite = threading.Event()
    p = Faux([(None, b"Open this link:\n  https://auth.openai.com/codex/dev"),
              (suite, b"ice\nEnter this one-time code:\n  ABCD-12345\n")], fin=suite, statut=0)
    connexion_ia.demarrer("codex", popen=lambda *a, **k: p)
    assert attendre(lambda: p.stdout.lectures >= 2)
    assert connexion_ia.etat()["etat"] == "preparation"
    suite.set()
    assert attendre(lambda: connexion_ia.etat()["etat"] == "connecte")
    assert attendre(lambda: choisis == ["codex"])
    assert "attente_appareil (adresse auth.openai.com, 36 caractères" in journal()


def test_code_non_transmis_distingue_d_un_refus(choisis):
    class TubeCasse:
        def write(self, _):
            raise BrokenPipeError("tube fermé")

        def flush(self):
            pass
    p = Faux([(None, b"https://claude.ai/oauth/authorize?state=x\n")], fin=threading.Event(), statut=1)
    p.stdin = TubeCasse()
    t = connexion_ia.demarrer("claude", popen=lambda *a, **k: p)["tentative"]
    assert attendre(lambda: connexion_ia.etat()["etat"] == "attente_code")
    assert connexion_ia.envoyer_code("un-code#x", t) is False
    e = connexion_ia.etat()
    assert e["etat"] == "echec" and e["cause"] == "transmission" and "n'a pas pu être transmis" in e["message"]
    assert connexion_ia.envoyer_code("un-code#x", t) is False                  # jamais renvoyé
    p.fin.set()
    assert p.termine.wait(5)
    time.sleep(0.1)
    assert connexion_ia.etat()["cause"] == "transmission"                     # la fin du processus ne l'écrase pas
    assert "code non transmis (BrokenPipeError ; 9 caractères, état identique à celui de l'adresse)" in journal()


def test_arret_avant_tout_code_n_est_pas_un_refus(choisis):
    p = Faux([(None, b"version-cli: 9.9.9\nError: network unreachable\n")], statut=1)
    connexion_ia.demarrer("claude", popen=lambda *a, **k: p)
    assert attendre(lambda: connexion_ia.etat()["etat"] == "echec")
    e = connexion_ia.etat()
    assert e["cause"] == "arret" and e["message"] == "Error: network unreachable" and not e["detail"]


def test_journal_masque_ce_qui_ressemble_a_un_code():
    """Un pseudo-terminal (Antigravity) renvoie le code tapé dans la sortie : le journal le masque."""
    code = "4/0AeanS0ZxYwVuTsRqPoNmLkJiHgFeDcBa9876543210"
    connexion_ia._journaliser("abcd1234", "antigravity", 1, "Enter code: %s\nError\n" % code, "code_refuse")
    j = journal()
    assert "0AeanS0ZxYwVuTsRqPoNmLkJiHgFeDcBa9876543210" not in j and "[masqué]" in j
    assert "tentative abcd1234 · antigravity · échec (code_refuse, statut 1)" in j


def test_decrire_code_et_adresse_sans_valeurs():
    url = "https://claude.ai/oauth/authorize?code=true&state=SECRETETAT"
    assert connexion_ia.decrire_adresse(url) == "adresse claude.ai, %d caractères, paramètres : code, state" % len(url)
    assert connexion_ia.decrire_code("xyz#SECRETETAT", url) == "14 caractères, état identique à celui de l'adresse"
    assert "autre tentative" in connexion_ia.decrire_code("xyz#AUTRE", url)
    assert connexion_ia.decrire_code("123456", url) == "6 caractères, sans « # »"
    assert connexion_ia.decrire_code("a#b", None) == "3 caractères, avec « # », état de l'adresse inconnu"


def test_decrire_adresse_ne_nomme_que_les_parametres_connus():
    """Un « nom » de paramètre inconnu peut être un morceau de valeur (un « & » non échappé, une adresse
    recollée de travers) : il est compté, jamais écrit."""
    url = "https://claude.ai/oauth/authorize?client_id=X&state=S&Zq9OPAQUEdeVALEUR42&autre=1&scope=a+b"
    d = connexion_ia.decrire_adresse(url)
    assert d == "adresse claude.ai, %d caractères, paramètres : client_id, scope, state + 2 autres" % len(url)
    assert "Zq9OPAQUE" not in d and "autre" not in d.split(" + ")[0]
    assert connexion_ia.decrire_adresse("https://claude.ai/x?inconnu").endswith("paramètres : aucun + 1 autre")
    assert connexion_ia.decrire_adresse("https://claude.ai/x").endswith("paramètres : aucun")


def test_routes_liees_a_la_tentative(choisis, monkeypatch):
    from fastapi.testclient import TestClient
    from jobsearch.web import app as appmod
    monkeypatch.setattr(appmod, "_demarrage_vm", lambda: None)
    monkeypatch.setattr(appmod, "_vm_eteinte", lambda frais=False: False)
    monkeypatch.setattr(appmod, "etats_fournisseurs", lambda: [])
    lances = []

    def demarrer(fid, nouvelle=False):
        lances.append(nouvelle)
        return vrai(fid, popen=lambda *a, **k: p, nouvelle=nouvelle)
    vrai = connexion_ia.demarrer
    monkeypatch.setattr(connexion_ia, "demarrer", demarrer)
    p = Faux([(None, b"https://claude.ai/oauth/authorize?state=x\n")], attendre_code=True)
    web = TestClient(appmod.app)
    t = web.post("/ia/connexion/claude/demarrer").json()["tentative"]
    assert attendre(lambda: web.get("/ia/connexion/etat").json()["etat"] == "attente_code")
    assert web.post("/ia/connexion/annuler", data={"tentative": "autre"}).json()["tentative"] == "autre"
    r = web.post("/ia/connexion/code", data={"code": "abc", "tentative": "autre"}).json()
    assert r["accepte"] is False and r["etat"] == "attente_code" and r["tentative"] == t
    r = web.post("/ia/connexion/code", data={"code": "abc", "tentative": t}).json()
    assert r["accepte"] is True and r["tentative"] == t
    web.post("/ia/connexion/claude/demarrer?nouvelle=1")
    assert lances == [False, True]
