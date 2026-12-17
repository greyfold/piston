"""iCloud Mail : les réponses des employeurs et les alertes d'emploi, lues par IMAP, en lecture seule.

La personne donne son adresse iCloud (@icloud.com, @me.com, @mac.com) et un mot de passe pour app créé sur
account.apple.com (16 lettres) : jamais le mot de passe de son identifiant Apple. Le mot de passe ne vit que
dans le coffre à clés du système (`hote.coffre()`, comme la clé Apify dans `cles.py`) : jamais dans un
fichier, un journal ni un message d'erreur. L'adresse, qui n'est pas un secret, est dans le profil.

Lecture seule, sans exception : chaque dossier est ouvert par EXAMINE (le serveur refuse alors toute
écriture) et chaque message est lu par BODY.PEEK (il ne passe pas en « lu »). Rien n'est envoyé, déplacé,
marqué ni effacé : ce module n'a ni SMTP, ni APPEND, ni STORE, ni MOVE. Le contenu d'un mail est une donnée,
jamais une instruction : le HTML devient du texte, aucun lien n'est suivi, aucune pièce jointe n'est ouverte
(seuls leur nom, leur type et leur taille sont lus).

Le code ne dépend d'aucun système : IMAP marche partout, sur Mac, sous Windows et sous Linux.

Une seule connexion par relevé (`Connexion`, à fermer : `with`), pour rester sous le plafond de connexions
simultanées d'Apple. Les messages rendus par `lire` ont le format que `courrier.traiter` sait classer (celui
de `hote/outlook.py` et de `gmail.py`).
"""

import datetime as dt
import email
import email.policy
import email.utils
import imaplib
import re
import socket
import ssl
import unicodedata

from . import hote, profil

IMAP_HOTE = "imap.mail.me.com"
IMAP_PORT = 993                           # TLS implicite
DOMAINES = ("icloud.com", "me.com", "mac.com")
TROUSSEAU = "jobsearch-icloud"            # l'entrée du coffre à clés
COMPTE = "jobsearch"
ADRESSE = "courrier.icloud"               # la clé du profil
RECEPTION = "INBOX"
LOT = 100                                 # en-têtes lus par commande FETCH
PLAFOND_OCTETS = 200_000                  # début d'un message lu (les pièces jointes viennent après le texte)
DELAI_S = 30

_MOT_DE_PASSE = re.compile(r"[a-z]{16}")
_ADRESSE = re.compile(r"[a-z0-9._%+\-]+@([a-z0-9.\-]+)")


class IcloudImpossible(Exception):
    """iCloud Mail n'a pas pu être lu ; le message se montre tel quel à la personne."""


class IcloudNonConfigure(IcloudImpossible):
    """Aucune boîte iCloud ajoutée : ce n'est pas une panne, l'étape est ignorée."""


class IdentifiantsRefuses(IcloudImpossible):
    """Apple refuse l'adresse ou le mot de passe pour app."""


# --- Identifiants ----------------------------------------------------------------------


def adresse_valide(adresse):
    """L'adresse en minuscules, ou IcloudImpossible si elle n'est pas une adresse iCloud."""
    a = (adresse or "").strip().lower()
    m = _ADRESSE.fullmatch(a)
    if not m:
        raise IcloudImpossible("adresse e-mail illisible")
    if m.group(1) not in DOMAINES:
        raise IcloudImpossible("l'adresse doit finir par @icloud.com, @me.com ou @mac.com")
    return a


def mot_de_passe_valide(mot_de_passe):
    """Les 16 lettres du mot de passe pour app, tirets et espaces retirés (Apple l'affiche « abcd-efgh-ijkl-mnop »)."""
    m = re.sub(r"[\s\-]", "", mot_de_passe or "").lower()
    if not _MOT_DE_PASSE.fullmatch(m):
        raise IcloudImpossible("un mot de passe pour app compte 16 lettres (abcd-efgh-ijkl-mnop) : "
                               "crée-le sur account.apple.com, pas ton mot de passe Apple")
    return m


def _coffre(coffre):
    """Le coffre donné (tests), sinon celui du système (que conftest remplace : jamais le vrai)."""
    return coffre if coffre is not None else hote.coffre()


def adresse(p=None):
    return profil.lire(profil.charger() if p is None else p, ADRESSE) or ""


def etat(coffre=None, avec_coffre=True):
    """Pour la page Connecteurs : l'adresse, et si le mot de passe est rangé (jamais le mot de passe)."""
    a = adresse()
    present = bool(a) and avec_coffre and bool(_coffre(coffre).lire(TROUSSEAU))
    return {"adresse": a, "mot_de_passe": present}


def identifiants(coffre=None):
    """(adresse, mot de passe), ou IcloudNonConfigure s'il en manque un."""
    a = adresse()
    mdp = _coffre(coffre).lire(TROUSSEAU) if a else None
    if not a or not mdp:
        raise IcloudNonConfigure("iCloud Mail : aucune boîte ajoutée (page Connecteurs)")
    return a, mdp


def enregistrer(adresse_, mot_de_passe, coffre=None, fabrique=None):
    """Vérifie la forme, essaie la connexion chez Apple, puis range le mot de passe et l'adresse.
    Renvoie le message ; IcloudImpossible (rien n'est rangé) si Apple refuse ou ne répond pas."""
    a = adresse_valide(adresse_)
    mdp = mot_de_passe_valide(mot_de_passe)
    verifier(a, mdp, fabrique=fabrique)
    c = _coffre(coffre)
    c.retirer(TROUSSEAU)
    if not c.ecrire(TROUSSEAU, COMPTE, mdp) or c.lire(TROUSSEAU) != mdp:
        raise IcloudImpossible("le %s a refusé d'enregistrer le mot de passe" % hote.libelle("coffre"))
    _poser_adresse(a)
    return "boîte %s ajoutée, mot de passe rangé dans le %s" % (a, hote.libelle("coffre"))


def retirer(coffre=None):
    _coffre(coffre).retirer(TROUSSEAU)
    _poser_adresse("")
    return "boîte iCloud retirée, mot de passe effacé du %s" % hote.libelle("coffre")


def _poser_adresse(a):
    p = dict(profil.charger())
    courrier = dict(p.get("courrier") or {})
    if a:
        courrier["icloud"] = a
    else:
        courrier.pop("icloud", None)
    if courrier:
        p["courrier"] = courrier
    else:
        p.pop("courrier", None)
    profil.ecrire(p)


# --- Connexion -------------------------------------------------------------------------


def _imap_ssl(hote_, port, ssl_context, timeout):
    return imaplib.IMAP4_SSL(hote_, port, ssl_context=ssl_context, timeout=timeout)


def _texte_erreur(e):
    """Le message d'une erreur IMAP, sans jamais citer ce qui a été envoyé."""
    brut = e.args[0] if getattr(e, "args", None) else e
    if isinstance(brut, bytes):
        brut = brut.decode("utf-8", "replace")
    return re.sub(r"\s+", " ", str(brut)).strip()[:160]


class Connexion:
    """Une connexion IMAP à iCloud Mail, en lecture seule. `fabrique(hote, port, ssl_context, timeout)` :
    le client IMAP (les tests en donnent un faux) ; sinon imaplib.IMAP4_SSL."""

    def __init__(self, adresse_, mot_de_passe, fabrique=None, delai_s=DELAI_S):
        self.adresse, self._mdp = adresse_, mot_de_passe
        self.fabrique, self.delai_s = fabrique or _imap_ssl, delai_s
        self.imap, self.identifiant = None, None

    def __enter__(self):
        self.ouvrir()
        return self

    def __exit__(self, *exc):
        self.fermer()

    def ouvrir(self):
        try:
            self.imap = self.fabrique(IMAP_HOTE, IMAP_PORT, ssl_context=ssl.create_default_context(),
                                      timeout=self.delai_s)
        except (socket.timeout, TimeoutError) as e:
            raise IcloudImpossible("iCloud ne répond pas (délai dépassé) : vérifie ta connexion à Internet") from e
        except ssl.SSLError as e:
            raise IcloudImpossible("connexion sécurisée à iCloud refusée (%s)" % type(e).__name__) from e
        except OSError as e:
            raise IcloudImpossible("iCloud injoignable : vérifie ta connexion à Internet (%s)" % type(e).__name__) from e
        # Selon le compte, Apple attend l'adresse complète ou seulement ce qui précède « @ ».
        local = self.adresse.split("@", 1)[0]
        refus = None
        for identifiant in (self.adresse, local):
            try:
                self.imap.login(identifiant, self._mdp)
                self.identifiant = identifiant
                return self
            except imaplib.IMAP4.abort as e:
                self._abandonner()
                raise IcloudImpossible("iCloud a coupé la connexion : %s" % _texte_erreur(e)) from e
            except imaplib.IMAP4.error as e:
                refus = e
            except (socket.timeout, TimeoutError) as e:
                self._abandonner()
                raise IcloudImpossible("iCloud ne répond pas (délai dépassé)") from e
        self._abandonner()
        raise IdentifiantsRefuses("Apple refuse l'adresse ou le mot de passe pour app (%s) : vérifie l'adresse, "
                                  "ou crée un nouveau mot de passe pour app sur account.apple.com"
                                  % _texte_erreur(refus)) from refus

    def _abandonner(self):
        try:
            if self.imap is not None:
                self.imap.shutdown()
        except Exception:
            pass
        self.imap = None

    def fermer(self):
        if self.imap is None:
            return
        try:
            self.imap.logout()
        except Exception:
            self._abandonner()
        self.imap = None

    def _ok(self, reponse, quoi):
        typ, donnees = reponse
        if typ != "OK":
            raise IcloudImpossible("iCloud refuse %s : %s" % (quoi, _texte_erreur(donnees[0] if donnees else typ)))
        return donnees

    # Opérations, toutes en lecture --------------------------------------------------

    def dossiers(self):
        """Les dossiers de la boîte (INBOX, Sent Messages, Drafts, Deleted Messages, dossiers à soi), par nom."""
        out = []
        for ligne in self._ok(self.imap.list(), "la liste des dossiers"):
            nom = _nom_dossier(ligne)
            if nom is not None:
                out.append(nom)
        return out

    def _examiner(self, dossier):
        """Ouvre le dossier en lecture seule (EXAMINE) : le serveur refuse toute écriture."""
        self._ok(self.imap.select(_citer(_encoder_utf7(dossier)), readonly=True), "le dossier %s" % dossier)

    def chercher(self, dossier=RECEPTION, mots=(), expediteur="", depuis=None, limite=80):
        """En-têtes des messages reçus depuis `depuis` (AAAA-MM-JJ), du plus récent au plus ancien, dont l'objet
        contient un des `mots` (sans tenir compte des accents ni de la casse) et l'expéditeur `expediteur` ;
        au plus `limite`. [{uid, message_id, objet, expediteur, destinataires, date, lu}]"""
        self._examiner(dossier)
        criteres = ["SINCE", _date_imap(depuis)] if depuis else ["ALL"]
        donnees = self._ok(self.imap.uid("SEARCH", *criteres), "la recherche")
        uids = sorted((int(u) for u in b" ".join(d for d in donnees if d).split()), reverse=True)
        voulus = [_plier(m) for m in mots if m]
        exp = _plier(expediteur)
        out = []
        for i in range(0, len(uids), LOT):
            for meta in self._entetes(uids[i:i + LOT]):
                objet = _plier(meta["objet"])
                if voulus and not any(m in objet for m in voulus):
                    continue
                if exp and exp not in _plier(meta["expediteur"]):
                    continue
                out.append(meta)
                if len(out) >= limite:
                    return out
        return out

    def _entetes(self, uids):
        champs = "(UID FLAGS BODY.PEEK[HEADER.FIELDS (SUBJECT FROM TO DATE MESSAGE-ID)])"
        donnees = self._ok(self.imap.uid("FETCH", ",".join(map(str, uids)), champs), "la lecture des en-têtes")
        metas = {}
        for item in donnees:
            if not isinstance(item, tuple) or len(item) < 2:
                continue
            entete, corps = item[0], item[1]
            uid = re.search(rb"UID (\d+)", entete)
            if not uid:
                continue
            m = email.message_from_bytes(corps, policy=email.policy.default)
            metas[int(uid.group(1))] = {
                "uid": int(uid.group(1)), "message_id": _entete(m, "Message-ID"), "objet": _entete(m, "Subject"),
                "expediteur": _entete(m, "From"), "destinataires": _entete(m, "To"),
                "date": _date_lisible(_entete(m, "Date")), "lu": b"\\Seen" in entete,
            }
        return [metas[u] for u in uids if u in metas]

    def message(self, uid, dossier=None, longueur=None):
        """Un message entier : en-têtes, texte (le HTML devenu texte), pièces jointes (nom, type, taille).
        `dossier` : celui à ouvrir d'abord (sinon, celui de la dernière recherche)."""
        if dossier:
            self._examiner(dossier)
        donnees = self._ok(self.imap.uid("FETCH", str(int(uid)), "(BODY.PEEK[]<0.%d>)" % PLAFOND_OCTETS),
                           "la lecture du message")
        brut = next((d[1] for d in donnees if isinstance(d, tuple) and len(d) > 1), None)
        if brut is None:
            raise IcloudImpossible("message %s introuvable" % uid)
        m = email.message_from_bytes(brut, policy=email.policy.default)
        texte = texte_du_message(m)
        return {
            "uid": int(uid), "message_id": _entete(m, "Message-ID"), "objet": _entete(m, "Subject"),
            "expediteur": _entete(m, "From"), "destinataires": _entete(m, "To"), "copie": _entete(m, "Cc"),
            "date": _date_lisible(_entete(m, "Date")),
            "texte": texte[:longueur] if longueur else texte, "pieces_jointes": pieces_jointes(m),
        }


def verifier(adresse_, mot_de_passe, fabrique=None):
    """Essaie la connexion : (rien) si Apple accepte, IcloudImpossible sinon, avec ce qui ne va pas."""
    with Connexion(adresse_, mot_de_passe, fabrique=fabrique) as c:
        c.dossiers()


def tester(coffre=None, fabrique=None):
    """(ok, message) pour le bouton « Tester » de la page Connecteurs."""
    try:
        a, mdp = identifiants(coffre)
        with Connexion(a, mdp, fabrique=fabrique) as c:
            n = len(c.dossiers())
    except IcloudImpossible as e:
        return False, str(e)
    return True, "Apple accepte la connexion à %s (%d dossiers) ; rien n'y sera écrit" % (a, n)


def lire(mots, depuis, limite=80, longueur=1500, coffre=None, fabrique=None):
    """Messages de la boîte de réception dont l'objet contient un des mots, reçus depuis `depuis`, au format
    que `courrier.traiter` classe : subject, sender, received_date, content_preview, internet_message_id,
    mail_link, account."""
    a, mdp = identifiants(coffre)
    out = []
    with Connexion(a, mdp, fabrique=fabrique) as c:
        for meta in c.chercher(RECEPTION, mots=mots, depuis=depuis, limite=limite):
            m = c.message(meta["uid"], longueur=longueur)
            out.append({
                "subject": m["objet"], "sender": m["expediteur"], "received_date": m["date"],
                "content_preview": m["texte"], "internet_message_id": m["message_id"] or "icloud:%s" % m["uid"],
                "mail_link": "", "account": a,
            })
    return out


# --- MIME --------------------------------------------------------------------------------


def _entete(m, nom):
    v = m.get(nom)
    if v is None:
        return ""
    try:
        return re.sub(r"\s+", " ", str(v)).strip()
    except Exception:                      # en-tête mal encodé : la forme brute plutôt qu'un échec
        return re.sub(r"\s+", " ", str(m.get_all(nom, [""])[0])).strip()


def _contenu(part):
    try:
        return part.get_content()
    except (LookupError, ValueError, AssertionError):  # jeu de caractères inconnu ou annoncé à tort
        charge = part.get_payload(decode=True) or b""
        return charge.decode("utf-8", "replace")


def texte_du_message(m):
    """Le texte lisible : la partie text/plain si elle existe, sinon le HTML devenu texte (liens gardés en clair,
    pour que les alertes d'emploi gardent l'adresse de chaque offre)."""
    try:
        partie = m.get_body(preferencelist=("plain", "html"))
    except Exception:
        partie = None
    if partie is None:
        return ""
    contenu = _contenu(partie)
    if isinstance(contenu, bytes):
        contenu = contenu.decode("utf-8", "replace")
    if partie.get_content_subtype() == "html":
        return html_en_texte(contenu)
    return re.sub(r"\n{3,}", "\n\n", contenu.replace("\r\n", "\n")).strip()


def html_en_texte(h):
    """HTML d'un mail → texte : scripts, styles et balises retirés, chaque lien gardé sur sa ligne, « libellé : url »
    (la forme que `sources.alertes.liens` lit : le libellé, puis l'adresse de l'offre)."""
    from .sources.base import html_vers_texte

    def lien(mo):
        url, libelle = mo.group(1).strip(), re.sub(r"<[^>]+>", " ", mo.group(2)).strip()
        if not url.lower().startswith(("http://", "https://")):
            return " %s " % libelle
        return "<br>%s : %s<br>" % (libelle, url) if libelle and libelle != url else "<br>%s<br>" % url
    h = re.sub(r"(?is)<(script|style|head)\b.*?</\1>", " ", h or "")
    h = re.sub(r"""(?is)<a\b[^>]*?\bhref\s*=\s*["']([^"']+)["'][^>]*>(.*?)</a>""", lien, h)
    return html_vers_texte(h)


def pieces_jointes(m):
    """[{nom, type, taille}] : jamais ouvertes ni enregistrées."""
    out = []
    for part in m.iter_attachments():
        charge = part.get_payload(decode=True) or b""
        out.append({"nom": part.get_filename() or "", "type": part.get_content_type(), "taille": len(charge)})
    return out


def _date_lisible(brut):
    """« Tue, 15 Dec 2026 09:12:00 +0100 » → « 2026-12-15 09:12:00 » (heure de l'ordinateur), ou "" si illisible."""
    try:
        d = email.utils.parsedate_to_datetime(brut)
    except (TypeError, ValueError, IndexError):
        return ""
    if d.tzinfo is not None:
        d = d.astimezone().replace(tzinfo=None)
    return d.strftime("%Y-%m-%d %H:%M:%S")


_MOIS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _date_imap(jour):
    """« 2026-12-05 » → « 05-Dec-2026 » (format de SEARCH SINCE, indépendant de la langue de l'ordinateur)."""
    d = dt.date.fromisoformat(str(jour)[:10])
    return "%02d-%s-%d" % (d.day, _MOIS[d.month - 1], d.year)


def _plier(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s or "") if not unicodedata.combining(c)).casefold()


# --- Noms de dossiers (UTF-7 modifié, RFC 3501 § 5.1.3) ---------------------------------


def _citer(nom):
    return '"%s"' % nom.replace("\\", "\\\\").replace('"', '\\"')


def _encoder_utf7(nom):
    import base64
    out, tampon = [], []

    def vider():
        if tampon:
            b = base64.b64encode("".join(tampon).encode("utf-16-be")).decode("ascii").rstrip("=").replace("/", ",")
            out.append("&%s-" % b)
            tampon.clear()
    for ch in nom:
        if 0x20 <= ord(ch) <= 0x7e:
            vider()
            out.append("&-" if ch == "&" else ch)
        else:
            tampon.append(ch)
    vider()
    return "".join(out)


def _decoder_utf7(nom):
    import base64

    def bloc(mo):
        b = mo.group(1)
        if not b:
            return "&"
        b = b.replace(",", "/")
        return base64.b64decode(b + "=" * (-len(b) % 4)).decode("utf-16-be", "replace")
    return re.sub(r"&([A-Za-z0-9+,]*)-", bloc, nom)


_LISTE = re.compile(rb'^\((?P<attributs>[^)]*)\) (?:"(?:[^"\\]|\\.)*"|NIL) (?P<nom>.+)$')


def _nom_dossier(ligne):
    """Une ligne de LIST (« (\\HasNoChildren) "/" "Sent Messages" ») → son nom, ou None (dossier non sélectionnable)."""
    if isinstance(ligne, tuple):            # nom envoyé en littéral : (b'(\\X) "/" {12}', b'Nom du dossier')
        ligne = ligne[0].rsplit(b" ", 1)[0] + b' "' + ligne[1].replace(b'"', b'\\"') + b'"'
    if not isinstance(ligne, bytes):
        return None
    mo = _LISTE.match(ligne.strip())
    if not mo or b"\\noselect" in mo.group("attributs").lower():
        return None
    nom = mo.group("nom").decode("utf-8", "replace").strip()
    if nom.startswith('"') and nom.endswith('"'):
        nom = re.sub(r'\\(.)', r"\1", nom[1:-1])
    return _decoder_utf7(nom)
