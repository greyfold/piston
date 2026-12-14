"""La machine virtuelle du travailleur : ce qui est commun à tous les hôtes, et l'hyperviseur de chacun.

`jobsearch vm creer|demarrer|arreter|etat|connexion|supprimer`.

L'hyperviseur dépend du système (`hyperviseur()`) : Lima sur Virtualization.framework sur Mac
(`vm/lima.py`, et QEMU/KVM sous Linux plus tard), une distribution WSL2 dédiée sous Windows
(`vm/wsl.py`). L'invité est le même partout (`vm/invite.py`) : Ubuntu, avec Python, uv, Claude Code,
Google Chrome, Node.js et le serveur MCP de Chrome (chrome-devtools-mcp, version figée), installés au
premier démarrage depuis leurs sources officielles ; Codex, Antigravity CLI et Grok Build (versions
figées) au démarrage, s'ils manquent (moteur/fournisseurs.py) ; un écran virtuel (TigerVNC, Openbox)
où tourne Chrome, avec son propre profil dans la VM.

Ce que la VM voit et fait, quel que soit l'hôte :
- un seul dossier : `partage-vm/` des données (/donnees : jeton, journaux et cache du travailleur) ;
  ni le profil, ni la base, ni les sauvegardes, ni les dossiers de candidature, ni le dossier
  personnel, ni le coffre à clés, ni le courrier. Le code est copié dans la VM quand il a changé ;
- deux ports vers l'hôte, sur 127.0.0.1 seulement : le travailleur (jeton exigé) et l'écran (noVNC,
  mot de passe exigé), que l'application montre dans une fenêtre.

Les moteurs d'IA ne tournent que dans la VM : rien de ce que fait l'IA ne touche l'ordinateur hôte.

Connexion à l'IA : `jobsearch vm connexion [--fournisseur …]` ouvre la connexion du moteur dans la VM
(`claude auth login`, `codex login --device-auth`, Antigravity, `grok login --device-code`) ; la personne
se connecte à son propre compte, et les identifiants restent dans la VM.

Les fonctions propres à l'hyperviseur sont appelées par leur nom sur ce module (instance, creer,
_shell…) : les tests les y remplacent.
"""

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from .. import hote
from ..config import DATA, RACINE, reglages
from ..travailleur import jeton as jeton_vm
from . import invite
from .invite import (CODE, DONNEES, INSTALLER, LANCER, MCP_CHROME, POLITIQUE_CHROME, PORT_DEVTOOLS, PORT_VNC,  # noqa: F401
                     POSER_POLITIQUE, PROVISION_SYSTEME, PROVISION_UTILISATEUR)
from .lima import IMAGE, configuration, environnement_lima, limactl  # noqa: F401  (propres à Lima)

HYPERVISEUR = None
"""« lima » ou « wsl » ; None : celui du système (Lima sur Mac et Linux, WSL sous Windows)."""


def hyperviseur():
    from . import lima, wsl
    choix = HYPERVISEUR or os.environ.get("JOBSEARCH_HYPERVISEUR") or ("wsl" if hote.SYSTEME == "windows" else "lima")
    return wsl if choix == "wsl" else lima


class VMImpossible(Exception):
    """La VM ne peut pas démarrer. `besoin` : ce que le système doit préparer d'abord, une fois, avec
    l'accord de la personne (« activer » : WSL à activer ; « virtualisation » : coupée dans le PC) ;
    l'écran de démarrage l'accompagne au lieu de montrer une erreur."""

    def __init__(self, message="", besoin=None):
        super().__init__(message)
        self.besoin = besoin


# Place libre exigée sur le disque du Mac, en Go : le disque de la VM y grandit à mesure qu'elle
# écrit. Disque plein, Linux ne reçoit plus que des erreurs d'entrée-sortie (« Input/output
# error ») : mieux vaut le dire avant, en clair.
LIBRE_MIN_GO = {"creer": 15, "demarrer": 3}


def espace_libre_go():
    try:
        return shutil.disk_usage(DATA if DATA.exists() else Path.home()).free / 1024 ** 3
    except OSError:
        return None


def disque_plein(besoin_go=LIBRE_MIN_GO["demarrer"]):
    """Le message à montrer si le Mac n'a pas la place qu'il faut à la VM, sinon None."""
    libre = espace_libre_go()
    if libre is None or libre >= besoin_go:
        return None
    return ("le disque de %s est presque plein (%s libres) : la machine virtuelle a besoin d'au moins "
            "%d Go. Libère de la place, puis quitte et rouvre l'application"
            % (hote.libelle("ton"), ("%.1f Go" % libre) if libre >= 1 else ("%d Mo" % (libre * 1024)), besoin_go))


def exiger_espace(besoin_go):
    message = disque_plein(besoin_go)
    if message:
        raise VMImpossible(message)


def r():
    return reglages().get("vm") or {}


def nom():
    return r().get("nom", "jobsearch")


def port():
    return int(r().get("port", 8776))


def port_ecran():
    return int(r().get("port_ecran", 8777))


def ecran_motdepasse():
    """Le mot de passe de l'écran (VNC), dans le dossier partagé : lu par la VM au lancement,
    par le tableau de bord pour ouvrir l'écran. VNC n'en garde que 8 caractères."""
    import secrets
    from ..travailleur.jeton import partage
    f = partage() / "ecran.motdepasse"
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(secrets.token_urlsafe(6)[:8])
    return f.read_text(encoding="utf-8").strip()


def adresse_ecran():
    return "http://127.0.0.1:%d/vnc.html?autoconnect=1&resize=scale&reconnect=1&password=%s" % (
        port_ecran(), ecran_motdepasse())



EXECUTER = subprocess.run          # remplacé dans les tests


# --- Ce que l'hyperviseur fait (vm/lima.py, vm/wsl.py) ----------------------------------------


def instance():
    """La description de la VM (« status » : Running, Stopped…), ou None si elle n'existe pas."""
    return hyperviseur().instance()


def _shell(script, timeout=600, root=False, **kw):
    """Un script bash dans la VM (au nom de son compte, ou de root) ; VMImpossible s'il échoue."""
    res = hyperviseur().shell(script, timeout=timeout, root=root, **kw)
    if res.returncode != 0:
        raise VMImpossible("commande en échec dans la VM : %s" % ((res.stderr or res.stdout or "").strip()[-300:]))
    return res


def creer(timeout=1800):
    if instance():
        return "La machine virtuelle « %s » existe déjà." % nom()
    return hyperviseur().creer(timeout=timeout)


def ports_a_jour(i):
    """Les ports que la VM ouvre vers l'hôte sont-ils ceux des réglages ? (changés après sa création)"""
    return hyperviseur().ports_a_jour(i)


def mettre_les_ports_a_jour():
    return hyperviseur().mettre_les_ports_a_jour()


def _arreter_vm(attente_s=60):
    return hyperviseur().eteindre(attente_s)


def _agents():
    return hyperviseur().agents()


def _tuer_agents():
    return hyperviseur().nettoyer()


def copie_du_code(dest):
    """Ce qu'il faut au travailleur : le paquet et la configuration par défaut, rien d'autre."""
    import shutil as sh
    dest = Path(dest)
    sh.copy2(RACINE / "pyproject.toml", dest / "pyproject.toml")
    for d in ("src", "config"):
        sh.copytree(RACINE / d, dest / d, ignore=sh.ignore_patterns("__pycache__", "*.pyc"))
    return dest


def _fichiers_du_code(racine):
    """Les fichiers que `copie_du_code` emporte, dans le même ordre sur tous les systèmes : triés sur leur
    chemin relatif en texte. Triés comme des chemins, Windows ignore la casse et Linux non : l'hôte Windows
    et la VM ne calculaient pas la même empreinte (CV.docx, Lettre.docx…), le travailleur semblait toujours
    périmé et chaque tâche le relançait (test WSL2 du 12.12.2026)."""
    racine = Path(racine)
    yield racine / "pyproject.toml"
    for d in ("src", "config"):
        fichiers = [f for f in (racine / d).rglob("*")
                    if f.is_file() and "__pycache__" not in f.parts and f.suffix != ".pyc"]
        yield from sorted(fichiers, key=lambda f: f.relative_to(racine).as_posix())


def empreinte_code(racine=None):
    """L'empreinte du code qu'on copie dans la VM. Le travailleur rend la sienne (`/etat`) : si elle
    diffère de celle du Mac, il tourne sur un code périmé et `demarrer` le réinstalle."""
    import hashlib
    racine = Path(racine or RACINE)
    h = hashlib.sha256()
    for f in _fichiers_du_code(racine):
        h.update(f.relative_to(racine).as_posix().encode() + b"\0" + f.read_bytes() + b"\0")
    return h.hexdigest()[:16]


def version_python():
    """La version de Python que le projet exige (requires-python), installée par uv dans la VM."""
    import re
    m = re.search(r'requires-python\s*=\s*">=\s*(\d+\.\d+)', (RACINE / "pyproject.toml").read_text(encoding="utf-8"))
    return m.group(1) if m else "3.14"



def installer_code():
    import tempfile
    _shell('rm -rf "$HOME/%s"' % CODE, timeout=60)
    with tempfile.TemporaryDirectory(prefix="jobsearch-code-") as tmp:
        dossier = Path(tmp) / "code"
        dossier.mkdir()
        copie_du_code(dossier)
        hyperviseur().copier(dossier, CODE)
    v = version_python()
    _shell(INSTALLER % {"code": CODE, "pyv": v, "py": v.replace(".", ", ")}, timeout=900)
    # Posée à la fin seulement : une installation interrompue sera refaite au démarrage suivant.
    _shell('echo %s > "$HOME/%s/%s"' % (empreinte_code(), CODE, MARQUE_CODE), timeout=30)
    installer_moteurs()


MARQUE_CODE = ".empreinte-installee"     # hors de src/ et config/ : n'entre pas dans l'empreinte


def code_installe():
    """L'empreinte du code installé dans la VM (posée par `installer_code`), ou None. Une VM éteinte
    à la fermeture de l'application garde son code : rien à réinstaller s'il n'a pas changé."""
    try:
        r = _shell('cat "$HOME/%s/%s" 2>/dev/null || true' % (CODE, MARQUE_CODE), timeout=30)
    except (VMImpossible, subprocess.TimeoutExpired):
        return None
    return (r.stdout or "").strip() or None


def installer_moteurs():
    """Codex, Antigravity CLI et Grok Build, s'ils manquent. Un échec n'empêche pas le démarrage : les
    autres moteurs restent utilisables, et la page IA dit lequel n'est pas installé."""
    from ..moteur import fournisseurs
    try:
        _shell(fournisseurs.installer_vm(), timeout=900)
    except (VMImpossible, subprocess.TimeoutExpired) as e:
        journal_vm("installation des moteurs d'IA : %s" % e)



# --- Avancement du démarrage -----------------------------------------------------------

ETAPES = {
    # id : (libellé court du Stepper, ce qui se passe, durée attendue par défaut en secondes)
    "creation": ("Création", "Téléchargement d'Ubuntu et création de la machine virtuelle", 240),
    "systeme": ("Système", "Installation du système, de Chrome et des moteurs d'IA", 900),
    "demarrage": ("Démarrage", "Démarrage de la machine virtuelle", 45),
    "installation": ("Application", "Installation de l'application dans la machine virtuelle", 300),
    "verification": ("Vérification", "Vérification des moteurs d'IA", 20),
    "lancement": ("Lancement", "Lancement du travailleur", 15),
}


PLAFOND_ETAPE = .95
"""Part de son poids qu'une étape atteint à la durée attendue ; au-delà, la barre avance encore, de plus
en plus lentement, sans jamais finir l'étape : elle ne se fige pas (un essai sous Windows restait sur
« 95 % » sans qu'on sache si le démarrage attendait ou avait échoué)."""

BLOCAGE = (3, 20 * 60)
"""Une étape semble bloquée passé trois fois sa durée attendue, et au moins 20 minutes de plus : l'écran
propose alors d'arrêter le démarrage et de le relancer."""


def _part_faite(ecoule, attendue):
    """La part (0 à 1) d'une étape en cours, d'après le temps écoulé : linéaire jusqu'au plafond, puis
    une approche lente de 1 (la moitié du reste à chaque durée attendue de plus)."""
    import math
    if attendue <= 0:
        return PLAFOND_ETAPE
    seuil = attendue * PLAFOND_ETAPE
    if ecoule <= seuil:
        return max(ecoule, 0) / attendue
    return min(1 - (1 - PLAFOND_ETAPE) * math.pow(.5, (ecoule - seuil) / attendue), .999)


def _fichier_avancement():
    return DATA / "vm" / "demarrage.json"


def _fichier_durees():
    return DATA / "vm" / "durees.json"


def _lire_json(f, defaut):
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return defaut


class Avancement:
    """Le démarrage en cours, écrit dans `vm/demarrage.json` à chaque étape (le tableau de bord le lit)."""

    def __init__(self, plan, premiere, annoncer):
        self.durees = _lire_json(_fichier_durees(), {})
        self.annoncer = annoncer
        self.etat = {"debut": time.time(), "premiere": premiere, "fin": None, "erreur": None,
                     "plan": list(plan), "faites": [], "etape": None, "debut_etape": None, "pid": os.getpid()}
        self._ecrire()
        journal_vm("démarrage : %s (%s)" % ("première fois" if premiere else "VM existante", ", ".join(plan)))

    def _ecrire(self):
        f = _fichier_avancement()
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.etat, ensure_ascii=False), encoding="utf-8")
        tmp.replace(f)

    def _clore_etape(self):
        e = self.etat
        if e["etape"]:
            self.durees[e["etape"]] = round(time.time() - e["debut_etape"])
            e["faites"].append(e["etape"])
            e.setdefault("durees", {})[e["etape"]] = self.durees[e["etape"]]     # pour le diagnostic
            journal_vm("démarrage : étape %s faite en %d s" % (e["etape"], self.durees[e["etape"]]))

    def etape(self, id_, remplace=None):
        """Passe à l'étape `id_` ; `remplace` : l'étape prévue qu'elle prend à sa place (le code a changé)."""
        e = self.etat
        self._clore_etape()
        if remplace in e["plan"]:
            e["plan"][e["plan"].index(remplace)] = id_
        elif id_ not in e["plan"]:
            e["plan"].append(id_)
        e["etape"], e["debut_etape"] = id_, time.time()
        e["attendues"] = {i: self.durees.get(i, ETAPES[i][2]) for i in e["plan"]}
        self._ecrire()
        self.annoncer(ETAPES[id_][1])

    def finir(self, erreur=None, besoin=None):
        e = self.etat
        if erreur is None:
            self._clore_etape()
            try:
                _fichier_durees().write_text(json.dumps(self.durees), encoding="utf-8")
            except OSError:
                pass
        else:
            journal_vm("démarrage : échec à l'étape %s après %d s : %s" % (
                e["etape"], round(time.time() - (e["debut_etape"] or e["debut"])), erreur))
        e["etape"], e["fin"], e["erreur"] = (e["etape"] if erreur else None), time.time(), erreur
        e["besoin"] = besoin if erreur else None
        self._ecrire()
        if erreur is None:
            journal_vm("démarrage : prêt en %d s" % round(e["fin"] - e["debut"]))


def journal_vm(texte):
    """Une ligne datée dans logs/vm.log : les étapes du démarrage et leur durée, pour le diagnostic."""
    try:
        (DATA / "logs").mkdir(parents=True, exist_ok=True)
        with open(DATA / "logs" / "vm.log", "a", encoding="utf-8") as fh:
            fh.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), texte))
    except OSError:
        pass


def _oublier_echec():
    """La VM répond (allumée hors de ce démarrage) : un échec noté avant ne doit plus s'afficher."""
    e = _lire_json(_fichier_avancement(), None)
    if e and e.get("erreur"):
        e.update(erreur=None, etape=None, fin=e.get("fin") or time.time(), faites=list(e.get("plan", [])))
        _fichier_avancement().write_text(json.dumps(e, ensure_ascii=False), encoding="utf-8")


def diagnostic():
    """Le dernier démarrage, pour un signalement (signalement.py) : rien de la personne, seulement
    l'hyperviseur, l'étape, les durées et l'erreur (à anonymiser par l'appelant). None si aucun."""
    e = _lire_json(_fichier_avancement(), None)
    if not e or not e.get("debut"):
        return None
    a = avancement() or {}
    fin = e.get("fin") or time.time()
    return {"hyperviseur": hyperviseur().__name__.rsplit(".", 1)[-1], "premiere": bool(e.get("premiere")),
            "etat": "en cours" if a.get("en_cours") else "prête" if a.get("fini") else "échec",
            "etape": e.get("etape"), "duree_s": round(fin - e["debut"]),
            "etape_s": round(fin - e["debut_etape"]) if e.get("etape") and e.get("debut_etape") else None,
            "durees": dict(e.get("durees") or {}), "erreur": a.get("erreur") or ""}


def en_demarrage():
    """Vrai pendant que `demarrer` tourne (il tient le verrou `vm/demarrer.lock`), dans ce processus
    ou dans un autre (l'application lance `jobsearch vm demarrer`)."""
    return hote.tenu(DATA / "vm" / "demarrer.lock")


def avancement(maintenant=None):
    """Où en est le démarrage de la VM, pour l'écran de démarrage et le bandeau ; None si aucun n'a
    jamais été suivi. `en_cours`, `pourcentage`, `etapes` [{id, libelle, etat}], `detail` (l'étape en
    cours, en clair), `reste_min` (estimation), `erreur` (le dernier démarrage a échoué) et
    `etape_echouee` (l'étape où il a échoué, en clair). Pendant une étape : `ecoule_min` (depuis son
    début), `depasse` (elle dure plus que prévu, le démarrage continue) et `bloquee` (bien plus : la
    relance est proposée). `preparation` : ce que le système doit préparer avant la VM, une fois
    (`preparation()`), ou None."""
    e = _lire_json(_fichier_avancement(), None)
    if not e:
        return None
    maintenant = maintenant or time.time()
    en_cours = e.get("fin") is None and en_demarrage()
    attendues = e.get("attendues") or {i: ETAPES[i][2] for i in e.get("plan", [])}
    total = sum(attendues.values()) or 1
    fait = sum(attendues.get(i, 0) for i in e.get("faites", []))
    courante = e.get("etape")
    reste = total - fait
    ecoule, depasse, bloquee = 0, False, False
    if courante and en_cours:
        attendue = attendues.get(courante, ETAPES[courante][2])
        ecoule = max(maintenant - (e.get("debut_etape") or maintenant), 0)
        fait += attendue * _part_faite(ecoule, attendue)
        reste = max(attendue - ecoule, 0) + sum(attendues.get(i, 0) for i in e["plan"]
                                                if i not in e.get("faites", []) and i != courante)
        depasse = ecoule > attendue
        bloquee = ecoule > max(attendue * BLOCAGE[0], attendue + BLOCAGE[1])
    fini = e.get("fin") is not None and not e.get("erreur")
    erreur = e.get("erreur") or (None if fini or en_cours else "le démarrage s'est interrompu")
    etapes = [{"id": i, "libelle": ETAPES[i][0],
               "etat": "faite" if fini or i in e.get("faites", []) else "en_cours" if i == courante else "a_faire"}
              for i in e.get("plan", []) if i in ETAPES]
    return {"en_cours": en_cours, "premiere": bool(e.get("premiere")), "fini": fini, "erreur": erreur,
            "etape_echouee": ETAPES[courante][1] if erreur and courante in ETAPES else None,
            "pourcentage": 100 if fini else min(99, int(100 * fait / total)),
            "etapes": etapes, "detail": ETAPES[courante][1] if courante in ETAPES else None,
            "reste_min": max(1, round(reste / 60)) if en_cours else 0,
            "ecoule_min": int(ecoule // 60), "depasse": depasse, "bloquee": bloquee,
            "preparation": preparation(e.get("besoin")) if erreur and e.get("besoin") else None}


# --- Préparer le système, une fois (Windows : activer WSL) -------------------------------------


def preparation(besoin):
    """Où en est la préparation du système que demande `besoin` (VMImpossible.besoin), pour l'écran de
    démarrage : {"besoin", "etat": a_faire|en_cours|refusee|echec|a_redemarrer, "detail", "deja"}.
    None si l'hyperviseur n'a rien à préparer (Lima)."""
    f = getattr(hyperviseur(), "preparation", None)
    return f(besoin) if f else None


def preparer():
    """Lance la préparation du système (en arrière-plan : la personne doit d'abord donner son accord à
    Windows). Faux si elle est déjà en cours ou si l'hyperviseur n'a rien à préparer."""
    f = getattr(hyperviseur(), "preparer", None)
    return bool(f and f())


def redemarrer_ordinateur():
    """Redémarre l'ordinateur pour finir la préparation ; l'application se rouvre à la session suivante.
    Faux si rien n'attend de redémarrage."""
    f = getattr(hyperviseur(), "redemarrer_ordinateur", None)
    return bool(f and f())


def relancer(forcer=False, attente_s=10):
    """Relance le démarrage depuis l'application, sans rien perdre : le profil, la base et les dossiers
    restent sur l'hôte, et ce que la VM a déjà installé n'est pas refait. Un démarrage encore en cours
    n'est arrêté qu'avec `forcer` (étape bloquée) : sinon, rien n'est relancé (rend False). Attend que le
    nouveau démarrage tienne son verrou (au plus `attente_s`) : l'écran qui suit montre alors l'avancement,
    pas l'échec d'avant."""
    if en_demarrage():
        if not forcer:
            return False
        _arreter_demarrage()
    demarrer_en_arriere_plan()
    journal_vm("démarrage relancé depuis l'application%s" % (" (démarrage bloqué arrêté)" if forcer else ""))
    for _ in range(int(attente_s / .2)):
        if en_demarrage():
            break
        time.sleep(.2)
    return True


def _arreter_demarrage(attente_s=15):
    """Arrête le `jobsearch vm demarrer` en cours (noté dans demarrage.json) et ce qu'il a lancé : wsl.exe,
    limactl… La VM elle-même n'est pas touchée ; le démarrage suivant reprend où elle en est."""
    import psutil
    pid = (_lire_json(_fichier_avancement(), {}) or {}).get("pid")
    if not pid or pid == os.getpid():
        return
    try:
        p = psutil.Process(pid)
        enfants = p.children(recursive=True)
    except psutil.Error:
        return
    for q in [p] + enfants:
        try:
            q.kill()
        except psutil.Error:
            pass
    psutil.wait_procs([p] + enfants, timeout=attente_s)


def demarrer(attente_s=60, annoncer=None):
    """Démarre la VM (la crée au besoin), installe le code s'il a changé, lance le travailleur. Un seul
    à la fois : l'ouverture de l'application et un passage peuvent le demander ensemble ; le second
    attend, puis trouve le travailleur à jour et n'a rien à refaire. `annoncer(texte)` reçoit chaque
    étape ; `vm/demarrage.json` suit l'avancement (écran de démarrage, bandeau des pages)."""
    with hote.verrou(DATA / "vm" / "demarrer.lock", attendre=True):
        return _demarrer(attente_s, annoncer or (lambda texte: None))


def _demarrer(attente_s, annoncer):
    from ..travailleur import jeton
    jeton.lire()                                  # créé côté Mac, lu par la VM dans /donnees
    try:
        i = instance()
    except BaseException as ex:
        Avancement(["creation", "systeme", "installation", "lancement"], True, annoncer).finir(
            erreur=str(ex) or type(ex).__name__, besoin=getattr(ex, "besoin", None))
        raise
    if i and i.get("status") == "Running":
        # VM déjà allumée (l'application a été quittée sans l'éteindre) : rien à refaire si son
        # travailleur tourne sur le code de ce Mac ; aucun avancement à montrer.
        e = etat_a_jour()
        if e is not None:
            _oublier_echec()
            return e
        if not _repond():                         # éteinte, mais son agent Lima vit encore
            _tuer_agents()
            i = instance()
    if not i:
        a = Avancement(["creation", "systeme", "installation", "lancement"], True, annoncer)
    elif i.get("status") != "Running":
        a = Avancement(["demarrage", "verification", "lancement"], False, annoncer)
    else:
        a = Avancement(["verification", "lancement"], False, annoncer)
    try:
        e = _demarrer_suivi(a, i, attente_s)
    except BaseException as ex:
        a.finir(erreur=str(ex) or type(ex).__name__, besoin=getattr(ex, "besoin", None))
        raise
    a.finir()
    return e


def _repond():
    """La VM répond-elle vraiment ? L'hyperviseur la dit « Running » tant que son agent vit, y compris pendant
    qu'il s'éteint après un arrêt : fermer puis rouvrir l'application en une minute (09.12) laissait
    le démarrage la croire allumée, puis échouer sur « instance is stopped »."""
    try:
        return hyperviseur().shell("true", timeout=30).returncode == 0
    except subprocess.TimeoutExpired:
        return False


def eteinte():
    """Vrai si la VM existe, est arrêtée et qu'aucun démarrage n'est en route."""
    return not en_demarrage() and (instance() or {}).get("status") not in (None, "Running")


def demarrer_en_arriere_plan(popen=subprocess.Popen):
    """`jobsearch vm demarrer` dans un processus à part, comme au lancement de l'application : la VM
    éteinte en cours de route (fermeture manquée, arrêt du menu) se rallume sans passer par le terminal.
    Son avancement se suit comme celui du lancement (`avancement`, bandeau des pages)."""
    import sys
    (DATA / "logs").mkdir(parents=True, exist_ok=True)
    with open(DATA / "logs" / "vm-demarrage.log", "ab") as journal:
        popen([sys.executable, "-c", "import sys; from jobsearch.cli import main; sys.exit(main(['vm', 'demarrer']))"],
              stdin=subprocess.DEVNULL, stdout=journal, stderr=subprocess.STDOUT, cwd=os.path.expanduser("~"),
              **hote.options_groupe())          # son propre groupe : il survit à la page qui l'a lancé


def _demarrer_suivi(a, i, attente_s):
    exiger_espace(LIBRE_MIN_GO["demarrer" if i else "creer"])
    if not i:
        a.etape("creation")
        creer()
    elif not ports_a_jour(i):
        mettre_les_ports_a_jour()
    if (instance() or {}).get("status") != "Running":
        # La première fois, le premier démarrage installe aussi le système ; de même après une première
        # installation interrompue (l'hyperviseur sait si le système est en place).
        if not a.etat["premiere"] and getattr(hyperviseur(), "systeme_a_installer", lambda: False)():
            a.etat["premiere"] = True
            a.etape("systeme", remplace="demarrage")
        else:
            a.etape("systeme" if a.etat["premiere"] else "demarrage")
        hyperviseur().allumer()
    if code_installe() != empreinte_code():
        a.etape("installation", remplace="verification")
        installer_code()
    else:
        a.etape("verification")
        installer_moteurs()                       # s'ils manquent seulement
    a.etape("lancement")
    ecran_motdepasse()
    _shell(POSER_POLITIQUE, root=True, timeout=60)
    _shell(LANCER % {"donnees": DONNEES, "code": CODE, "port": port(), "ecran": port_ecran(),
                     "vnc": PORT_VNC, "devtools": PORT_DEVTOOLS}, timeout=120)
    hyperviseur().garder_allumee()
    fin = time.monotonic() + attente_s
    dernier = None
    while time.monotonic() < fin:
        try:
            return travailleur_etat()
        except Exception as ex:
            dernier = ex
            time.sleep(1)
    raise VMImpossible(travailleur_injoignable(dernier))


def journal_travailleur():
    """Où le travailleur écrit son journal, vu de l'hôte : dans le dossier partagé (la VM écrit dans
    /donnees/logs), pas dans les journaux de l'application."""
    return jeton_vm.partage() / "logs" / "travailleur.log"


def _raison_hote(ex):
    """Ce que l'hôte a reçu au dernier essai, en clair : jamais le texte brut de l'exception."""
    import httpx
    cause = ex.__cause__ if ex is not None and ex.__cause__ is not None else ex
    if ex is None:
        return "aucun essai"
    if isinstance(cause, httpx.ConnectError):
        return "connexion refusée"
    if isinstance(cause, httpx.TimeoutException):
        return "pas de réponse dans le délai"
    if isinstance(cause, httpx.HTTPError):
        return "connexion coupée (%s)" % type(cause).__name__
    texte = str(ex)
    if "jeton refusé" in texte:
        return "jeton refusé (HTTP 401)"
    if texte.startswith("travailleur : HTTP "):
        return texte.split(" : ", 1)[1]
    return "erreur %s" % type(ex).__name__


def _sonde(texte):
    """La sortie de SONDER_TRAVAILLEUR : ({processus, ecoute, http}, lignes du journal)."""
    tete, _, journal = (texte or "").replace("\r", "").partition("--- journal")
    valeurs = dict(l.split("=", 1) for l in tete.splitlines() if "=" in l)
    return valeurs, [l for l in journal.splitlines() if l.strip()]


def _nettoyer_ligne(ligne, n=300):
    """Une ligne du journal du travailleur, pour logs/vm.log : sans suite opaque longue (jeton, clé, code)."""
    import re
    return re.sub(r"[A-Za-z0-9_\-+/=.]{24,}", "[masqué]", ligne)[:n]


def travailleur_injoignable(dernier):
    """Le message de l'échec du lancement : ce que l'hôte a reçu au dernier essai et ce qu'en voit la VM
    (processus arrêté, vivant sans écoute, joignable dans la VM mais pas depuis l'hôte, réponse en erreur).
    Le détail (sonde, fin du journal du travailleur, nettoyée) va dans logs/vm.log ; le message reste
    une phrase, sans sortie brute ni secret."""
    raison = _raison_hote(dernier)
    try:
        r = hyperviseur().shell(invite.SONDER_TRAVAILLEUR % {"port": port(), "donnees": DONNEES}, timeout=60)
        sonde, journal = _sonde(r.stdout)
    except Exception as ex:                      # la sonde ne doit jamais masquer l'échec lui-même
        sonde, journal = {"sonde": "impossible (%s)" % type(ex).__name__}, []
    journal_vm("travailleur injoignable sur le port %d : hôte « %s » ; VM : %s" % (
        port(), raison, ", ".join("%s=%s" % kv for kv in sorted(sonde.items())) or "rien"))
    for ligne in journal:
        journal_vm("travailleur.log | %s" % _nettoyer_ligne(ligne))
    vivant = sonde.get("processus", "aucun") != "aucun"
    http_vm = sonde.get("http", "aucune")
    if sonde.get("processus") == "aucun":
        cas = "le travailleur s'est arrêté juste après son lancement"
    elif "jeton refusé" in raison or raison.startswith("HTTP "):
        cas = "le travailleur répond, mais par une erreur (%s)" % raison
    elif vivant and sonde.get("ecoute") == "non":
        cas = "le travailleur tourne dans la machine virtuelle mais n'écoute pas sur son port"
    elif vivant and http_vm.isdigit():
        cas = ("le travailleur répond dans la machine virtuelle, mais pas depuis l'ordinateur (%s) : "
               "le relais des ports de la machine virtuelle ne fonctionne pas" % raison)
    else:
        cas = "le travailleur ne répond pas (%s)" % raison
    return "%s, port %d (détail dans le journal de la machine virtuelle ; journal du travailleur : %s)" % (
        cas, port(), journal_travailleur())


def etat_a_jour():
    """L'état du travailleur s'il répond et tourne sur le code de ce Mac ; sinon None."""
    try:
        e = travailleur_etat()
    except Exception:
        return None
    return e if e.get("code") == empreinte_code() else None


def assurer_a_jour():
    """Avant de confier une tâche à la VM : réinstalle le code et relance le travailleur s'il
    tourne sur un autre code que celui du Mac (application mise à jour, VM restée allumée)."""
    if etat_a_jour() is None:
        demarrer()


def travailleur_etat():
    from ..travailleur.client import Distant
    return Distant("http://127.0.0.1:%d" % port()).etat()


def arreter():
    """À la fermeture de l'application, et par le menu."""
    i = instance()
    if not i:
        return "Aucune machine virtuelle « %s »." % nom()
    if i.get("status") == "Stopped":
        return "Machine virtuelle déjà arrêtée."
    _arreter_vm()
    return "Machine virtuelle arrêtée."


def etat():
    i = instance()
    out = {"existe": bool(i), "statut": (i or {}).get("status"), "travailleur": None}
    if i and i.get("status") == "Running":
        try:
            out["travailleur"] = travailleur_etat()
        except Exception as e:
            out["travailleur"] = {"erreur": str(e)}
    return out



def connexion(fournisseur="claude"):
    """La connexion du moteur dans la VM, sur l'entrée et la sortie de ce processus (le tableau de
    bord les lit : adresse, code). Une connexion laissée en route (fenêtre annulée côté hôte) garde
    son propre code : on la termine d'abord, sinon le code collé pourrait venir d'une autre tentative."""
    from ..moteur import fournisseurs
    f = fournisseurs.get(fournisseur)
    if (instance() or {}).get("status") != "Running":
        raise VMImpossible("la machine virtuelle est arrêtée : rouvre la connexion, l'application la redémarre")
    exiger_espace(LIBRE_MIN_GO["demarrer"])
    hyperviseur().tuer(MOTIFS_CONNEXION[f.id])
    return hyperviseur().interactif(f.connexion())


# Le processus d'une connexion en route, par moteur (pkill -f) : jamais le script qui le lance.
# Les crochets : le motif ne se reconnaît pas lui-même dans la commande qui le porte.
MOTIFS_CONNEXION = {"claude": "^claude.auth.login", "codex": "[c]odex login", "antigravity": "[a]ntigravity/agy$",
                    "grok": "[g]rok login"}



def deconnexion(fournisseur="claude"):
    """Déconnecte le moteur dans la VM : l'application n'utilise plus l'abonnement de la personne.
    Une connexion encore en route est arrêtée d'abord."""
    from ..moteur import fournisseurs
    f = fournisseurs.get(fournisseur)
    if (instance() or {}).get("status") != "Running":
        raise VMImpossible("la machine virtuelle est arrêtée : démarre-la, puis recommence")
    hyperviseur().tuer(MOTIFS_CONNEXION[f.id])
    _shell(f.deconnexion(), timeout=60)
    return "%s est déconnecté." % f.nom


def supprimer():
    if not instance():
        return "Aucune machine virtuelle « %s »." % nom()
    hyperviseur().supprimer()
    return "Machine virtuelle supprimée (les données de l'utilisateur, %s, restent)." % hote.libelle("sur")


def commande(action, fournisseur="claude"):
    try:
        if action == "creer":
            print(creer())
        elif action == "demarrer":
            # Les étapes, une ligne chacune, au fil de l'eau : l'application les montre en attendant.
            annoncer = lambda texte: print("étape : %s" % texte, flush=True)
            print(json.dumps(demarrer(annoncer=annoncer), ensure_ascii=False, indent=1))
        elif action == "arreter":
            print(arreter())
        elif action == "etat":
            print(json.dumps(etat(), ensure_ascii=False, indent=1))
        elif action == "connexion":
            return connexion(fournisseur)
        elif action == "deconnexion":
            print(deconnexion(fournisseur))
        elif action == "supprimer":
            print(supprimer())
    except (VMImpossible, subprocess.TimeoutExpired) as e:
        print("Machine virtuelle : %s" % e)
        return 1
    return 0

