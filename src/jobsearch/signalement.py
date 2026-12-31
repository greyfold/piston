"""Signalements : d'où qu'elle soit dans l'application, la personne signale une erreur, propose une amélioration
ou pose une question ; le signalement devient une issue du suivi public du projet, sur GitHub, sans qu'elle ait
besoin d'un compte.

Rien ne part sans elle :
1. La première fois, elle accepte que ses signalements partent au projet avec des informations techniques
   anonymisées (`consentir`, retenu dans le profil) ; elle retire cet accord sur la page Confidentialité.
2. La modale (`_signalement.html`, `signalement.js`) rassemble son texte, la page ouverte (sa route, jamais son
   adresse exacte), l'élément qu'elle a montré, les messages d'erreur affichés et ceux du navigateur.
3. `preparer` y ajoute le contexte de l'application (version, système, IA choisie, erreurs récentes du serveur
   et du dernier passage), anonymise tout et rend le titre et le texte de l'issue ; la modale les lui montre
   (« Voir ce qui part ») avant qu'elle envoie.
4. `envoyer` les remet, avec la capture, au relais du projet (`relais()`, config/settings.yaml, ici
   services/relais-signalements), qui publie l'issue avec son propre jeton GitHub. L'application n'a aucun jeton.

La capture : le navigateur redessine la page (ou l'élément montré, encadré) dans un canevas, sans jamais la
photographier telle quelle. Les textes de contenu y deviennent des barres, les champs restent vides ; seuls les
libellés de l'interface (boutons, titres, menu, messages) restent lisibles, après être passés par
`anonymiser_textes`. Le serveur la garde en mémoire (`garder_capture`) jusqu'à l'envoi.

Anonymisation (`Anonymiseur`) : les coordonnées du profil (le masque de confidentialite.py), toute adresse
e-mail, tout numéro de téléphone, AVS ou IBAN, la ville et le NPA du profil, les postes qu'elle cherche, les
employeurs, intitulés et lieux des annonces de son registre, les adresses web (réduites à leur domaine), les
chemins de fichiers (son dossier personnel devient ~) et les longues suites qui ressemblent à un jeton. Jamais
la valeur d'un champ de saisie : seul son libellé part.
"""

import copy
import datetime as dt
import os
import platform
import re
import secrets
import traceback
import base64
from collections import deque
from pathlib import Path
from urllib.parse import urlparse

import httpx

from . import confidentialite, config, profil

# L'accord, dans le profil : {"version": …, "le": aaaa-mm-jj}. Une nouvelle version de ce qui part le redemande.
ACCORD = "signalements"
VERSION_ACCORD = "2"      # 2 : envoyés au projet et publiés par son relais, sans compte GitHub

# Genre du signalement : libellé et étiquette GitHub (posée par le relais).
GENRES = {"erreur": ("Erreur", "bug"), "amelioration": ("Amélioration", "enhancement"), "question": ("Question", "question")}

# Bornes de ce qu'on accepte du navigateur : au-delà, coupé.
MAX_TITRE, MAX_DESCRIPTION, MAX_TEXTE, MAX_LISTE = 120, 4000, 300, 12
# Le texte d'une issue : GitHub en refuse au-delà de 65 536 caractères.
MAX_CORPS = 60000
# La ligne de la capture dans le texte : le relais y met l'adresse de l'image qu'il garde.
LIGNE_CAPTURE = "![Capture anonymisée](capture.png)"
# La capture : au plus tant de libellés à anonymiser, chacun coupé ; une image PNG d'au plus 8 Mo.
MAX_LIBELLES, MAX_LIBELLE, MAX_CAPTURE = 400, 160, 8 * 1024 * 1024
PNG = b"\x89PNG\r\n\x1a\n"

RELAIS = re.compile(r"^https://[A-Za-z0-9.-]+(?::\d+)?(?:/[\w.~/-]*)?$")
PAQUET = Path(__file__).resolve().parent


class SignalementRefuse(Exception):
    pass


class RelaisIndisponible(SignalementRefuse):
    """Le relais n'a pas publié le signalement (injoignable, limite atteinte, refus) : à réessayer plus tard."""


# --- Accord ------------------------------------------------------------------------------------------------


def accord(p=None):
    """L'accord en cours ({"version", "le"}) ou None."""
    a = (profil.charger() if p is None else p).get(ACCORD) or {}
    return a if isinstance(a, dict) and a.get("version") == VERSION_ACCORD else None


def consentir():
    p = copy.deepcopy(profil.charger())
    p[ACCORD] = {"version": VERSION_ACCORD, "le": dt.date.today().isoformat()}
    profil.ecrire(p)


def retirer_accord():
    p = copy.deepcopy(profil.charger())
    if p.pop(ACCORD, None) is not None:
        profil.ecrire(p)


def relais():
    """L'adresse du relais des signalements (« https://…/ », config/settings.yaml), ou None : sans lui, pas de
    signalement."""
    r = str((config.reglages().get("signalements") or {}).get("relais") or "").strip()
    return r if RELAIS.match(r) else None


# --- Erreurs du serveur : les dernières, en mémoire seulement ------------------------------------------------

_ERREURS = deque(maxlen=20)


def noter_erreur(methode, route, exc):
    """Une exception d'une requête du tableau de bord : son type, son message et les lignes du code de
    l'application qu'elle a traversées (chemins relatifs au paquet). Rien n'est écrit sur le disque."""
    lignes = []
    for f in traceback.extract_tb(exc.__traceback__):
        try:
            rel = Path(f.filename).resolve().relative_to(PAQUET).as_posix()
        except ValueError:
            continue
        lignes.append("%s:%s %s" % (rel, f.lineno, f.name))
    _ERREURS.append({"le": dt.datetime.now().isoformat(timespec="seconds"), "requete": "%s %s" % (methode, route),
                     "type": type(exc).__name__, "message": str(exc)[:MAX_TEXTE], "lignes": lignes[-5:]})


def erreurs_serveur():
    return list(_ERREURS)


def oublier_erreurs():
    _ERREURS.clear()


# --- Anonymisation -----------------------------------------------------------------------------------------

IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){3,7}(?:\s?[A-Z0-9]{1,4})?\b")
URL = re.compile(r"\b(?:https?|file)://[^\s<>()\"'`]+", re.I)
JETON = re.compile(r"(?<![\w/-])[A-Za-z0-9_\-+=]{32,}(?![\w-])")
CHEMIN_MAC = re.compile(r"/(?:Users|home)/[^/\s:]+")
CHEMIN_WIN = re.compile(r"[A-Za-z]:\\+Users\\+[^\\\s:]+", re.I)


def _alternatives(valeurs, minimum=3):
    """Un motif qui trouve l'une des valeurs, mot entier, sans tenir compte de la casse ; la plus longue d'abord."""
    vues = sorted({re.sub(r"\s+", " ", str(v)).strip() for v in valeurs if v and len(str(v).strip()) >= minimum},
                  key=len, reverse=True)
    if not vues:
        return None
    souple = lambda v: r"\s+".join(re.escape(m) for m in v.split(" "))
    return re.compile(r"(?<!\w)(?:%s)(?!\w)" % "|".join(souple(v) for v in vues), re.I)


class Anonymiseur:
    """Ce qui permettrait de reconnaître la personne ou sa recherche, remplacé par une balise."""

    def __init__(self, identite=None, registre=None, postes=None):
        if identite is None:
            identite = profil.identite()
        self.masque = confidentialite.construire(identite)
        i = identite or {}
        self.remplacements = []        # [(motif, balise)] après le masque des coordonnées
        for valeurs, balise, minimum in (([i.get("ville")], "VILLE", 2), ([i.get("npa")], "NPA", 4)):
            m = _alternatives(valeurs, minimum)
            if m:
                self.remplacements.append((m, "{%s}" % balise))
        if postes is None:
            try:
                postes = profil.intitules(profil.postes_saisis())
            except Exception:
                postes = []
        entreprises, titres, lieux = [], [], []
        if registre is not None:
            for r in registre.cx.execute("SELECT entreprise, titre, lieu FROM annonces ORDER BY rowid DESC LIMIT 3000"):
                entreprises.append(r["entreprise"])
                titres.append(r["titre"])
                lieux.append(r["lieu"])
        for valeurs, balise, minimum in ((titres, "INTITULE", 6), (postes, "POSTE", 4),
                                         (entreprises, "EMPLOYEUR", 3), (lieux, "LIEU", 3)):
            m = _alternatives(valeurs, minimum)
            if m:
                self.remplacements.append((m, "{%s}" % balise))

    def __call__(self, texte):
        if not texte:
            return ""
        t = str(texte)
        t = URL.sub(lambda m: _domaine(m.group(0)), t)
        t = CHEMIN_MAC.sub("~", t)
        t = CHEMIN_WIN.sub("%USERPROFILE%", t)
        t = IBAN.sub("{IBAN}", t)                               # avant les téléphones, qui en prendraient un bout
        t = self.masque.copie().masquer(t, contexte=True)      # coordonnées, toute adresse e-mail et tout téléphone
        for motif, balise in self.remplacements:
            t = motif.sub(balise, t)
        return JETON.sub("{JETON}", t)


def _domaine(url):
    m = re.match(r"(?i)(https?)://([^/?#\s]+)", url)
    if not m:
        return "{FICHIER}"
    hote = m.group(2).rsplit("@", 1)[-1]                       # jamais d'identifiants dans l'adresse
    if hote.split(":")[0] in ("127.0.0.1", "localhost"):
        return "(l'application)"
    return "%s://%s/…" % (m.group(1).lower(), hote.lower())


# --- Préparation --------------------------------------------------------------------------------------------


def _texte(v, maximum=MAX_TEXTE):
    v = v if isinstance(v, str) else ""
    v = "".join(c for c in v if c in "\n\t" or ord(c) >= 32)
    return v.strip()[:maximum]


def _liste(v):
    return v[:MAX_LISTE] if isinstance(v, list) else []


def _code(v):
    """Une valeur dans `…` : sans accent grave qui la fermerait."""
    return "`%s`" % (v.replace("`", "'") if v else "?")


def version_application():
    try:
        from importlib.metadata import version
        return version("jobsearch")
    except Exception:
        pass
    try:
        m = re.search(r'^version\s*=\s*"([^"]+)"', (config.RACINE / "pyproject.toml").read_text(encoding="utf-8"), re.M)
        return m.group(1) if m else "?"
    except OSError:
        return "?"


def contexte_application(registre=None, ia=None):
    """Ce que l'application sait d'elle-même : version, système, IA choisie, et ce qui a échoué au dernier passage."""
    from . import hote
    c = {"version": version_application(),
         "systeme": "%s %s (%s)" % (hote.SYSTEME, hote.version_systeme(), platform.machine() or "?"),
         "ia": ia or "", "passage": [], "vm": contexte_vm()}
    if registre is not None:
        try:
            r = registre.cx.execute("SELECT id, statut FROM runs ORDER BY id DESC LIMIT 1").fetchone()
            if r is not None:
                c["passage"] = [{"etape": e["etape"], "statut": e["statut"], "erreur": e["erreur"] or ""}
                                for e in registre.cx.execute(
                                    "SELECT etape, statut, erreur FROM run_etapes WHERE run_id=? AND (statut IN "
                                    "('echec','interrompu','tronquee') OR COALESCE(erreur, '') != '') ORDER BY id",
                                    (r["id"],))]
                c["passage_statut"] = r["statut"]
        except Exception:
            pass
    return c


def contexte_vm():
    """Le dernier démarrage de la machine virtuelle (vm.diagnostic), en mode distant seulement ; sinon None."""
    try:
        from .travailleur import client
        if not client.distant():
            return None
        from . import vm
        return vm.diagnostic()
    except Exception:
        return None


def _minutes(s):
    return "%d min" % round(s / 60) if s is not None and s >= 90 else "%d s" % (s or 0)


def lignes_vm(v, anonymiser):
    """Le démarrage de la VM dans le texte de l'issue : hyperviseur, état, étape, durées, erreur."""
    if not v:
        return []
    etat = v.get("etat") or "?"
    if v.get("etape") and etat != "prête":
        etat += " à l'étape %s (depuis %s)" % (_code(v["etape"]), _minutes(v.get("etape_s")))
    out = ["Hyperviseur : %s · %s · %s, en tout %s" % (
        _code(v.get("hyperviseur")), "premier démarrage" if v.get("premiere") else "VM existante", etat,
        _minutes(v.get("duree_s")))]
    if v.get("durees"):
        out.append("Étapes faites : " + ", ".join("%s %s" % (_code(k), _minutes(s)) for k, s in v["durees"].items()))
    if v.get("erreur"):
        out.append("Erreur : %s" % _code(anonymiser(_texte(v["erreur"]))))
    return out


def preparer(donnees, route, routes_requetes, anonymiser, contexte, erreurs=None):
    """Le signalement prêt à partir : {"titre", "corps", "etiquette"}.

    `donnees` : ce que la modale envoie (texte de la personne et ce que la page a relevé) ; `route` : la route de
    la page (« /annonce/{emp} »), jamais son adresse ; `routes_requetes` : chemin → route, pour les requêtes en
    échec ; `anonymiser` : un Anonymiseur ; `contexte` : contexte_application() ; `erreurs` : erreurs_serveur()."""
    if not isinstance(donnees, dict):
        raise SignalementRefuse("demande illisible")
    genre = donnees.get("genre") if donnees.get("genre") in GENRES else "erreur"
    titre = anonymiser(_texte(donnees.get("titre"), MAX_TITRE))
    description = anonymiser(_texte(donnees.get("description"), MAX_DESCRIPTION))
    if not titre and not description:
        raise SignalementRefuse("écris au moins un titre ou une description")
    libelle, etiquette = GENRES[genre]
    titre = titre or (description.splitlines() or [""])[0][:80]

    params = [p for p in (_texte(x, 40) for x in _liste(donnees.get("parametres"))) if re.fullmatch(r"[\w-]+", p)]
    fenetre = donnees.get("fenetre") if isinstance(donnees.get("fenetre"), dict) else {}
    taille = "%s×%s" % (_entier(fenetre.get("largeur")), _entier(fenetre.get("hauteur")))
    theme = fenetre.get("theme") if fenetre.get("theme") in ("clair", "sombre") else "?"

    contexte_l = ["- Type : %s" % libelle,
                  "- Page : %s%s" % (_code(route), " (paramètres : %s)" % ", ".join(_code(p) for p in params) if params else ""),
                  "- Version : %s · %s · IA : %s" % (contexte.get("version", "?"), contexte.get("systeme", "?"),
                                                     contexte.get("ia") or "aucune"),
                  "- Fenêtre : %s, mode %s" % (taille, theme)]
    el = donnees.get("element") if isinstance(donnees.get("element"), dict) else None
    if not el:
        contexte_l.append("- Portée : toute la page")
    if el:
        nature = " ".join(x for x in (_texte(el.get("balise"), 20), _texte(el.get("role"), 30)) if x)
        quoi = anonymiser(_texte(el.get("libelle"), 120) or _texte(el.get("texte"), 120))
        contexte_l.append("- Élément montré : %s%s%s" % (
            _code(_texte(el.get("selecteur"), 300)), " (%s)" % nature if nature else "",
            " — « %s »" % quoi.replace("\n", " ") if quoi else ""))

    affichees = [anonymiser(_texte(x)) for x in _liste(donnees.get("erreurs_page"))]
    navigateur = []
    for e in _liste(donnees.get("erreurs_navigateur")):
        if isinstance(e, dict):
            source = _texte(e.get("source"), 200)
            source = source if re.fullmatch(r"/static/[\w.-]+\.js(?::\d+)?|page|externe", source) else "externe"
            navigateur.append("%s (%s, %s)" % (_code(anonymiser(_texte(e.get("message")))), source,
                                               routes_requetes(_texte(e.get("page"), 300)) or "?"))
    requetes = []
    for q in _liste(donnees.get("requetes_echouees")):
        methode = _texte(q.get("methode"), 7) if isinstance(q, dict) else ""
        if re.fullmatch(r"[A-Z]{3,7}", methode):
            requetes.append("%s → %s" % (_code("%s %s" % (methode, routes_requetes(_texte(q.get("chemin"), 300)))),
                                         _entier(q.get("statut")) or "réseau"))
    serveur = ["%s · %s · %s%s" % (e["le"][:16].replace("T", " "), _code(e["requete"]),
                                   _code("%s: %s" % (e["type"], anonymiser(e["message"]))),
                                   " — " + ", ".join(_code(l) for l in e["lignes"]) if e["lignes"] else "")
               for e in (erreurs or [])[-8:]]
    passage = ["%s (%s)%s" % (_code(e["etape"]), e["statut"], " : " + anonymiser(_texte(e["erreur"])) if e["erreur"] else "")
               for e in contexte.get("passage") or []]

    sections = [("Messages d'erreur affichés", affichees), ("Erreurs du navigateur", navigateur),
                ("Requêtes en échec", requetes), ("Erreurs récentes du serveur", serveur),
                ("Dernier passage : étapes en échec", passage),
                ("Démarrage de la machine virtuelle", lignes_vm(contexte.get("vm"), anonymiser))]
    titre_issue = "%s : %s" % (libelle, titre)
    section_capture = ["", "### Capture", "", LIGNE_CAPTURE] if donnees.get("capture") is True else []
    out = ["### Description", "", description or "_(aucune)_"] + section_capture + ["", "### Contexte", ""] + contexte_l
    for nom, lignes in sections:
        if lignes:
            out += ["", "### " + nom, ""] + ["- " + l.replace("\n", " ") for l in lignes]
    out += ["", "---", "<sub>Envoyé depuis l'application, sans compte. Informations anonymisées par l'application."
                       "</sub>"]
    return {"titre": titre_issue, "corps": "\n".join(out)[:MAX_CORPS], "etiquette": etiquette}


def envoyer(signale, png=None, client=None):
    """Remet le signalement (`preparer`) et sa capture au relais, qui publie l'issue : {"numero", "url"}.

    Ne part que vers le relais configuré ; ni le nom de la personne ni rien qui l'identifie (l'en-tête ne dit que
    la version de l'application)."""
    adresse = relais()
    if not adresse:
        raise RelaisIndisponible("les signalements ne sont pas ouverts dans cette installation")
    charge = {"titre": signale["titre"], "corps": signale["corps"], "etiquette": signale.get("etiquette") or "",
              "version": version_application(),
              "capture": base64.b64encode(png).decode("ascii") if png else None}
    if not png:
        charge["corps"] = charge["corps"].replace("\n### Capture\n\n" + LIGNE_CAPTURE + "\n", "\n")
    http = client or _client()
    try:
        r = http.post(adresse, json=charge, headers={"X-Piston": "signalement",
                                                     "User-Agent": "Piston/%s (signalement)" % version_application()})
    except httpx.HTTPError:
        raise RelaisIndisponible("le serveur des signalements ne répond pas, réessaie plus tard") from None
    if r.status_code == 429:
        raise RelaisIndisponible("trop de signalements envoyés d'ici aujourd'hui, réessaie plus tard")
    try:
        d = r.json()
    except ValueError:
        d = {}
    url = str(d.get("url") or "") if isinstance(d, dict) else ""
    if r.status_code != 201 or not url.startswith("https://github.com/"):
        raise RelaisIndisponible("le serveur des signalements l'a refusé (%s), réessaie plus tard" % r.status_code)
    return {"numero": _entier(d.get("numero")), "url": url}


def _client():
    from . import reseau
    return reseau.externe(timeout=30)


def hote_relais():
    """Le serveur du relais (« exemple.ch »), pour le nommer dans les conditions ; vide sans relais."""
    return urlparse(relais() or "").hostname or ""


def anonymiser_textes(textes, anonymiser):
    """Les libellés lisibles d'une capture, anonymisés un à un, dans le même ordre (au plus MAX_LIBELLES ; ce qui
    n'est pas une chaîne devient vide). Le navigateur ne dessine que ce qui revient d'ici : le reste, en barres."""
    if not isinstance(textes, list):
        raise SignalementRefuse("demande illisible")
    return [anonymiser(_texte(t, MAX_LIBELLE).replace("\n", " ")) for t in textes[:MAX_LIBELLES]]


# La dernière capture, en mémoire seulement, jusqu'à l'envoi.
_CAPTURE = {}


def garder_capture(png):
    """Garde la capture (une image PNG, MAX_CAPTURE au plus) à la place de la précédente ; rend son identifiant."""
    if not isinstance(png, (bytes, bytearray)) or not png.startswith(PNG):
        raise SignalementRefuse("la capture n'est pas une image PNG")
    if len(png) > MAX_CAPTURE:
        raise SignalementRefuse("capture trop lourde")
    ident = secrets.token_hex(8)
    _CAPTURE.clear()
    _CAPTURE[ident] = bytes(png)
    return ident


def capture(ident):
    """La capture gardée sous cet identifiant, ou None."""
    return _CAPTURE.get(ident) if isinstance(ident, str) else None


def oublier_capture():
    _CAPTURE.clear()


def _entier(v):
    try:
        return max(0, min(int(v), 100000))
    except (TypeError, ValueError):
        return 0
