"""Ce qui est commun aux sources : le format d'une annonce brute et le client HTTP.

Les routes de Job-Room et de jobup sont celles des sites, sans contrat de
service (constat F-20). On les interroge au rythme d'un humain, et chaque
passage commence par un test de route : une route cassée produit une alerte,
pas un passage vide.
"""

import html
import re
import time
import unicodedata
from dataclasses import dataclass, field

from ..pays import CANTONS


AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) " \
        "Chrome/131.0 Safari/537.36"


@dataclass
class Annonce:
    source: str
    id_source: str
    entreprise: str
    titre: str
    lieu: str = ""
    canton: str | None = None
    url: str = ""
    url_postuler: str = ""
    publiee_le: str = ""
    texte: str = ""
    taux_min: int | None = None
    taux_max: int | None = None
    permanent: bool | None = None
    fin_publication: str = ""
    requetes: list = field(default_factory=list)
    detail_charge: bool = False


class RouteCassee(Exception):
    pass


class ConfigurationRequise(RouteCassee):
    """La source n'est pas en panne : il lui manque un réglage que seule la personne peut
    faire (un connecteur à activer ou à réautoriser sur claude.ai). Le passage ne la compte
    pas comme un échec ; il le signale une fois et la page Connecteurs dit quoi faire."""

    def __init__(self, message, connecteur=None):
        super().__init__(message)
        self.connecteur = connecteur


class Client:
    def __init__(self, pause=0.8, timeout=20.0, transport=None):
        self.pause = pause
        from .. import reseau
        self.http = reseau.externe(timeout=timeout, follow_redirects=True, transport=transport,
                                   headers={"User-Agent": AGENT, "Accept": "application/json",
                                            "Accept-Language": "fr-CH,fr;q=0.9,en;q=0.8"})
        self._dernier = 0.0
        self.requetes = 0

    def _attendre(self):
        reste = self.pause - (time.monotonic() - self._dernier)
        if reste > 0:
            time.sleep(reste)
        self._dernier = time.monotonic()

    def requete(self, methode, url, **kw):
        self._attendre()
        self.requetes += 1
        r = self.http.request(methode, url, **kw)
        if r.status_code >= 400:
            raise RouteCassee("%s %s → HTTP %d" % (methode, url.split("?")[0], r.status_code))
        try:
            return r.json()
        except ValueError as e:
            raise RouteCassee("%s %s → réponse non JSON" % (methode, url.split("?")[0])) from e

    def page(self, url):
        """Une page HTML (page carrière d'un employeur), en texte brut."""
        self._attendre()
        self.requetes += 1
        r = self.http.get(url, headers={"Accept": "text/html"})
        if r.status_code >= 400:
            raise RouteCassee("GET %s → HTTP %d" % (url.split("?")[0], r.status_code))
        return r.text

    def fermer(self):
        self.http.close()


def html_vers_texte(h):
    """HTML d'une annonce → texte qui garde la structure : intertitres en
    « ### », gras en « ** », puces en « - » (relu par formatage.py)."""
    if not h:
        return ""
    h = re.sub(r"(?is)<(script|style|head).*?</\1>", " ", h)
    h = re.sub(r"(?is)<h\d[^>]*>(.*?)</h\d>", lambda m: "\n\n### %s\n\n" % re.sub(r"<[^>]+>", " ", m.group(1)).strip(), h)
    h = re.sub(r"(?is)<(strong|b)\b[^>]*>\s*(.*?)\s*</\1>", lambda m: "**%s**" % m.group(2) if m.group(2).strip() else " ", h)
    h = re.sub(r"(?i)<br\s*/?>|</li>|</div>", "\n", h)
    h = re.sub(r"(?i)</p>", "\n\n", h)
    h = re.sub(r"(?i)<li[^>]*>", "\n- ", h)
    h = re.sub(r"<[^>]+>", " ", h)
    h = html.unescape(h).replace("\xa0", " ")
    h = re.sub(r"[ \t]+", " ", h)
    return re.sub(r"\n\s*\n+", "\n\n", "\n".join(l.strip() for l in h.split("\n"))).strip()


VILLES = {"lausanne": "VD", "vevey": "VD", "montreux": "VD", "nyon": "VD", "morges": "VD", "renens": "VD",
          "yverdon": "VD", "ecublens": "VD", "geneve": "GE", "geneva": "GE", "genf": "GE", "fribourg": "FR",
          "neuchatel": "NE", "sion": "VS", "martigny": "VS", "bienne": "BE", "biel": "BE", "berne": "BE",
          "bern": "BE", "zurich": "ZH", "basel": "BS", "bale": "BS", "lugano": "TI", "zug": "ZG", "lucerne": "LU",
          "luzern": "LU", "delemont": "JU", "monthey": "VS", "gland": "VD", "rolle": "VD", "epalinges": "VD"}


def _plier(nom):
    return "".join(c for c in unicodedata.normalize("NFKD", nom) if not unicodedata.combining(c)).lower()


_NOMS = {_plier(nom): code for code, nom in CANTONS.items()}
_NOMS.update({"aargau": "AG", "bern": "BE", "basel-landschaft": "BL", "basel-stadt": "BS",
              "bale": "BS", "basel": "BS", "freiburg": "FR", "geneva": "GE", "genf": "GE",
              "glarus": "GL", "graubunden": "GR", "luzern": "LU", "nidwalden": "NW", "obwalden": "OW",
              "st. gallen": "SG", "st gallen": "SG", "schaffhausen": "SH", "solothurn": "SO",
              "schwyz": "SZ", "thurgau": "TG", "ticino": "TI", "waadt": "VD", "wallis": "VS",
              "zug": "ZG", "appenzell innerrhoden": "AI", "appenzell ausserrhoden": "AR"})


def code_canton(nom):
    """Code suisse ou nom de canton. CH désigne le pays, jamais un canton."""
    t = (nom or "").strip()
    return t.upper() if t.upper() in CANTONS else _NOMS.get(_plier(t))


def cantons_lieu(lieu):
    """Cantons d'un lieu simple ou multisite, dans l'ordre, sans déduire le canton de la requête."""
    codes = {}
    for part in re.split(r"[,;/()|·]+", lieu or ""):
        part = part.strip()
        code = code_canton(part)
        if not code:
            # « 1003 Lausanne VD » : ne pas prendre un mot comme « le » ou « ne » pour un code.
            mots = part.split()
            if mots and mots[-1] in CANTONS:
                code = mots[-1]
            else:
                ville = re.sub(r"^(?:CH-)?\d{4}\s+", "", part, flags=re.I)
                for mot in re.split(r"[-–\s]+", _plier(ville)):
                    if mot in VILLES:
                        codes[VILLES[mot]] = None
        if code:
            codes[code] = None
    return list(codes)


def ville_canton(lieu):
    """Garde les lieux multiples et les lieux inconnus, abrège un lieu simple en « ville VD »."""
    lieu = (lieu or "").strip()
    codes = cantons_lieu(lieu)
    if len(codes) != 1:
        return lieu, codes[0] if codes else None
    ville, *suite = (x.strip() for x in lieu.split(","))
    code = codes[0]
    if any(code_canton(x) != code and _plier(x) not in ("ch", "switzerland", "suisse", "schweiz", "svizzera")
           for x in suite):
        return lieu, code
    if ville == code or ville.endswith(" " + code):
        return ville, code
    return f"{ville} {code}", code


def sans_surlignage(t):
    return re.sub(r"</?em>", "", t or "")
