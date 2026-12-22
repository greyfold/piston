"""Date de la lettre : celle du jour tant que la candidature n'est pas partie,
puis figée à la date d'envoi.

La date cible se déduit du registre : la date d'envoi (`postulee_le`) pour une
candidature partie, sinon aujourd'hui. La ligne « Lausanne, le … » est réécrite
dans Lettre.md et dans le Word, dans la langue de la ligne d'origine.

Au-dessus de la date, deux blocs d'adresse, posés ici et non par l'IA : celle de la personne (son profil) et celle
de l'employeur (`adresses`, cherchée au « Oui » ; à défaut, son nom et le lieu de l'annonce). Ils ne se posent que
sur une lettre qui n'a encore rien au-dessus de sa date : ce que l'IA ou la personne y a écrit reste.
"""

import datetime as dt
import re
import unicodedata
from pathlib import Path

from .db import ENVOYEES

MOIS = {
    "fr": ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
           "novembre", "décembre"],
    "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
           "November", "December"],
    "de": ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
           "November", "Dezember"],
}


def _plier(t):
    t = unicodedata.normalize("NFKD", t or "")
    return "".join(c for c in t if not unicodedata.combining(c)).lower()


# Avec et sans accents : « décembre » tel qu'écrit, « decembre » tel que tapé sans accent.
_MOIS_TOUS = sorted({f(m) for ms in MOIS.values() for m in ms for f in (_plier, str.lower)}, key=len, reverse=True)
# « Lausanne, le 25 octobre 2026 », « Lausanne, novembre 2026 », « Lausanne, 12 October 2026 »,
# « Lausanne, October 12, 2026 », « Lausanne, 25.10.2026 », « Lausanne, 25. Oktober 2026 ».
_LIGNE = re.compile(
    r"^(?P<lieu>[A-ZÀ-Ý][\w'’\- ]{1,40}),\s*(?:le\s+)?"
    r"(?:\d{1,2}(?:er)?\.?\s+)?(?:%s)\.?(?:\s+\d{1,2},)?\s+\d{4}\s*$"
    r"|^(?P<lieu2>[A-ZÀ-Ý][\w'’\- ]{1,40}),\s*(?:le\s+)?\d{1,2}[./]\d{1,2}[./]\d{2,4}\s*$" % "|".join(_MOIS_TOUS),
    re.I)


def date_cible(f, aujourdhui=None):
    """Date d'envoi pour une candidature partie, sinon la date du jour."""
    if f.get("statut") in ENVOYEES and f.get("postulee_le"):
        return dt.date.fromisoformat(f["postulee_le"][:10])
    return aujourdhui or dt.date.today()


def _langue_de(ligne, defaut="fr"):
    p = _plier(ligne)
    for langue in ("en", "de", "fr"):
        if any(re.search(r"\b%s\b" % _plier(m), p) for m in MOIS[langue] if _plier(m) not in ("mai", "august", "september", "november", "april")):
            return langue
    if re.search(r",\s*le\b", ligne):
        return "fr"
    return defaut


def ligne_date(lieu, date, langue="fr"):
    """« <lieu>, le 9 novembre 2026 » ; sans lieu connu, la date seule (« Le 9 novembre 2026 »)."""
    ligne = _ligne_date(lieu or "", date, langue)
    return ligne if lieu else ligne.lstrip(", ")[:1].upper() + ligne.lstrip(", ")[1:]


def _ligne_date(lieu, date, langue="fr"):
    mois = MOIS.get(langue, MOIS["fr"])[date.month - 1]
    if langue == "en":
        return "%s, %d %s %d" % (lieu, date.day, mois, date.year)
    if langue == "de":
        return "%s, %d. %s %d" % (lieu, date.day, mois, date.year)
    return "%s, le %s %s %d" % (lieu, "1er" if date.day == 1 else date.day, mois, date.year)


def est_ligne_date(texte):
    return bool(_LIGNE.match((texte or "").strip()))


def lieu_du_profil():
    """La ville de la personne (identite.ville du profil), en tête de ses lettres."""
    from . import profil
    return str(profil.lire(profil.charger(), "identite.ville") or "").strip()


def nouvelle_ligne(ancienne, date, langue_lettre="fr"):
    m = _LIGNE.match(ancienne.strip())
    lieu = (m.group("lieu") or m.group("lieu2")).strip() if m else lieu_du_profil()
    return ligne_date(lieu, date, _langue_de(ancienne, langue_lettre))


# --- En-têtes : expéditeur et destinataire -----------------------------------------------------------------

LIGNES_AVANT_DATE = 30       # la date se cherche dans le haut de la lettre


def _ligne_de_date(lignes):
    return next((i for i, l in enumerate(lignes[:LIGNES_AVANT_DATE]) if est_ligne_date(l)), None)


def expediteur(identite):
    """Le bloc de la personne : nom, rue, NPA et localité, téléphone, e-mail (ce que son profil en connaît)."""
    i = identite or {}
    lignes = [" ".join(x for x in (i.get("prenom"), i.get("nom")) if x), i.get("adresse"),
              " ".join(x for x in (str(i.get("npa") or ""), i.get("ville")) if x), i.get("telephone"), i.get("email")]
    return [str(l).strip() for l in lignes if l and str(l).strip()]


def destinataire(f):
    """Le bloc de l'employeur : son nom, puis son adresse (`extra.adresse_employeur`) ; sans adresse connue, la
    localité de l'annonce."""
    a = (f.get("extra") or {}).get("adresse_employeur") or {}
    lignes = [f.get("entreprise")]
    if a:
        lignes += [" ".join(x for x in (a.get("rue"), a.get("numero")) if x),
                   " ".join(x for x in (str(a.get("npa") or ""), a.get("ville")) if x)]
    else:
        lignes.append(re.sub(r"\s+[A-Z]{2}$", "", (f.get("lieu") or "").split(",")[0].strip()))
    return [str(l).strip() for l in lignes if l and str(l).strip()]


def poser_entetes(texte, f, identite):
    """La lettre avec l'adresse de la personne puis celle de l'employeur au-dessus de la ligne de date, chacune en
    un bloc (une ligne vide entre elles). Si la lettre a déjà quelque chose au-dessus de sa date, cela reste, sauf
    un bloc employeur posé avant que son adresse soit connue (son nom et la localité), complété dès qu'elle l'est.
    Rien ne change sans ligne de date."""
    note, sep, lettre = texte.partition("\n---")
    if not sep:
        note, lettre = "", texte
    lignes = lettre.split("\n")
    i = _ligne_de_date(lignes)
    if i is None:
        return texte
    if any(l.strip() for l in lignes[:i]):
        provisoire, complet = destinataire(dict(f, extra={})), destinataire(f)
        for j in range(i - len(provisoire) + 1):
            if complet != provisoire and [l.strip() for l in lignes[j:j + len(provisoire)]] == provisoire \
                    and not (lignes[j + len(provisoire)].strip() if j + len(provisoire) < len(lignes) else ""):
                lignes[j:j + len(provisoire)] = complet
                return note + sep + "\n".join(lignes) if sep else "\n".join(lignes)
        return texte
    blocs = [b for b in (expediteur(identite), destinataire(f)) if b]
    if not blocs:
        return texte
    entete = [l for b in blocs for l in b + [""]]
    lignes = lignes[:i] + entete + lignes[i:]
    return note + sep + "\n".join(lignes) if sep else "\n".join(lignes)


def sans_entetes(lettre):
    """La lettre à partir de sa ligne de date : ce que les contrôles lisent (les adresses n'ont rien à prouver)."""
    lignes = lettre.split("\n")
    i = _ligne_de_date(lignes)
    return "\n".join(lignes[i:]) if i is not None else lettre


# Ligne d'objet (« **Objet : … »**, « Subject: », « Betreff », « Concerne », « Re: ») et salutation (« Madame,
# Monsieur, », « Dear Hiring Team, », « Sehr geehrte Damen und Herren, », « Gentile … ») : ce qu'un champ de
# lettre en texte ne reçoit pas, et ce par quoi il commence.
_OBJET = re.compile(r"^\W*(objet|concerne|sujet|subject|re|betreff|betrifft|oggetto)\s*:", re.I)
_SALUTATION = re.compile(
    r"^\W*(madame|monsieur|mesdames|messieurs|ch[eè]re?s?\b|bonjour|dear\b|hello\b|hi\b|to whom|good (morning|day)"
    r"|sehr geehrte|liebe[rs]?\b|guten tag|hallo\b|gentil[ei]\b|egregi|spettabile|buongiorno|car[ao]\b)", re.I)


def corps_lettre(lettre):
    """Ce qu'un champ « lettre de motivation » en texte reçoit : la lettre à partir de sa salutation (paragraphes,
    formule finale, nom), sans la note de travail, les adresses, le lieu et la date ni l'objet. Sans salutation
    reconnue, tout ce qui suit la ligne d'objet ou, à défaut, la ligne de date. Les blocs de tête se cherchent avant le
    premier long paragraphe seulement : une lettre sans en-tête reste entière."""
    note, sep, texte = (lettre or "").partition("\n---")
    if not sep:
        texte = note
    blocs = [b.strip() for b in re.split(r"\n\s*\n", texte) if b.strip()]
    long_ = next((k for k, b in enumerate(blocs) if len(b) > 300), len(blocs))
    tete = blocs[:min(long_, 30)]           # la tête s'arrête au premier vrai paragraphe
    nu = lambda b: re.sub(r"[*_#`>]", "", b).strip()
    fins = [k for k, b in enumerate(tete) if _OBJET.match(nu(b)) or any(est_ligne_date(nu(l)) for l in b.split("\n"))]
    apres = fins[-1] + 1 if fins else 0
    saluts = [k for k, b in enumerate(tete) if len(nu(b)) <= 90 and "\n" not in b and _SALUTATION.match(nu(b))]
    # La salutation qui suit la date et l'objet : un destinataire sur une ligne (« Madame Dupont ») les précède.
    i = next((k for k in saluts if k >= apres), saluts[0] if saluts else apres)
    return "\n\n".join(blocs[i:])


def dater_markdown(texte, date, langue="fr"):
    """Réécrit la ligne de date de la lettre (après la note de travail). Ajoute
    « <ville du profil>, le … » en tête de la lettre s'il n'y en a pas."""
    note, sep, lettre = texte.partition("\n---")
    if not sep:
        note, lettre = "", texte
    lignes = lettre.split("\n")
    for i, l in enumerate(lignes[:20]):
        if est_ligne_date(l):
            lignes[i] = nouvelle_ligne(l, date, langue)
            break
    else:
        debut = 1 if lignes and lignes[0].strip() == "" else 0
        lignes.insert(debut, ligne_date(lieu_du_profil(), date, langue))
        lignes.insert(debut + 1, "")
    lettre = "\n".join(lignes)
    return note + sep + lettre if sep else lettre


def dater_docx(source, cible, date, langue="fr"):
    """Copie du Word avec la ligne de date réécrite. Renvoie True si une ligne a été trouvée."""
    from docx import Document
    doc = Document(str(source))
    trouvee = False
    for p in doc.paragraphs:
        lignes = p.text.split("\n")
        idx = next((i for i, l in enumerate(lignes) if est_ligne_date(l)), None)
        if idx is None:
            continue
        lignes[idx] = nouvelle_ligne(lignes[idx], date, langue)
        runs = p.runs
        if runs:
            runs[0].text = "\n".join(lignes)
            for r in runs[1:]:
                r.text = ""
        trouvee = True
        break
    Path(cible).parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(cible))
    return trouvee


def date_du_docx(chemin):
    """La ligne de date actuelle d'un Word, ou None."""
    from docx import Document
    for p in Document(str(chemin)).paragraphs:
        for l in p.text.split("\n"):
            if est_ligne_date(l):
                return l.strip()
    return None
