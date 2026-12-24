"""Connexion à l'IA depuis le tableau de bord, sans terminal ni fenêtre à part.

Le tableau de bord lance `jobsearch connexion --fournisseur <id>` (dans la machine virtuelle :
`claude auth login`, `codex login --device-auth`, Antigravity, `grok login --device-code`) et lit
ce qu'il affiche :
- mode « code » (Claude, Antigravity) : une adresse ; la personne s'y connecte, puis colle le code
  obtenu dans la modale de la page, qui le transmet au processus ;
- mode « appareil » (Codex, Grok) : une adresse et un code court ; la personne ouvre l'adresse,
  tape ce code chez le fournisseur, et la connexion se termine seule.
Une seule connexion à la fois. Chaque lancement est une tentative, avec son identifiant (non secret) :
le suivi, l'envoi du code et l'annulation portent cet identifiant, et un ancien processus (annulé,
remplacé par « Réessayer ») ne touche plus à l'état de la tentative suivante. Chaque tentative a sa
propre adresse : le code d'un ancien onglet n'y vaut plus rien.
Le code collé n'est ni journalisé ni gardé : il passe seulement sur l'entrée du processus.
`logs/connexion.log` garde les étapes de chaque tentative (versions, adresse décrite sans ses
valeurs, forme du code, fin) pour comprendre un échec. Connecté : ce moteur devient celui de
l'application (profil).
"""

import os
import re
import secrets
import subprocess
import sys
import threading
from urllib.parse import parse_qs, urlsplit

from . import hote

ADRESSE = re.compile(r"https://[^\s\"'<>│|]+")
CODE_APPAREIL = re.compile(r"\b[A-Z0-9]{4,5}-[A-Z0-9]{4,5}\b")
ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[@-Z\\-_]")
# La ligne que le script de connexion écrit avant de lancer le moteur (`Fournisseur.connexion`).
VERSION_CLI = re.compile(r"^version-cli: *(.*)$", re.M)
# L'invite qui précède la réponse du moteur sur la même ligne (« Paste code here if prompted > »).
INVITE = re.compile(r"^[^<>]*>\s+(?=\S)")
# Ce qui ressemble à un code, un jeton ou une clé dans la sortie (un terminal renvoie ce qu'on y tape) :
# masqué dans le journal.
SECRET = re.compile(r"[A-Za-z0-9_\-#.~+=]{32,}")

_verrou = threading.Lock()
_proc = None
_etat = {"etat": "aucune"}      # aucune · preparation · attente_code · attente_appareil · verification · connecte · echec · annulee


def etat():
    with _verrou:
        return dict(_etat)


def _poser_si(tentative, **kw):
    """Met à jour l'état, seulement s'il est encore celui de `tentative` ; vrai si c'est fait."""
    with _verrou:
        if _etat.get("tentative") != tentative:
            return False
        if _etat.get("etat") == "annulee":
            return False
        _etat.update(kw)
        return True


def _active(e, tentative):
    """Vrai si l'état `e` est celui de `tentative`, encore en route (ni annulée ni remplacée)."""
    return e.get("tentative") == tentative and e.get("etat") != "annulee"


def _fournisseur(fid):
    from .moteur import fournisseurs
    return fournisseurs.get(fid)          # ValueError si inconnu


def commande(fournisseur="claude"):
    f = _fournisseur(fournisseur)
    return [sys.executable, "-c", "import sys; from jobsearch.cli import main; "
            "sys.exit(main(['connexion', '--fournisseur', %r]))" % f.id]


def demarrer(fournisseur="claude", popen=subprocess.Popen, nouvelle=False):
    """Lance une tentative de connexion et renvoie son état. Une connexion en cours est reprise telle
    quelle, sauf avec `nouvelle` (« Réessayer ») : elle est arrêtée, et une autre part de zéro."""
    global _proc
    f = _fournisseur(fournisseur)
    with _verrou:
        vivant = _proc is not None and _proc.poll() is None
        if vivant and not nouvelle:
            return dict(_etat)
        ancien, ancienne = (_proc, _etat.get("tentative")) if vivant else (None, None)
        tentative = secrets.token_hex(4)
        _etat.clear()
        _etat.update(etat="preparation", tentative=tentative, fournisseur=f.id, nom=f.nom,
                     mode=f.connexion_mode, pty=f.pty)
        _proc = popen(commande(f.id), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                      stderr=subprocess.STDOUT, env=dict(os.environ), cwd=os.path.expanduser("~"),
                      **hote.options_groupe())      # son propre groupe : Annuler arrête aussi le moteur
        proc = _proc
    if ancien is not None:
        _noter(ancienne, f.id, "remplacée par la tentative %s" % tentative)
        hote.terminer_groupe(ancien)
    _noter(tentative, f.id, "début (Piston %s, mode %s)" % (_version_piston(), f.connexion_mode))
    threading.Thread(target=_lire, args=(proc, tentative, list(f.invites)), daemon=True).start()
    return etat()


def nettoyer(texte):
    """Le texte affiché, sans les codes de terminal (couleurs, curseur)."""
    return ANSI.sub("", texte or "").replace("\r", "\n")


def adresse_complete(texte):
    """La première adresse du texte, si elle est entière : suivie d'au moins un caractère qui n'en fait
    pas partie. Une adresse qui va jusqu'au bout de ce qui a été lu peut être coupée entre deux
    lectures : on attend la suite plutôt que de montrer un lien tronqué (et un code qui serait refusé)."""
    m = ADRESSE.search(texte)
    if not m or m.end() >= len(texte):
        return None, None
    return m.group(0).rstrip(".,;)"), m


def _lire(proc, tentative, invites=()):
    vu, invites, lectures, version = "", list(invites), 0, False
    while True:
        morceau = proc.stdout.read1(4096) if hasattr(proc.stdout, "read1") else proc.stdout.read(4096)
        if not morceau:
            break
        lectures += 1
        vu += morceau.decode("utf-8", "replace") if isinstance(morceau, bytes) else morceau
        propre = nettoyer(vu)
        for invite in list(invites):     # un menu du moteur, auquel l'application répond seule
            if invite[0] in propre:
                invites.remove(invite)
                try:
                    proc.stdin.write(invite[1].encode())
                    proc.stdin.flush()
                except (OSError, ValueError):
                    pass
        e = etat()
        if not _active(e, tentative):
            continue                     # annulée ou remplacée : plus rien à montrer
        if not version:
            v = VERSION_CLI.search(propre)
            if v and "\n" in propre[v.start():]:
                version = True
                _noter(tentative, e.get("fournisseur"), "version du moteur : %s" % (v.group(1).strip()[:80] or "inconnue"))
        if e.get("etat") != "preparation":
            continue
        url, m = adresse_complete(propre)
        if not url:
            continue
        if e.get("mode") == "appareil":
            c = CODE_APPAREIL.search(propre[m.end():]) or CODE_APPAREIL.search(propre)
            if c and _poser_si(tentative, etat="attente_appareil", url=url, code=c.group(0)):
                _noter(tentative, e.get("fournisseur"), "attente_appareil (%s, %d lectures)" % (decrire_adresse(url), lectures))
        elif _poser_si(tentative, etat="attente_code", url=url):
            _noter(tentative, e.get("fournisseur"), "attente_code (%s, %d lectures)" % (decrire_adresse(url), lectures))
    code = proc.wait()
    e = etat()
    fid = e.get("fournisseur")
    if not _active(e, tentative):        # annulée ou remplacée : sa fin ne regarde plus personne
        _noter(tentative, None, "processus terminé après annulation ou remplacement (statut %s)" % code)
        return
    avant = e.get("etat")
    if code == 0:
        if _poser_si(tentative, etat="connecte", url=None, code=None):
            _noter(tentative, fid, "connecte")
            _reconnecte(fid)
            _choisir(fid)
        return
    if avant == "echec":                 # déjà dit (le code n'a pas pu être transmis)
        _journaliser(tentative, fid, code, vu, e.get("cause"))
        return
    nom = e.get("nom") or fid
    dernier = [l for l in nettoyer(vu).strip().splitlines()
               if l.strip() and "http" not in l and not VERSION_CLI.match(l)][-1:] or ["sans message"]
    detail = dernier[0].strip()[:200]
    if avant == "verification":          # le code est arrivé au moteur, qui s'est arrêté sans se connecter
        cause = "code_refuse"
        detail = INVITE.sub("", detail)   # sa réponse suit l'invite, sur la même ligne
        message = ("%s a refusé ce code. Clique « Réessayer », ouvre la nouvelle page de connexion avec le "
                   "bouton de cette fenêtre, puis colle le code du nouvel onglet : le code d'un ancien onglet "
                   "ne marche plus." % nom)
    else:                                # arrêté avant d'avoir reçu un code
        cause, message = "arret", detail
        if "Input/output error" in detail:     # disque du Mac plein : la VM ne peut plus écrire
            from . import vm
            message = vm.disque_plein() or detail
    _journaliser(tentative, fid, code, vu, cause)
    _poser_si(tentative, etat="echec", url=None, code=None, cause=cause, message=message,
              detail=detail if cause == "code_refuse" else "")


# --- Diagnostic : logs/connexion.log ------------------------------------------------------

def _version_piston():
    try:
        from .signalement import version_application
        return version_application()
    except Exception:
        return "?"


# Les noms de paramètres OAuth qu'on peut écrire dans le journal. Tout autre « nom » est seulement compté :
# un morceau de valeur (un « & » non échappé, une adresse recollée de travers) passerait sinon pour un nom.
PARAMETRES_CONNUS = frozenset({
    "client_id", "code", "code_challenge", "code_challenge_method", "redirect_uri", "response_type",
    "scope", "state", "prompt", "login_hint", "audience", "access_type", "nonce", "user_code",
})


def decrire_adresse(url):
    """L'adresse sans ses valeurs : hôte, longueur, noms des paramètres connus, nombre des autres. Assez
    pour voir qu'elle est tronquée (paramètre `state` absent, longueur courte), rien qui permette de s'en
    servir : un nom inconnu n'est jamais écrit."""
    try:
        u = urlsplit(url)
        noms = set(parse_qs(u.query, keep_blank_values=True))
    except ValueError:
        return "adresse illisible"
    connus = sorted(noms & PARAMETRES_CONNUS)
    autres = len(noms - PARAMETRES_CONNUS)
    texte = ", ".join(connus) or "aucun"
    if autres:
        texte += " + %d autre%s" % (autres, "s" if autres > 1 else "")
    return "adresse %s, %d caractères, paramètres : %s" % (u.hostname or "?", len(url), texte)


def decrire_code(code, url):
    """La forme du code collé, jamais sa valeur : longueur et, quand le code porte l'état de la
    connexion (`…#état`, comme celui de Claude), s'il correspond à l'adresse de cette tentative. Un
    état différent : un code venu d'un autre onglet, d'une autre tentative."""
    forme = "%d caractères" % len(code)
    if "#" not in code:
        return forme + ", sans « # »"
    try:
        attendu = (parse_qs(urlsplit(url or "").query).get("state") or [None])[0]
    except ValueError:
        attendu = None
    if not attendu:
        return forme + ", avec « # », état de l'adresse inconnu"
    recu = code.rsplit("#", 1)[1]
    return forme + (", état identique à celui de l'adresse" if secrets.compare_digest(recu, attendu)
                    else ", état différent de celui de l'adresse (code d'une autre tentative ?)")


def _ecrire(texte):
    import datetime as dt
    from . import config
    try:
        journal = config.DATA / "logs" / "connexion.log"
        journal.parent.mkdir(parents=True, exist_ok=True)
        with open(journal, "a", encoding="utf-8") as fh:
            fh.write("%s · %s\n" % (dt.datetime.now().isoformat(timespec="seconds"), texte))
    except OSError:
        pass


def _noter(tentative, fournisseur, texte):
    """Une étape de la tentative, sur une ligne : jamais un code, un jeton ni une adresse entière."""
    _ecrire("tentative %s · %s · %s" % (tentative or "?", fournisseur or "?", texte))


def _journaliser(tentative, fournisseur, code, sortie, cause=None):
    """Une connexion ratée, telle que la VM l'a affichée : l'écran n'en montre que la dernière ligne.
    Les adresses (qui portent l'état de la connexion) sont retirées, et ce qui ressemble à un code ou un
    jeton est masqué (un pseudo-terminal renvoie le code tapé)."""
    texte = SECRET.sub("[masqué]", ADRESSE.sub("[adresse]", nettoyer(sortie))).strip()
    _ecrire("tentative %s · %s · échec (%s, statut %s)\n%s\n" % (tentative or "?", fournisseur or "?",
                                                                 cause or "?", code, texte[-4000:]))


def _reconnecte(fid):
    """Une session expirée (reconnexion.py) n'est plus à refaire : le bandeau s'en va."""
    try:
        from . import reconnexion
        reconnexion.effacer(fid)
    except Exception:
        pass


def _choisir(fid):
    """Le moteur qui vient de se connecter devient celui de l'application."""
    if not fid:
        return
    try:
        from . import profil
        profil.poser_fournisseur(fid)
    except Exception:
        pass


def envoyer_code(code, tentative=None):
    """Transmet le code collé au processus de la tentative en cours (de `tentative` si elle est donnée).
    Faux si rien n'attend ce code ou s'il n'a pas pu être écrit : le code n'est jamais renvoyé seul."""
    code = (code or "").strip()
    with _verrou:
        proc = _proc
        if not code or proc is None or proc.poll() is not None or _etat.get("etat") != "attente_code":
            return False
        if tentative and tentative != _etat.get("tentative"):
            return False
        tid, fid, url, nom = _etat.get("tentative"), _etat.get("fournisseur"), _etat.get("url"), _etat.get("nom")
        pty = bool(_etat.get("pty"))
        _etat["etat"] = "verification"
    forme = decrire_code(code, url)
    # « \r » : un moteur qui lit le code dans un pseudo-terminal (Antigravity), où Entrée est un retour chariot.
    try:
        proc.stdin.write((code + ("\r" if pty else "\n")).encode())
        proc.stdin.flush()
    except (OSError, ValueError) as e:
        _noter(tid, fid, "code non transmis (%s ; %s)" % (type(e).__name__, forme))
        _poser_si(tid, etat="echec", url=None, cause="transmission", detail="",
                  message="Le code n'a pas pu être transmis : la connexion de %s s'est arrêtée entre-temps. "
                          "Clique « Réessayer » pour en ouvrir une nouvelle." % (nom or fid))
        return False
    _noter(tid, fid, "code transmis (%s)" % forme)
    return True


def annuler(tentative=None):
    """Arrête la connexion en cours (seulement si c'est `tentative`, quand elle est donnée : une
    annulation tardive ne coupe pas l'essai suivant). Vrai si quelque chose a été annulé."""
    global _proc
    with _verrou:
        actuelle = _etat.get("tentative")
        if tentative and actuelle and tentative != actuelle:
            return False
        proc, fid = _proc, _etat.get("fournisseur")
        _proc = None
        _etat.clear()
        _etat.update(etat="annulee", tentative=actuelle)
    if actuelle:
        _noter(actuelle, fid, "annulee")
    if proc is not None and proc.poll() is None:
        hote.terminer_groupe(proc)                 # jobsearch connexion et la connexion qu'il a lancée
    return True
