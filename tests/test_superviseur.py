"""Le superviseur : ce que l'enveloppe native lançait elle-même, testé sans processus ni réseau réels."""

import io
import json
import threading
import time
from pathlib import Path

import httpx
import pytest

from conftest import POSIX
from jobsearch import superviseur as sup


class FauxProcessus:
    def __init__(self, args, sortie="", code=0, vivant=False):
        self.args, self.pid, self.returncode = args, 4000 + len(args), None
        self.stdout = io.StringIO(sortie) if sortie is not None else None
        self._code, self._fini = code, threading.Event()
        self.termine = False
        if not vivant:
            self._finir(code)

    def _finir(self, code):
        self.returncode = code
        self._fini.set()

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        # Comme Popen.wait : sans délai, attendre la fin. Un délai inventé faisait lever TimeoutExpired dans le
        # fil de surveillance d'un test déjà fini, signalé ensuite contre un autre test.
        if not self._fini.wait(timeout):
            import subprocess
            raise subprocess.TimeoutExpired(self.args, timeout)
        return self.returncode

    def terminate(self):
        self.termine = True
        self._finir(-15)

    def kill(self):
        self._finir(-9)


class Banc:
    """Un superviseur avec de faux processus et un faux tableau de bord."""

    def __init__(self, tmp_path, etat=None, sorties=None, vivants=("web",)):
        self.lances, self.evenements = [], []
        self.sur_le_port = None            # ce que /api/etat rend : None (personne), dict, ou un code HTTP
        self.etat = etat or {}
        self.sorties = sorties or {}
        self.vivants = vivants
        (tmp_path / "jeton").write_text("jeton-test", encoding="utf-8")
        self.s = sup.Superviseur(port=8775, donnees=tmp_path, ecrire=self.recevoir, lancer=self.lancer,
                                 http=httpx.Client(transport=httpx.MockTransport(self.repondre)),
                                 dormir=lambda s: None)
        self.donnees = tmp_path

    def recevoir(self, ligne):
        self.evenements.append(json.loads(ligne))

    def types(self):
        return [e["evenement"] for e in self.evenements]

    def lancer(self, args, **kw):
        p = FauxProcessus(args, self.sorties.get(args[0], ""), vivant=args[0] in self.vivants)
        self.lances.append(p)
        if args[0] == "web":                 # le tableau de bord lancé répond aussitôt
            self.sur_le_port = dict(self.etat_de_cette_installation())
        return p

    def etat_de_cette_installation(self):
        return dict({"donnees": str(self.donnees), "racine": str(sup._racine_paquet()), "pid": 99,
                     "mode": "local", "passage": {"niveau": "ok", "texte": "ok"}}, **self.etat)

    def repondre(self, req):
        if req.url.path == "/api/entree":
            return httpx.Response(200, json={"code": "c0de"})
        if self.sur_le_port is None:
            raise httpx.ConnectError("refusé")
        if isinstance(self.sur_le_port, int):
            return httpx.Response(self.sur_le_port)
        assert req.headers.get("x-jobsearch-jeton") == "jeton-test"
        return httpx.Response(200, json=self.sur_le_port)


def attendre(cond, s=3):
    fin = time.monotonic() + s
    while time.monotonic() < fin:
        if cond():
            return True
        time.sleep(0.01)
    return False


def test_port_libre_le_tableau_est_lance_puis_pret(tmp_path):
    b = Banc(tmp_path)
    assert b.s.assurer_tableau()
    assert [p.args[:1] for p in b.lances] == [["web"]] and b.lances[0].args[1:] == ["--hote", "127.0.0.1", "--port", "8775"]
    e = b.evenements[-1]
    assert e["evenement"] == "tableau" and e["pret"] and e["adresse"] == "http://localhost:8775/"
    assert e["entree"] == "http://localhost:8775/entree?code=c0de&suivant=%2F%3Fouverture%3D1"


def test_tableau_de_cette_installation_adopte(tmp_path):
    b = Banc(tmp_path)
    b.sur_le_port = b.etat_de_cette_installation()
    assert b.s.assurer_tableau() and b.lances == [] and b.s.web is None


def test_autre_installation_refusee(tmp_path):
    b = Banc(tmp_path)
    b.sur_le_port = dict(b.etat_de_cette_installation(), donnees="/ailleurs")
    assert not b.s.assurer_tableau() and b.lances == []
    assert "autre installation (/ailleurs)" in b.evenements[-1]["erreur"]
    b.sur_le_port = 401
    assert not b.s.assurer_tableau() and "refuse le jeton" in b.evenements[-1]["erreur"]
    b.sur_le_port = 500
    assert not b.s.assurer_tableau() and "autre programme" in b.evenements[-1]["erreur"]


def test_ancien_tableau_remplace(tmp_path, monkeypatch):
    b = Banc(tmp_path)
    b.sur_le_port = dict(b.etat_de_cette_installation(), racine="/ancienne/copie/jobsearch", pid=1234)
    arretes = []

    def terminer(pid):
        arretes.append(pid)
        b.sur_le_port = None
        return True
    monkeypatch.setattr(b.s, "terminer_ancien", terminer)
    assert b.s.assurer_tableau()
    assert arretes == [1234] and [p.args[0] for p in b.lances] == ["web"]


def test_tableau_tombe_relance(tmp_path):
    b = Banc(tmp_path)
    assert b.s.assurer_tableau()
    premier = b.lances[0]
    b.sur_le_port = None                   # mort : le port se libère
    premier.kill()
    # Le second lancement précède le sondage qui le déclare prêt : attendre l'état final, pas le lancement.
    assert attendre(lambda: b.s.tableau_pret and len(b.lances) == 2)
    assert b.s.relances == 1 and b.s.web is b.lances[1]


def test_demarrage_de_la_vm_relaie_ses_etapes(tmp_path):
    sortie = "étape : Démarrage de la machine virtuelle\nétape : Lancement du travailleur\n{}\n"
    b = Banc(tmp_path, sorties={"vm": sortie})
    fini = threading.Event()
    assert b.s.demarrer_vm(ensuite=fini.set)
    assert fini.wait(3)
    t = b.types()
    assert t[0] == "occupe" and t[1] == "page" and b.evenements[1]["page"] == "demarrage"
    assert [e["texte"] for e in b.evenements if e["evenement"] == "etape"] == [
        "Démarrage de la machine virtuelle", "Lancement du travailleur"]
    assert "recharger_accueil" in t
    assert any(e.get("texte") == "Démarrage de la machine virtuelle : terminé." for e in b.evenements)


def test_une_commande_a_la_fois(tmp_path):
    b = Banc(tmp_path, vivants=("web", "passage"))
    assert b.s.executer(["passage"], "Passage")
    assert not b.s.executer(["vm", "arreter"], "Arrêt")
    assert [p.args[0] for p in b.lances] == ["passage"]


def test_echeances_un_seul_a_la_fois(tmp_path):
    b = Banc(tmp_path, vivants=("web", "echeances"))
    assert b.s.lancer_echeances() and not b.s.lancer_echeances()


def test_quitter_eteint_la_vm_puis_le_tableau(tmp_path):
    b = Banc(tmp_path, etat={"mode": "distant"}, vivants=("web", "echeances"))
    b.s.assurer_tableau()
    b.s.rafraichir()
    b.s.lancer_echeances()
    web, ech = b.lances[0], b.lances[1]
    b.s.quitter()
    assert ech.termine and web.termine
    assert [p.args for p in b.lances][-1] == ["vm", "arreter"]
    arret = next(e for e in b.evenements if e["evenement"] == "arret")
    assert arret["passage_interrompu"] is True and b.types()[-1] == "fin"


def test_quitter_en_local_sans_vm(tmp_path):
    b = Banc(tmp_path)
    b.s.assurer_tableau()
    b.s.rafraichir()
    b.s.quitter()
    assert "arret" not in b.types() and ["vm", "arreter"] not in [p.args for p in b.lances]


def test_fin_de_l_entree_arrete_sans_eteindre_la_vm(tmp_path):
    b = Banc(tmp_path, etat={"mode": "distant"})
    b.sur_le_port = b.etat_de_cette_installation()
    lignes = io.StringIO('{"ordre": "entree", "suivant": "/sante", "id": 7}\npas du json\n')
    b.s.demarrer = lambda: None
    assert b.s.boucle(lignes) == 0
    e = next(e for e in b.evenements if e["evenement"] == "entree")
    assert e["id"] == 7 and e["adresse"].endswith("suivant=%2Fsante")
    assert "arret" not in b.types() and b.types()[-1] == "fin"
    assert "ordre illisible" in (tmp_path / "logs" / "superviseur.log").read_text(encoding="utf-8")



# --- La fermeture : « fin » toujours émis, puis plus rien sur la sortie -----------------------------------------
# L'interpréteur se ferme dès que le fil principal rend ; un fil démon surpris en pleine écriture sur stdout le fait
# échouer (« Fatal Python error: _enter_buffered_busy », code 134 sur Mac).


def test_fin_emise_avant_de_liberer_le_fil_principal(tmp_path):
    b = Banc(tmp_path)
    b.s.assurer_tableau()
    b.s.rafraichir()
    arret_a_la_fin = []
    recevoir = b.recevoir

    def ecrire(ligne):
        if '"fin"' in ligne:
            arret_a_la_fin.append(b.s.arret.is_set())
        recevoir(ligne)
    b.s._ecrire = ecrire
    assert b.s.quitter() is True
    assert arret_a_la_fin == [False] and b.s.arret.is_set()


def test_plus_rien_n_est_ecrit_apres_fin(tmp_path):
    b = Banc(tmp_path)
    b.s.quitter(eteindre_vm=False)
    n = len(b.evenements)
    assert b.s.emettre("etat", mode="local") is False and b.s.emettre("fin") is False
    assert len(b.evenements) == n and b.types().count("fin") == 1


def test_un_fil_qui_emet_apres_la_fin_n_ecrit_rien(tmp_path):
    """Une commande coupée à la fermeture (démarrage de la VM) relaie encore ses dernières lignes et « occupe »
    après la fin : rien ne part."""
    b = Banc(tmp_path, vivants=("web", "vm"))
    lignes = threading.Event()

    class Sortie:                          # la sortie de la commande se prolonge au-delà de son arrêt
        def __iter__(self):
            yield "étape : Création de la machine virtuelle\n"
            lignes.wait(3)
            yield "étape : Installation du système\n"
    assert b.s.demarrer_vm()
    p = b.lances[-1]
    p.stdout = Sortie()
    b.s.quitter(eteindre_vm=False)
    lignes.set()
    assert attendre(lambda: b.s.commande is None)
    assert b.types()[-1] == "fin" and b.types().count("fin") == 1


def test_des_fils_bavards_s_arretent_net_a_la_fin(tmp_path):
    b = Banc(tmp_path)
    tenir = threading.Event()

    def bavard():
        while not tenir.is_set():
            b.s.emettre("etat", mode="local")
    fils = [threading.Thread(target=bavard, daemon=True) for _ in range(3)]
    for f in fils:
        f.start()
    assert attendre(lambda: len(b.evenements) > 20)
    b.s.quitter(eteindre_vm=False)
    n = len(b.evenements)
    time.sleep(0.05)
    tenir.set()
    for f in fils:
        f.join(3)
    assert len(b.evenements) == n and b.types()[-1] == "fin"


def test_quitter_deux_fois_attend_la_premiere_fermeture(tmp_path):
    b = Banc(tmp_path, etat={"mode": "distant"}, vivants=("web", "vm"))
    b.s.assurer_tableau()
    b.s.rafraichir()
    premier = threading.Thread(target=b.s.quitter, daemon=True)
    premier.start()
    assert attendre(lambda: ["vm", "arreter"] in [p.args for p in b.lances])   # la VM s'éteint (longuement)
    rendu = []
    second = threading.Thread(target=lambda: rendu.append(b.s.quitter()), daemon=True)
    second.start()
    second.join(0.2)
    assert second.is_alive() and "fin" not in b.types()         # le second attend, il ne rend pas avant « fin »
    b.lances[-1].terminate()                                   # la VM est éteinte
    premier.join(3)
    second.join(3)
    assert rendu == [True] and b.types().count("fin") == 1 and b.types()[-1] == "fin"
    assert [p.args for p in b.lances].count(["vm", "arreter"]) == 1


def test_signal_pendant_la_fermeture_du_meme_fil(tmp_path):
    """SIGTERM interrompt le fil principal en pleine fermeture (fin de l'entrée) : le gestionnaire ne doit ni
    attendre ce fil (blocage), ni l'arrêter avant « fin »."""
    b = Banc(tmp_path, etat={"mode": "distant"})
    b.s.assurer_tableau()
    b.s.rafraichir()
    reponses = []
    recevoir = b.recevoir

    def ecrire(ligne):
        recevoir(ligne)
        if '"arret"' in ligne:             # le gestionnaire du signal, dans le même fil, pendant une émission
            reponses.append(b.s.quitter(eteindre_vm=False))
            reponses.append(b.s.emettre("message", texte="pendant l'émission"))   # sortie réentrante
    b.s._ecrire = ecrire
    fil = threading.Thread(target=b.s.quitter, daemon=True)
    fil.start()
    fil.join(3)
    assert not fil.is_alive() and reponses == [False, True]
    assert b.types()[-1] == "fin" and b.types().count("fin") == 1


def test_enveloppe_morte_plus_aucune_ecriture(tmp_path):
    b = Banc(tmp_path)
    essais = []

    def tube_rompu(ligne):
        essais.append(ligne)
        raise BrokenPipeError(32, "Broken pipe")
    b.s._ecrire = tube_rompu
    b.s.demarrer = lambda: None
    assert b.s.emettre("etat") is False
    assert b.s.boucle(io.StringIO("")) == 0                    # fin de l'entrée : l'enveloppe est morte
    assert len(essais) == 1 and b.s.arret.is_set()


def test_fin_de_l_entree_fermeture_hors_delai_fin_quand_meme(tmp_path, monkeypatch):
    b = Banc(tmp_path)
    b.s.demarrer = lambda: None
    b.s.quitter = lambda eteindre_vm=True: None               # une fermeture qui n'aboutit pas
    monkeypatch.setattr(sup, "DELAI_ARRET_VM", -29.95)          # arret.wait(0,05 s)
    assert b.s.boucle(io.StringIO("")) == 0
    assert b.types() == ["fin"]


SUPERVISEUR_BAVARD = r"""
import sys, threading
from jobsearch import superviseur as sup

def sans_processus(*a, **k):
    raise OSError("aucun processus dans ce test")
s = sup.Superviseur(port=8799, donnees=sys.argv[1], lancer=sans_processus)
s.mode = "local"
def bavard():
    while True:
        s.emettre("etat", texte="x" * 300)
def demarrer():                    # appelé par boucle(), après l'installation des gestionnaires de signaux
    for _ in range(4):
        threading.Thread(target=bavard, daemon=True).start()
s.demarrer = demarrer
if sys.argv[2] == "signal":
    sup.Superviseur = lambda **k: s
    sys.exit(sup.commande(port=8799))
sys.exit(s.boucle())
"""


def _superviseur_reel(tmp_path, mode):
    import os
    import subprocess
    import sys
    env = dict(os.environ, JOBSEARCH_DATA=str(tmp_path), PYTHONUTF8="1")
    return subprocess.Popen([sys.executable, "-c", SUPERVISEUR_BAVARD, str(tmp_path), mode], env=env,
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def _fin_propre(p, sortie, erreurs):
    lignes = sortie.decode("utf-8").splitlines()
    assert "Fatal Python error" not in erreurs.decode("utf-8", "replace"), erreurs[-2000:]
    assert p.returncode == 0, erreurs[-2000:]
    assert json.loads(lignes[-1]) == {"evenement": "fin"}
    assert sum(1 for l in lignes if '"fin"' in l) == 1


def test_processus_reel_quitter_sort_proprement(tmp_path):
    """Le vrai processus, sa vraie sortie standard et des fils démons qui écrivent sans cesse : « quitter » rend
    le code 0, sans erreur fatale de l'interpréteur, et « fin » est la dernière ligne."""
    for _ in range(3):
        p = _superviseur_reel(tmp_path, "boucle")
        sortie, erreurs = p.communicate(b'{"ordre": "quitter"}\n', timeout=60)
        _fin_propre(p, sortie, erreurs)


def test_processus_reel_fin_de_l_entree_sort_proprement(tmp_path):
    p = _superviseur_reel(tmp_path, "boucle")
    sortie, erreurs = p.communicate(b"", timeout=60)
    _fin_propre(p, sortie, erreurs)


def test_processus_reel_enveloppe_morte_sort_proprement(tmp_path):
    """L'enveloppe meurt : plus personne ne lit la sortie, puis l'entrée se ferme. Ce qui restait dans le tampon
    de stdout ne doit pas faire échouer la fermeture de l'interpréteur (« BrokenPipeError », code 120)."""
    p = _superviseur_reel(tmp_path, "boucle")
    p.stdout.readline()
    p.stdout.close()
    time.sleep(0.2)
    p.stdin.close()
    erreurs = p.stderr.read()
    assert p.wait(60) == 0 and erreurs == b"", erreurs[-2000:]


@pytest.mark.skipif(not POSIX, reason="SIGTERM n'est pas un signal capturable sous Windows")
def test_processus_reel_sigterm_sort_proprement(tmp_path):
    import signal
    p = _superviseur_reel(tmp_path, "signal")
    p.stdout.readline()                                        # il tourne et écrit
    p.send_signal(signal.SIGTERM)
    sortie, erreurs = p.communicate(timeout=60)                # l'entrée reste ouverte jusqu'ici
    _fin_propre(p, sortie, erreurs)

def test_entree_a_usage_unique():
    from fastapi.testclient import TestClient
    from jobsearch.web import app as appmod
    web = TestClient(appmod.app)
    code = web.post("/api/entree").json()["code"]
    neuf = TestClient(appmod.app)
    neuf.cookies.clear()
    assert neuf.get("/api/etat").status_code == 401
    r = neuf.get("/entree", params={"code": code, "suivant": "/sante"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/sante"
    assert "httponly" in r.headers["set-cookie"].lower() and "samesite=strict" in r.headers["set-cookie"].lower()
    autre = TestClient(appmod.app)
    autre.cookies.clear()
    r = autre.get("/entree", params={"code": code}, follow_redirects=False)       # déjà servi
    assert r.headers["location"] == "/connexion"
    r = autre.get("/entree", params={"code": "invente"}, follow_redirects=False)
    assert r.headers["location"] == "/connexion"
    sans_jeton = TestClient(appmod.app)
    sans_jeton.cookies.clear()
    assert sans_jeton.post("/api/entree").status_code == 401                       # le code exige le jeton


def test_entree_ne_mene_qu_au_site():
    from fastapi.testclient import TestClient
    from jobsearch.web import app as appmod
    web = TestClient(appmod.app)
    code = web.post("/api/entree").json()["code"]
    r = web.get("/entree", params={"code": code, "suivant": "//ailleurs.example"}, follow_redirects=False)
    assert r.headers["location"] == "/"


def test_commande_superviseur_dans_la_cli():
    from jobsearch import cli
    assert Path(cli.__file__).read_text(encoding="utf-8").count('"superviseur"') == 1


def test_demarrage_de_la_vm_garde_plus_longue_que_ses_etapes(tmp_path, monkeypatch):
    """La garde du démarrage couvre la somme des étapes bornées du premier démarrage (essai Windows : une
    heure coupait l'installation en route)."""
    b = Banc(tmp_path, sorties={"vm": "{}\n"})
    gardes = []
    monkeypatch.setattr(b.s, "garde", lambda proc, secondes: gardes.append(secondes))
    fini = threading.Event()
    assert b.s.demarrer_vm(ensuite=fini.set) and fini.wait(3)
    assert gardes == [sup.DELAI_DEMARRAGE_VM] and sup.DELAI_DEMARRAGE_VM >= 3600 + 1800 + 2 * 900 + 1800


# --- Démarrage impossible : l'erreur dite à l'écran, jamais un simple « code 1 » ------------------------------


def test_en_panne_dit_l_erreur_et_attend_reessayer(tmp_path):
    lignes = []
    r = sup.en_panne(ValueError("Unknown scheme for proxy URL"), entree=['{"ordre": "reessayer"}\n'],
                     ecrire=lignes.append, donnees=tmp_path)
    assert r is True
    ev = json.loads(lignes[0])
    assert ev["evenement"] == "tableau" and ev["pret"] is False
    assert "ValueError: Unknown scheme for proxy URL" in ev["erreur"]
    assert len(lignes) == 1                                   # pas de « fin » : on réessaie
    journal = (tmp_path / "logs" / "superviseur.log").read_text(encoding="utf-8")
    assert "démarrage impossible" in journal and "ValueError" in journal


def test_en_panne_quitter_annonce_la_fin(tmp_path):
    lignes = []
    entree = ["", "pas du json\n", '"chaine"\n', '{"ordre": "rafraichir"}\n', '{"ordre": "quitter"}\n',
              '{"ordre": "reessayer"}\n']
    assert sup.en_panne(OSError("x"), entree=entree, ecrire=lignes.append, donnees=tmp_path) is False
    assert [json.loads(l)["evenement"] for l in lignes] == ["tableau", "fin"]


def test_en_panne_fin_de_l_entree(tmp_path):
    lignes = []
    assert sup.en_panne(ImportError("socksio"), entree=[], ecrire=lignes.append, donnees=tmp_path) is False
    assert json.loads(lignes[-1])["evenement"] == "fin"


def test_en_panne_message_borne_et_enveloppe_morte(tmp_path):
    lignes = []
    sup.en_panne(ValueError("é" * 2000), entree=[], ecrire=lignes.append, donnees=tmp_path)
    assert len(json.loads(lignes[0])["erreur"]) < 500

    def morte(ligne):
        raise OSError("tube fermé")
    assert sup.en_panne(ValueError("x"), entree=[], ecrire=morte, donnees=tmp_path) is False


def test_en_panne_journal_impossible(tmp_path):
    fichier = tmp_path / "fichier"
    fichier.write_text("")                                   # « logs » ne peut pas être créé dessous
    lignes = []
    assert sup.en_panne(ValueError("x"), entree=[], ecrire=lignes.append, donnees=fichier) is False
    assert json.loads(lignes[0])["evenement"] == "tableau"


def test_commande_ne_s_arrete_plus_sur_une_erreur_de_demarrage(monkeypatch, tmp_path):
    essais = []

    class Superviseur:
        def __init__(self, port, hote_web):
            essais.append(port)
            if len(essais) == 1:
                raise ValueError("Unknown scheme for proxy URL URL('socks4://proxy:1080')")
            self.donnees = tmp_path

        def journal(self, texte):
            pass

        def boucle(self):
            return 0

    pannes = []
    monkeypatch.setattr(sup, "Superviseur", Superviseur)
    monkeypatch.setattr(sup, "en_panne", lambda e: pannes.append(e) or True)
    monkeypatch.setattr("signal.signal", lambda *a: None)
    assert sup.commande(port=8775) == 0
    assert len(essais) == 2 and isinstance(pannes[0], ValueError)


def test_commande_quitte_proprement_si_on_ne_reessaie_pas(monkeypatch):
    def jamais(port, hote_web):
        raise ImportError("socksio")
    monkeypatch.setattr(sup, "Superviseur", jamais)
    monkeypatch.setattr(sup, "en_panne", lambda e: False)
    assert sup.commande(port=8775) == 0
