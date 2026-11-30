"""Comptes créés ou enregistrés sur les plateformes de recrutement.

Les métadonnées non secrètes (hôte du portail, nom lisible, adresse e-mail, date de création et de
dernière connexion, annonce d'origine) vivent dans `jobsearch.db` (`comptes_plateformes`).
Les mots de passe ne vivent que dans le trousseau macOS (`security -i` sur l'entrée standard,
comme `cles.py`), jamais dans la base, le profil, un journal ou les arguments d'une commande.

Chaque portail employeur garde son propre hôte (`entreprise.wd3.myworkdayjobs.com` est distinct
d'un autre employeur sur Workday) : seules les adresses publiques `http(s)` sont admises.
"""

import ipaddress
import re
import secrets
import string
from urllib.parse import urlparse

from . import cles
from .db import maintenant

SCHEMA = """
CREATE TABLE IF NOT EXISTS comptes_plateformes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  hote TEXT NOT NULL UNIQUE,
  nom TEXT NOT NULL DEFAULT '',
  url TEXT NOT NULL DEFAULT '',
  identifiant TEXT NOT NULL,
  annonce TEXT,
  cree_le TEXT NOT NULL,
  maj_le TEXT NOT NULL,
  derniere_connexion_le TEXT
);
"""

COMPTE_TROUSSEAU = "jobsearch"
PREFIXE_TROUSSEAU = "jobsearch-portail-"
_HOTE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$")
_SYMBOLES = "!@#$%&*-_=+?"

# Mots de passe proposés aux sessions en cours (en mémoire côté Mac uniquement, jamais en base).
_ATTENTE = {}


class CompteRefuse(Exception):
    pass


def _schema(reg):
    if getattr(reg, "_schema_comptes", False):
        return
    reg.cx.executescript(SCHEMA)
    reg._schema_comptes = True


def hote_depuis(url_ou_hote):
    """L'hôte normalisé d'un portail (`www.` retiré, sous-domaines employeur conservés)."""
    brut = (url_ou_hote or "").strip()
    if not brut:
        raise CompteRefuse("adresse du portail manquante")
    if "://" in brut:
        u = urlparse(brut)
        if u.scheme.lower() not in ("http", "https") or not u.hostname:
            raise CompteRefuse("adresse invalide : http ou https attendu")
        h = u.hostname.rstrip(".").lower()
    else:
        if "/" in brut or ":" in brut or " " in brut:
            u = urlparse("https://" + brut)
            h = (u.hostname or "").rstrip(".").lower()
        else:
            h = brut.rstrip(".").lower()
    if h.startswith("www.") and "." in h[4:]:
        h = h[4:]
    if h == "localhost" or h.endswith((".localhost", ".local", ".internal")):
        raise CompteRefuse("adresse locale refusée : %s" % h)
    try:
        ip = ipaddress.ip_address(h)
    except ValueError:
        ip = None
    if ip is not None:
        raise CompteRefuse("nom de domaine attendu (pas une adresse IP)")
    if not _HOTE.fullmatch(h) or len(h) > 180:
        raise CompteRefuse("nom de domaine invalide : %s" % (h or brut)[:80])
    return h


def url_propre(url_ou_hote):
    """Une adresse https://… propre pour ouvrir le portail."""
    brut = (url_ou_hote or "").strip()
    h = hote_depuis(brut)
    if "://" in brut:
        u = urlparse(brut)
        if u.scheme.lower() in ("http", "https"):
            return brut
    return "https://%s/" % h


def nom_plateforme(url_ou_hote, entreprise=""):
    """Nom lisible du portail : « Workday · Exemple SA », « jobup », ou le domaine."""
    from .preremplissage import canal_depuis
    h = hote_depuis(url_ou_hote)
    canal = canal_depuis("https://" + h)
    ent = (entreprise or "").strip()
    if canal.startswith("portail "):
        return "%s (%s)" % (ent, h) if ent and ent != "?" else h
    if ent and ent != "?" and canal.lower() not in ("jobup", "jobs.ch", "job-room"):
        return "%s · %s" % (canal, ent)
    return canal


def service_trousseau(hote):
    return PREFIXE_TROUSSEAU + hote_depuis(hote)


def verifier_mot_de_passe(mdp):
    mdp = str(mdp or "")
    if len(mdp) < 6 or len(mdp) > 200:
        raise CompteRefuse("le mot de passe doit compter entre 6 et 200 caractères")
    if any(c in mdp for c in ('"', "\\", "\n", "\r", "\x00")) or any(ord(c) < 32 for c in mdp):
        raise CompteRefuse("caractères non supportés dans le mot de passe (guillemets ou contrôle)")
    return mdp


def generer_mot_de_passe(longueur=20):
    """Mot de passe fort compatible avec les portails RH : majuscules, minuscules, chiffres et symboles."""
    longueur = max(16, int(longueur))
    rng = secrets.SystemRandom()
    requis = [
        rng.choice(string.ascii_uppercase), rng.choice(string.ascii_uppercase),
        rng.choice(string.ascii_lowercase), rng.choice(string.ascii_lowercase),
        rng.choice(string.digits), rng.choice(string.digits),
        rng.choice(_SYMBOLES), rng.choice(_SYMBOLES),
    ]
    alphabet = string.ascii_letters + string.digits + _SYMBOLES
    reste = [rng.choice(alphabet) for _ in range(longueur - len(requis))]
    tous = requis + reste
    rng.shuffle(tous)
    return "".join(tous)


def _run(*a, **k):
    return cles._run(*a, **k)


def lire_mot_de_passe(url_ou_hote, executer=None):
    """Lit le mot de passe du portail dans le trousseau macOS, ou None."""
    srv = service_trousseau(url_ou_hote)
    r = (executer or _run)(["security", "find-generic-password", "-s", srv, "-w"],
                           capture_output=True, text=True)
    if r.returncode != 0:
        return None
    val = r.stdout.rstrip("\r\n")
    return val or None


def _ecrire_mot_de_passe(hote, mdp, executer=None):
    mdp = verifier_mot_de_passe(mdp)
    srv = service_trousseau(hote)
    cles._retirer_toutes(srv, executer)
    r = (executer or _run)(
        ["security", "-i"],
        input='add-generic-password -U -a %s -s %s -w "%s"\n' % (COMPTE_TROUSSEAU, srv, mdp),
        capture_output=True, text=True,
    )
    if r.returncode != 0 or lire_mot_de_passe(hote, executer) != mdp:
        raise CompteRefuse("le trousseau macOS a refusé d'enregistrer le mot de passe")


def _retirer_mot_de_passe(hote, executer=None):
    cles._retirer_toutes(service_trousseau(hote), executer)


def lister(reg, avec_etat_trousseau=False, executer=None):
    """Les comptes enregistrés, du plus récemment utilisé ou modifié au plus ancien (sans mot de passe)."""
    _schema(reg)
    lignes = [dict(r) for r in reg.cx.execute(
        "SELECT * FROM comptes_plateformes ORDER BY COALESCE(derniere_connexion_le, maj_le) DESC, id DESC"
    )]
    if avec_etat_trousseau:
        for c in lignes:
            c["mot_de_passe_present"] = bool(lire_mot_de_passe(c["hote"], executer))
    return lignes


def lire(reg, ident):
    _schema(reg)
    r = reg.cx.execute("SELECT * FROM comptes_plateformes WHERE id=?", (int(ident),)).fetchone()
    return dict(r) if r else None


def chercher(reg, url_ou_hote):
    """Le compte enregistré pour l'hôte de cette adresse, ou None."""
    _schema(reg)
    try:
        h = hote_depuis(url_ou_hote)
    except CompteRefuse:
        return None
    r = reg.cx.execute("SELECT * FROM comptes_plateformes WHERE hote=?", (h,)).fetchone()
    return dict(r) if r else None


def enregistrer(reg, url_ou_hote, identifiant, mot_de_passe=None, nom="", annonce=None,
                connecte=False, executer=None):
    """Crée ou met à jour le compte sur `url_ou_hote` et range son mot de passe au trousseau."""
    _schema(reg)
    h = hote_depuis(url_ou_hote)
    identifiant = (identifiant or "").strip()
    if not identifiant or len(identifiant) > 200 or any(ord(c) < 32 for c in identifiant):
        raise CompteRefuse("identifiant (adresse e-mail) manquant ou invalide")
    existant = chercher(reg, h)
    mdp = (mot_de_passe or "").strip() if mot_de_passe is not None else ""
    if not mdp and not existant:
        mdp = generer_mot_de_passe()
    if mdp:
        _ecrire_mot_de_passe(h, mdp, executer)
    elif existant and not lire_mot_de_passe(h, executer):
        raise CompteRefuse("indique le mot de passe pour ce compte")
    url_ = url_propre(url_ou_hote) if "://" in (url_ou_hote or "") or not existant else (existant["url"] or url_propre(h))
    nom_ = (nom or "").strip() or (existant["nom"] if existant and existant.get("nom") else nom_plateforme(h))
    now = maintenant()
    conn = now if connecte else (existant["derniere_connexion_le"] if existant else None)
    ann = annonce if annonce is not None else (existant["annonce"] if existant else None)
    reg.cx.execute(
        "INSERT INTO comptes_plateformes (hote, nom, url, identifiant, annonce, cree_le, maj_le, derniere_connexion_le) "
        "VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(hote) DO UPDATE SET "
        "nom=excluded.nom, url=excluded.url, identifiant=excluded.identifiant, "
        "annonce=COALESCE(excluded.annonce, comptes_plateformes.annonce), "
        "maj_le=excluded.maj_le, derniere_connexion_le=COALESCE(excluded.derniere_connexion_le, comptes_plateformes.derniere_connexion_le)",
        (h, nom_[:160], url_[:500], identifiant, ann, existant["cree_le"] if existant else now, now, conn),
    )
    reg.commit()
    return chercher(reg, h)


def noter_connexion(reg, url_ou_hote):
    """Note la date de dernière connexion à ce portail."""
    _schema(reg)
    c = chercher(reg, url_ou_hote)
    if not c:
        return None
    now = maintenant()
    reg.cx.execute("UPDATE comptes_plateformes SET derniere_connexion_le=?, maj_le=? WHERE id=?",
                   (now, now, c["id"]))
    reg.commit()
    return chercher(reg, c["hote"])


def retirer(reg, ident, executer=None):
    """Supprime le compte de la base et son mot de passe du trousseau macOS."""
    _schema(reg)
    c = lire(reg, ident) if str(ident).isdigit() else chercher(reg, str(ident))
    if not c:
        raise CompteRefuse("compte introuvable")
    _retirer_mot_de_passe(c["hote"], executer)
    reg.cx.execute("DELETE FROM comptes_plateformes WHERE id=?", (c["id"],))
    reg.commit()
    return c


def preparer_pour_tache(reg, tache, url, email_defaut="", entreprise="", annonce=None, executer=None):
    """Prépare ce qu'une session de postulation peut utiliser pour se connecter ou créer un compte :
    le compte existant de ce portail s'il est au trousseau, ainsi qu'un identifiant et un mot de passe
    fort prêts au cas où le portail (ou le portail vers lequel l'annonce redirige) demande de créer un compte."""
    _schema(reg)
    propose = generer_mot_de_passe()
    ident_defaut = (email_defaut or "").strip()
    existant = None
    hote_initial = ""
    try:
        hote_initial = hote_depuis(url)
    except CompteRefuse:
        pass
    if hote_initial:
        c = chercher(reg, hote_initial)
        if c:
            mdp = lire_mot_de_passe(c["hote"], executer)
            if mdp:
                existant = {"hote": c["hote"], "nom": c["nom"], "url": c["url"] or url,
                            "identifiant": c["identifiant"], "mot_de_passe": mdp}
    # Si l'annonce vient d'un agrégateur (jobup…) et redirige vers le portail de l'employeur où un compte
    # a déjà été créé pour cette même entreprise, on joint aussi ce compte potentiel.
    autres = []
    ent_norm = (entreprise or "").strip().lower()
    if ent_norm and ent_norm != "?":
        for c in lister(reg):
            if existant and c["hote"] == existant["hote"]:
                continue
            if ent_norm in c["nom"].lower() or any(m in c["hote"] for m in re.findall(r"[a-z0-9]{4,}", ent_norm)):
                mdp = lire_mot_de_passe(c["hote"], executer)
                if mdp:
                    autres.append({"hote": c["hote"], "nom": c["nom"], "url": c["url"],
                                   "identifiant": c["identifiant"], "mot_de_passe": mdp})
                if len(autres) >= 3:
                    break
    info = {
        "compte_existant": existant,
        "autres_comptes_employeur": autres,
        "creation_si_necessaire": {
            "identifiant": ident_defaut,
            "mot_de_passe": propose,
        } if ident_defaut else None,
    }
    _ATTENTE[int(tache)] = {
        "hote_initial": hote_initial,
        "url_initiale": url,
        "entreprise": entreprise or "",
        "annonce": annonce,
        "identifiant_defaut": ident_defaut,
        "mot_de_passe_propose": propose,
        "comptes_fournis": {c["hote"]: c for c in ([existant] if existant else []) + autres},
    }
    return info


def oublier_tache(tache):
    _ATTENTE.pop(int(tache), None)


def appliquer_evenement_tache(reg, tache, evenement, executer=None):
    """Applique côté Mac un événement `{"type": "compte", "action": "cree"|"connecte", "url": …, "identifiant": …}`
    noté par la session dans la VM. Le mot de passe enregistré vient de ce que le Mac avait préparé."""
    att = _ATTENTE.get(int(tache)) or {}
    action = evenement.get("action")
    cible = (evenement.get("url") or "").strip() or att.get("url_initiale") or att.get("hote_initial") or ""
    if not cible:
        return None
    try:
        h = hote_depuis(cible)
    except CompteRefuse:
        return None
    if action == "connecte":
        return noter_connexion(reg, h)
    if action == "cree":
        ident = (evenement.get("identifiant") or "").strip() or att.get("identifiant_defaut") or ""
        mdp = att.get("mot_de_passe_propose") or ""
        if not ident or not mdp:
            return None
        nom = nom_plateforme(cible, att.get("entreprise") or "")
        return enregistrer(reg, cible if "://" in cible else h, ident, mot_de_passe=mdp,
                           nom=nom, annonce=att.get("annonce"), connecte=True, executer=executer)
    return None
