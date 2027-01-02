"""Session d'IA expirée : l'abonnement ne sert plus tant que la personne ne s'est pas reconnectée.

`claude auth status` (et ses équivalents) lit seulement les identifiants enregistrés dans la machine
virtuelle : il dit « connecté » même quand le fournisseur refuse la session (jeton expiré ou révoqué,
mot de passe changé, déconnexion depuis un autre appareil). On ne le sait qu'à l'appel suivant, quand
le moteur répond « not logged in », « OAuth token has expired »… (`moteur.SessionExpiree`).

Le Mac le note ici, dans `reconnexion.json` du dossier de données (le passage du matin et le tableau de
bord ne sont pas toujours le même processus) :
- l'état de l'IA (`web/app.py`, `etat_ia`) passe à « session expirée » : un bandeau sur chaque page et
  la modale de connexion, qui ouvre la page du fournisseur dans le navigateur ;
- la première fois, une notification avec un bouton qui ouvre l'application sur cette modale ;
- la marque s'en va à la reconnexion (`connexion_ia`), à la déconnexion, ou dès qu'un appel au moteur
  réussit à nouveau (reconnecté autrement).
Rien d'autre n'est gardé : ni message du moteur, ni jeton, seulement le fournisseur et l'heure.
"""

import datetime as dt
import json
import threading

from . import config

FICHIER = None          # None : config.DATA / "reconnexion.json" (un dossier de test dans les tests)
_verrou = threading.Lock()


def _fichier():
    return FICHIER or (config.DATA / "reconnexion.json")


def _lire():
    try:
        d = json.loads(_fichier().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in d.items() if isinstance(k, str) and isinstance(v, dict)} if isinstance(d, dict) else {}


def _ecrire(d):
    f = _fichier()
    try:
        if not d:
            f.unlink(missing_ok=True)
            return
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f.name + ".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        tmp.replace(f)
    except OSError:
        pass


def _connu(fid):
    from .moteur.fournisseurs import TOUS
    return isinstance(fid, str) and fid in TOUS


def signaler(fid):
    """Le moteur `fid` a refusé la session. Vrai si c'est nouveau (la personne est alors prévenue)."""
    if not _connu(fid):
        return False
    with _verrou:
        d = _lire()
        if fid in d:
            return False
        d[fid] = {"depuis": dt.datetime.now().isoformat(timespec="seconds")}
        _ecrire(d)
    _prevenir(fid)
    return True


def effacer(fid=None):
    """La session de `fid` (de tous si None) est de nouveau bonne, ou n'est plus à refaire."""
    with _verrou:
        d = _lire()
        if not d or (fid is not None and fid not in d):
            return
        _ecrire({} if fid is None else {k: v for k, v in d.items() if k != fid})


def requise(fid):
    """{"depuis": …} si la session de `fid` est à refaire, sinon None."""
    return _lire().get(fid) if _connu(fid) else None


def message(nom):
    return ("Ta session %s a expiré : l'application ne peut plus utiliser ton abonnement. "
            "Reconnecte-toi dans ton navigateur" % nom)


def appliquer(fid, etat):
    """L'état d'un moteur (`etat_ia`), corrigé si sa session est à refaire alors qu'il se dit connecté."""
    marque = requise(fid)
    if not marque or not etat.get("connecte"):
        return etat
    from .moteur import fournisseurs
    return dict(etat, connecte=False, session_expiree=True, session_expiree_depuis=marque.get("depuis"),
                message=message(fournisseurs.get(fid).nom))


def _prevenir(fid):
    """Une notification, même si elles sont coupées (`bouton`) : sans reconnexion, rien ne s'évalue ni ne s'écrit."""
    try:
        from . import notify
        from .moteur import fournisseurs
        nom = fournisseurs.get(fid).nom
        notify.notifier("Piston · %s à reconnecter" % nom,
                        "Ta session %s a expiré : les annonces ne sont plus notées et les dossiers ne s'écrivent "
                        "plus. Reconnecte-toi dans l'application." % nom,
                        urgent=True, lien="/?connexion=%s" % fid, bouton="Me reconnecter")
    except Exception:
        pass
