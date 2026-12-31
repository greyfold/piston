"""Les connecteurs MCP : catalogue, activation, test.

Chaque connecteur a un rôle (courrier, source, navigateur) et un lieu :
- « mac » : il est lu depuis l'ordinateur, sans l'IA (iCloud Mail par IMAP, Outlook par COM) ;
- « vm » : le Chrome de la machine virtuelle, piloté par chrome-devtools-mcp, jamais celui de l'ordinateur ;
- « compte » : un connecteur du compte Claude de l'utilisateur (claude.ai), joint
  par une session Claude Code ; il suit la connexion jusque dans la machine
  virtuelle.

Une tâche ne reçoit que les outils de lecture du connecteur qu'elle utilise :
`outils(nom)` les donne, préfixés comme Claude Code les nomme. Rien n'est jamais
envoyé, déplacé ni effacé par un connecteur.

Un connecteur de rôle « source » (Indeed) est une source d'annonces : il se règle sur sa
page de source (/sources/<id>), pas sur la page Connecteurs, qui ne montre que les autres.

L'activation vit dans le profil (`connecteurs.actifs`) ; sans profil, l'état par
défaut reprend les réglages d'avant (Chrome actif, Outlook sous Windows, Indeed selon
`indeed.actif` ; iCloud Mail s'active quand on y ajoute sa boîte, Gmail à la main).
"""

from . import hote, profil
from .config import reglages

CATALOGUE = {
    "icloud": {
        "nom": "iCloud Mail", "role": "courrier", "lieu": "mac",
        "usage": "Réponses des employeurs (refus, entretiens) et alertes d'emploi, lues dans ta boîte iCloud, "
                 "en lecture seule.",
        "activer": "Ajouter ta boîte iCloud ci-dessous : ton adresse et un mot de passe pour app, créé sur "
                   "account.apple.com (Connexion et sécurité › Mots de passe pour app).",
    },
    "outlook": {
        "nom": "Outlook", "role": "courrier", "lieu": "mac", "systemes": ["windows"],
        "usage": "Réponses des employeurs (refus, entretiens), lues dans Outlook sur ce PC, en lecture seule.",
        "activer": "Outlook classique, configuré avec ton compte (le nouvel Outlook ne laisse pas les autres "
                   "applications lire le courrier : utilise alors Gmail).",
    },
    "gmail": {
        "nom": "Gmail", "role": "courrier", "lieu": "compte", "prefixe": "mcp__claude_ai_Gmail",
        "outils": ["search_threads", "get_thread"],
        "usage": "Les mêmes réponses, lues dans Gmail par le connecteur de ton compte Claude.",
        "activer": "Sur claude.ai › Réglages › Connecteurs : activer Gmail avec ton compte Google.",
    },
    "indeed": {
        "nom": "Indeed", "role": "source", "lieu": "compte", "prefixe": "mcp__claude_ai_Indeed",
        "outils": ["search_jobs", "get_job_details"],
        "usage": "Recherches Indeed du passage du matin (le site refuse les scripts).",
        "activer": "Sur claude.ai › Réglages › Connecteurs : activer Indeed, avec le compte Claude connecté à l'application.",
    },
    "chrome": {
        "nom": "Chrome", "role": "navigateur", "lieu": "vm",
        "usage": "Formulaires des employeurs préremplis sans envoi, preuves Job-Room.",
        "activer": "Rien à installer " + hote.libelle("sur") + " : Chrome tourne dans la machine virtuelle, avec son serveur MCP. Tu te connectes toi-même aux sites dans sa fenêtre.",
    },
}

ROLES = {"courrier": "Courrier", "navigateur": "Navigateur"}     # ceux de la page Connecteurs (pas les sources)
LIEUX = {"mac": hote.libelle("sur"), "vm": "machine virtuelle", "compte": "compte Claude"}


def _systeme():
    """Le système de l'ordinateur (hote.SYSTEME) ; les tests le fixent à celui de leur installation d'exemple."""
    return hote.SYSTEME


def courrier_local():
    """Le connecteur du courrier propre au système : Outlook sous Windows ; aucun ailleurs (iCloud Mail marche partout)."""
    return {"windows": "outlook"}.get(_systeme())


def disponible(nom):
    """Le connecteur existe sur ce système (Outlook sous Windows ; les autres partout)."""
    s = _systeme()
    return s in CATALOGUE[nom].get("systemes", [s])


def _defauts():
    out = {"chrome"} | ({courrier_local()} if courrier_local() else set())
    if (reglages().get("indeed") or {}).get("actif"):
        out.add("indeed")
    return out


def actifs(p=None):
    p = profil.charger() if p is None else p
    liste = profil.lire(p, "connecteurs.actifs")
    return set(liste) if isinstance(liste, list) else _defauts()


def actif(nom, p=None):
    return nom in actifs(p)


def activer(nom, oui=True):
    if nom not in CATALOGUE:
        raise KeyError("connecteur inconnu : %s" % nom)
    p = dict(profil.charger())
    a = actifs(p)
    (a.add if oui else a.discard)(nom)
    p.setdefault("connecteurs", {})
    p["connecteurs"] = dict(p["connecteurs"], actifs=sorted(a))
    profil.ecrire(p)
    return a


def outils(nom):
    """Les outils de lecture du connecteur, tels que Claude Code les nomme."""
    c = CATALOGUE[nom]
    return ["%s__%s" % (c["prefixe"], o) for o in c.get("outils", [])]


def lien(nom):
    """Là où le connecteur se règle : sa page de source pour une source, sinon la page Connecteurs."""
    return "/sources/%s" % nom if CATALOGUE[nom]["role"] == "source" else "/connecteurs#%s" % nom


def liste(p=None):
    """Les connecteurs de la page Connecteurs : les sources d'annonces (Indeed) sont sur la page Sources."""
    a = actifs(p)
    return [dict(c, id=n, actif=n in a, role_libelle=ROLES[c["role"]], lieu_libelle=LIEUX[c["lieu"]])
            for n, c in CATALOGUE.items() if c["role"] in ROLES and disponible(n)]


# --- Test --------------------------------------------------------------------------------


def tester(nom):
    """(ok, message). Un connecteur du compte se teste en ouvrant une session Claude Code
    qui ne fait rien : son état se lit au démarrage (connecté, à réautoriser, absent)."""
    c = CATALOGUE[nom]
    if nom == "icloud":
        from . import icloud
        return icloud.tester()
    if nom == "outlook":
        from .hote import outlook
        try:
            noms = outlook.comptes()
        except outlook.OutlookImpossible as e:
            return False, str(e)
        return True, "Outlook répond ; comptes : %s" % (", ".join(noms) or "aucun")
    if nom == "chrome":
        # Pas de test ici : Chrome ne tourne que dans la machine virtuelle (serveur MCP
        # chrome-devtools-mcp, voir vm.py), pas d'extension dans un Chrome du Mac.
        return None, "à vérifier dans la machine virtuelle : Chrome et son serveur MCP doivent y tourner"
    from .travailleur import client as travailleur
    if travailleur.distant():
        try:
            return travailleur.Distant.depuis_reglages().connecteur(nom)
        except Exception as e:
            return False, str(e)
    return etat_connecteur(c)


def etat_connecteur(c, ouvrir=None):
    """État d'un connecteur claude.ai, lu dans le message d'initialisation d'une session."""
    from .moteur import LancementImpossible
    try:
        s = (ouvrir or _session_vide)(c)
    except LancementImpossible as e:
        return False, str(e)
    try:
        s.tour("Réponds seulement « ok ».", 120)
    except Exception as e:
        return False, "session Claude en échec : %s" % e
    finally:
        s.fermer()
    etat = next((v for k, v in (s.serveurs or {}).items() if c["nom"].lower() in (k or "").lower()), None)
    if etat == "connected":
        return True, "%s connecté au compte Claude" % c["nom"]
    if etat == "needs-auth":
        return False, "%s est à réautoriser sur claude.ai (Réglages, Connecteurs)" % c["nom"]
    if etat:
        return False, "%s : %s" % (c["nom"], etat)
    return False, "%s absent du compte Claude : %s" % (c["nom"], c["activer"])


def _session_vide(c):
    from .moteur import environnement_connecteurs, executable
    from .moteur.session import SessionClaude
    return SessionClaude([executable(), "-p", "--input-format", "stream-json", "--output-format", "stream-json",
                          "--verbose", "--no-session-persistence", "--tools", "", "--model", "haiku",
                          "--permission-mode", "dontAsk"], env=environnement_connecteurs())


# --- À configurer ------------------------------------------------------------------------

A_CONFIGURER = "à configurer"


def a_configurer(reg):
    """Les connecteurs actifs que le dernier passage n'a pas pu utiliser faute d'un réglage
    que seule la personne peut faire (Indeed pas activé sur claude.ai, par exemple)."""
    a = actifs()
    return [dict(id=r["id"], nom=CATALOGUE[r["id"]]["nom"], message=r["remarques"] or "",
                 activer=CATALOGUE[r["id"]]["activer"], le=r["dernier_test_le"], lien=lien(r["id"]))
            for r in reg.cx.execute("SELECT id, remarques, dernier_test_le FROM sources WHERE etat=? ORDER BY id",
                                    (A_CONFIGURER,))
            if r["id"] in CATALOGUE and r["id"] in a]


def noter_test(reg, nom, ok):
    """Un test réussi (page Connecteurs, ou page de la source) lève l'état « à configurer » sans attendre le passage."""
    if ok:
        reg.cx.execute("UPDATE sources SET etat='en service', dernier_test_ok=1, remarques=NULL "
                       "WHERE id=? AND etat=?", (nom, A_CONFIGURER))
        reg.commit()
