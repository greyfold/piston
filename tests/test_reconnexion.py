"""Session d'IA expirée (reconnexion.py) : le moteur se dit connecté, mais le fournisseur refuse la session.
Repérée dans la réponse du moteur, elle traverse le travailleur, est notée par le Mac (une notification la
première fois), passe l'IA en « session expirée » avec un bandeau sur chaque page, et s'en va à la
reconnexion, à la déconnexion ou au premier appel réussi. Aucun vrai moteur n'est lancé (conftest)."""

import subprocess
import sys
import time

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from jobsearch import connexion_ia, moteur, reconnexion
from jobsearch.sources.base import RouteCassee
from jobsearch.travailleur import client as cl
from jobsearch.travailleur import jeton, serveur


class Reponse(BaseModel):
    note: int


@pytest.fixture
def notifications(monkeypatch):
    vues = []
    monkeypatch.setattr("jobsearch.notify.notifier", lambda *a, **k: vues.append((a, k)) or [])
    return vues


@pytest.fixture
def distant(tmp_path, monkeypatch):
    monkeypatch.setattr(jeton, "DATA", tmp_path)
    return cl.Distant("http://testserver", jeton.lire(), http=TestClient(serveur.app))


# --- Ce qui dit qu'une session est à refaire ---------------------------------------------------

@pytest.mark.parametrize("texte", [
    "Not logged in · Please run /login",
    'API Error: 401 {"type":"error","error":{"type":"authentication_error","message":"OAuth token has expired."}}',
    "OAuth token revoked. Please run /login",
    "Invalid API key · Please run /login",
    "unexpected status 401 Unauthorized: Missing bearer",
    "error: invalid_grant (refresh token is no longer valid)",
    "Your session has expired, please sign in again",
    "HTTP 401",
])
def test_session_expiree_reconnue(texte):
    assert moteur.session_expiree(texte)


@pytest.mark.parametrize("texte", [
    "", None, "Claude AI usage limit reached|1762470000", "annonce 4012345678 illisible",
    "réponse hors format (401 caractères)", "Claude Code is not available on the Free plan.",
])
def test_ce_qui_n_est_pas_une_session_expiree(texte):
    assert not moteur.session_expiree(texte)


def test_claude_jeton_expire_leve_session_expiree(monkeypatch):
    monkeypatch.setattr(moteur, "executable", lambda: "/opt/claude")
    def faux(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="OAuth token has expired. Please run /login")
    with pytest.raises(moteur.SessionExpiree, match="session Claude a expiré") as e:
        moteur.executer(moteur.Tache("essai", "C."), "x", executer_=faux)
    assert e.value.fournisseur == "claude" and e.value.bloquant
    assert isinstance(e.value, moteur.MoteurNonConnecte)       # le passage le traite comme un réglage à faire


# --- La marque elle-même ------------------------------------------------------------------------

def test_marque_notee_une_fois_puis_effacee(notifications):
    assert reconnexion.requise("claude") is None
    assert reconnexion.signaler("claude") is True
    assert reconnexion.signaler("claude") is False            # déjà notée : pas de seconde notification
    assert len(notifications) == 1
    (titre, texte), k = notifications[0]
    assert "Claude à reconnecter" in titre and "expiré" in texte
    assert k["lien"] == "/?connexion=claude" and k["bouton"] == "Me reconnecter" and k["urgent"]
    assert reconnexion.requise("claude")["depuis"]
    reconnexion.signaler("codex")
    reconnexion.effacer("claude")
    assert reconnexion.requise("claude") is None and reconnexion.requise("codex")
    reconnexion.effacer()
    assert not reconnexion._fichier().exists()


def test_fournisseur_inconnu_et_fichier_illisible_ignores(notifications):
    assert reconnexion.signaler("inconnu") is False and reconnexion.signaler(None) is False
    assert reconnexion.requise("inconnu") is None and notifications == []
    reconnexion._fichier().write_text("{pas du json", encoding="utf-8")
    assert reconnexion.requise("claude") is None
    reconnexion._fichier().write_text('["claude"]', encoding="utf-8")
    assert reconnexion.requise("claude") is None
    reconnexion._fichier().write_text('{"claude": "oui"}', encoding="utf-8")
    assert reconnexion.requise("claude") is None
    assert reconnexion.signaler("claude") is True            # un fichier abîmé est remplacé


def test_appliquer_seulement_a_un_moteur_qui_se_dit_connecte():
    connecte = {"installe": True, "connecte": True, "abonnement": "max", "message": "Connecté"}
    assert reconnexion.appliquer("claude", connecte) == connecte          # rien à refaire
    reconnexion.signaler("claude")
    e = reconnexion.appliquer("claude", connecte)
    assert e["connecte"] is False and e["session_expiree"] is True and e["session_expiree_depuis"]
    assert "Ta session Claude a expiré" in e["message"] and "navigateur" in e["message"]
    assert connecte["connecte"] is True                                    # l'état reçu n'est pas modifié
    non = {"installe": True, "connecte": False, "message": "pas connecté"}
    assert reconnexion.appliquer("claude", non) == non


# --- Du travailleur au Mac -----------------------------------------------------------------------

def test_session_expiree_traverse_le_travailleur_et_est_notee(distant, monkeypatch, notifications):
    def refus(t, m):
        raise moteur.SessionExpiree("ta session Codex a expiré : reconnecte-toi à ton compte OpenAI", "codex")
    monkeypatch.setattr(moteur, "executer", refus)
    with pytest.raises(moteur.SessionExpiree, match="Codex a expiré") as e:
        distant.executer(moteur.Tache("essai", "C.", schema=Reponse, fournisseur="codex"), "x")
    assert e.value.fournisseur == "codex" and e.value.bloquant
    assert reconnexion.requise("codex") and len(notifications) == 1

    # Le moteur répond de nouveau (reconnecté autrement) : la marque s'en va.
    monkeypatch.setattr(moteur, "executer", lambda t, m: moteur.Resultat(texte='{"note": 1}', brut={"note": 1}))
    distant.executer(moteur.Tache("essai", "C.", schema=Reponse, fournisseur="codex"), "x")
    assert reconnexion.requise("codex") is None


def test_autre_refus_du_moteur_ne_marque_rien(distant, monkeypatch, notifications):
    def refus(t, m):
        raise moteur.MoteurImpossible("limite d'usage de l'abonnement Claude atteinte", bloquant=True)
    monkeypatch.setattr(moteur, "executer", refus)
    with pytest.raises(moteur.MoteurImpossible) as e:
        distant.executer(moteur.Tache("essai", "C."), "x")
    assert not isinstance(e.value, moteur.SessionExpiree)
    assert reconnexion.requise("claude") is None and notifications == []


def test_session_expiree_d_une_source_garde_son_erreur(distant, notifications):
    """Une route qui attend une autre erreur (une source) la reçoit toujours ; la session est notée quand même."""
    class Reponse422:
        status_code = 422

        @staticmethod
        def json():
            return {"erreur": "ta session Claude a expiré", "session_expiree": "claude"}
    distant.http = type("H", (), {"request": lambda self, *a, **k: Reponse422()})()
    with pytest.raises(RouteCassee):
        distant._appel("GET", "/sources/x/tester", erreur=RouteCassee)
    assert reconnexion.requise("claude")


def test_serveur_dit_quelle_session_a_expire(tmp_path, monkeypatch):
    monkeypatch.setattr(jeton, "DATA", tmp_path)
    monkeypatch.setattr(moteur, "executer", lambda t, m: (_ for _ in ()).throw(moteur.SessionExpiree("expirée", "grok")))
    web = TestClient(serveur.app)
    r = web.post("/moteur", json={"tache": moteur.Tache("essai", "C.").vers_dict(), "message": "x"},
                 headers={"Authorization": "Bearer " + jeton.lire()})
    assert r.status_code == 422 and r.json() == {"erreur": "expirée", "bloquant": True, "session_expiree": "grok"}


# --- Reconnexion et déconnexion --------------------------------------------------------------------

def test_reconnexion_reussie_efface_la_marque(monkeypatch):
    monkeypatch.setattr("jobsearch.profil.poser_fournisseur", lambda fid: None)
    reconnexion.signaler("claude")
    connexion_ia.annuler()
    try:
        connexion_ia.demarrer("claude", popen=lambda cmd, **kw: subprocess.Popen([sys.executable, "-c", "pass"], **kw))
        fin = time.time() + 10
        while time.time() < fin and reconnexion.requise("claude"):
            time.sleep(0.02)
        assert connexion_ia.etat()["etat"] == "connecte" and reconnexion.requise("claude") is None
    finally:
        connexion_ia.annuler()


@pytest.fixture
def web(reg, monkeypatch):
    from jobsearch.web import app as appmod
    monkeypatch.setattr(appmod, "_reg", lambda: type(reg)(reg.chemin))
    appmod.oublier_etat_ia()
    yield TestClient(appmod.app)
    appmod.oublier_etat_ia()


def test_bandeau_et_page_ia_quand_la_session_a_expire(web):
    sans = web.get("/").text
    assert 'id="session-expiree"' not in sans and "data-reconnexion-auto=" not in sans
    reconnexion.signaler("claude")
    for u in ("/", "/candidatures", "/offres", "/reglages"):
        html = web.get(u).text
        assert html.count('id="session-expiree"') == 1, u
        assert 'class="bandeau alerte" id="session-expiree"' in html
        assert 'data-connexion-ia="claude"' in html and 'data-reconnexion-auto="claude·' in html
        assert "Me reconnecter dans mon navigateur" in html
    accueil = web.get("/").text
    assert "Ton IA n'est plus connectée" not in accueil            # pas deux bandeaux pour la même chose
    ia = web.get("/ia").text
    assert "session expirée" in ia and "Ta session Claude a expiré" in ia
    assert 'aria-label="Se reconnecter avec Claude"' in ia and "Se déconnecter" not in ia


def test_deconnexion_efface_la_marque(web, monkeypatch):
    from jobsearch import vm
    from jobsearch.travailleur import client as travailleur
    from jobsearch.web import app as appmod
    monkeypatch.setattr(travailleur, "distant", lambda: True)
    monkeypatch.setattr(appmod, "_etat_vm", lambda frais=False: None)
    monkeypatch.setattr(vm, "deconnexion", lambda f="claude": "ok")
    reconnexion.signaler("claude")
    r = web.post("/ia/claude/deconnecter", follow_redirects=False)
    assert r.status_code == 303 and reconnexion.requise("claude") is None


def test_etat_vu_de_la_vm_passe_en_session_expiree(monkeypatch):
    from jobsearch.travailleur import client as travailleur
    from jobsearch.web import app as appmod
    monkeypatch.setattr(travailleur, "distant", lambda: True)
    vus = {"claude": {"installe": True, "connecte": True, "abonnement": "pro", "message": "Connecté au compte Claude"}}
    assert appmod.etat_ia("claude", vus)["message"].endswith("(machine virtuelle)")
    reconnexion.signaler("claude")
    e = appmod.etat_ia("claude", vus)
    assert e["connecte"] is False and e["session_expiree"] and "machine virtuelle" not in e["message"]
