"""Les entretiens d'une candidature : la préparation, et chaque entretien tenu avec ses notes.

La préparation : une fiche par annonce, dans data/entretiens/<empreinte>.md. En tête du
fichier, entre deux lignes « --- », le rendez-vous en YAML (date, heure, lieu, acces, avec,
convocation) ; le reste est la préparation en Markdown, rédigée en conversation. Le tableau
de bord la montre dans l'onglet « Préparation » de l'annonce. La fiche vit hors de la base :
elle se réécrit librement, rien du registre n'en dépend.

Les entretiens eux-mêmes (premier, deuxième, technique…) sont des lignes de la table
`entretiens` : date, heure, étape, avec qui, où, et les notes de la personne. L'onglet
« Suivi » de l'annonce les montre, les ajoute et les modifie. L'accueil liste ceux à venir,
avec le rendez-vous des fiches.
"""

import datetime as dt
import re

import yaml

from .config import DATA
from .db import maintenant

# Bornes des champs d'un entretien : de quoi écrire des notes détaillées, sans laisser grossir la base sans fin.
LONGUEURS = {"etape": 120, "avec": 200, "lieu": 200, "notes": 20000}
_HEURE = re.compile(r"([01]?\d|2[0-3])\s*[:h.]\s*([0-5]\d)?", re.I)


class EntretienRefuse(Exception):
    pass


def dossier():
    return DATA / "entretiens"


def _date(v):
    if isinstance(v, dt.date):
        return v
    try:
        return dt.date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def _heure(v):
    if isinstance(v, int):                         # YAML lit 13:30 non cité comme 810 minutes
        return "%d:%02d" % divmod(v, 60)
    return str(v).strip() if v else ""


def lire(emp):
    """La fiche d'entretien d'une annonce, ou None : {date, heure, lieu, avec, convocation, corps}."""
    p = dossier() / ("%s.md" % emp)
    if not p.is_file():
        return None
    texte = p.read_text(encoding="utf-8")
    meta, corps = {}, texte
    if texte.startswith("---\n"):
        tete, sep, reste = texte[4:].partition("\n---\n")
        if sep:
            meta, corps = yaml.safe_load(tete) or {}, reste
    return {**meta, "empreinte": emp, "date": _date(meta.get("date")),
            "heure": _heure(meta.get("heure")), "corps": corps.strip()}


def a_venir(reg, aujourdhui=None):
    """Les entretiens d'aujourd'hui et des jours suivants, le plus proche d'abord, avec leur annonce
    (`_annonce`) et l'onglet qui les montre (`onglet` : la préparation si une fiche existe, sinon le suivi).
    Ceux de la table et le rendez-vous des fiches ; un même jour pour une même annonce ne compte qu'une fois.
    Une candidature refusée entre-temps n'y figure plus."""
    auj = aujourdhui or dt.date.today()
    out, vus = [], set()
    if dossier().is_dir():
        for p in dossier().glob("*.md"):
            e = lire(p.stem)
            if not e or not e["date"] or e["date"] < auj:
                continue
            f = reg.get(reg.resoudre(p.stem) or p.stem)
            if f and f["statut"] not in ("refus", "C"):
                out.append({**e, "_annonce": f, "onglet": "entretien"})
                vus.add((f["empreinte"], e["date"]))
    for r in reg.cx.execute("SELECT * FROM entretiens WHERE date >= ? ORDER BY date", (auj.isoformat(),)).fetchall():
        e = _ligne(r)
        if not e["jour"] or (e["empreinte"], e["jour"]) in vus:
            continue
        f = reg.get(e["empreinte"])
        if f and f["statut"] not in ("refus", "C"):
            out.append({**e, "date": e["jour"], "heure": e["heure"] or "", "_annonce": f, "onglet": "suivi"})
            vus.add((f["empreinte"], e["jour"]))
    return sorted(out, key=lambda e: (e["date"], e["heure"]))


# --- Entretiens tenus (table `entretiens`) -----------------------------------------------------


def _nettoyer(donnees):
    """Les champs d'un entretien, vérifiés : date AAAA-MM-JJ obligatoire, heure « 14:00 » (« 14h », « 9.30 »
    acceptés), textes coupés à leur borne, notes aux fins de ligne Unix. Lève EntretienRefuse."""
    d = {k: str(donnees.get(k) or "").strip() for k in ("date", "heure", "etape", "avec", "lieu", "notes")}
    if not d["date"]:
        raise EntretienRefuse("date de l'entretien manquante")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d["date"]) or not _date(d["date"]):
        raise EntretienRefuse("date illisible : %s (format AAAA-MM-JJ)" % d["date"][:20])
    if d["heure"]:
        m = _HEURE.fullmatch(d["heure"])
        if not m:
            raise EntretienRefuse("heure illisible : %s (par exemple 14:00)" % d["heure"][:20])
        d["heure"] = "%02d:%s" % (int(m.group(1)), m.group(2) or "00")
    d["notes"] = re.sub(r"\n{3,}", "\n\n", d["notes"].replace("\r\n", "\n").replace("\r", "\n"))
    for k, n in LONGUEURS.items():
        d[k] = d[k][:n]
    return {k: v or None for k, v in d.items()}


def _ligne(r):
    e = dict(r)
    e["jour"] = _date(e["date"])
    return e


def tenus(reg, emp):
    """Les entretiens enregistrés d'une annonce, dans l'ordre des dates."""
    return [_ligne(r) for r in reg.cx.execute(
        "SELECT * FROM entretiens WHERE empreinte=? ORDER BY date, COALESCE(heure, ''), id", (emp,))]


def un(reg, emp, ident):
    r = reg.cx.execute("SELECT * FROM entretiens WHERE id=? AND empreinte=?", (ident, emp)).fetchone()
    return _ligne(r) if r else None


def titre(e, rang):
    """Ce qui nomme un entretien : son étape si la personne l'a dite, sinon son rang (« 1er entretien »)."""
    return e.get("etape") or ("1er entretien" if rang == 1 else "%de entretien" % rang)


def liste(reg, emp, fiche=None):
    """Les entretiens d'une annonce pour l'onglet Suivi, chacun avec son `rang` et son `titre`. Le rendez-vous de
    la fiche de préparation, s'il n'est pas déjà enregistré à sa date, y figure aussi (`id` None) : y ajouter des
    notes l'enregistre."""
    out = tenus(reg, emp)
    if fiche and fiche.get("date") and all(e["jour"] != fiche["date"] for e in out):
        out.append({"id": None, "empreinte": emp, "date": fiche["date"].isoformat(), "jour": fiche["date"],
                    "heure": fiche.get("heure") or None, "etape": None, "avec": fiche.get("avec") or None,
                    "lieu": fiche.get("lieu") or None, "notes": None, "preparation": True})
        out.sort(key=lambda e: (e["date"], e["heure"] or ""))
    for i, e in enumerate(out, 1):
        e["rang"], e["titre"] = i, titre(e, i)
    return out


def ajouter(reg, emp, donnees, noter=True):
    """Enregistre un entretien et renvoie son id. Un entretien déjà là à la même date est complété plutôt que
    doublé (le rendez-vous de la fiche, puis ses notes) : les champs remplis remplacent les siens. Sans commit :
    l'appelant valide."""
    d = _nettoyer(donnees)
    if not reg.get(emp):
        raise EntretienRefuse("annonce introuvable")
    existant = reg.cx.execute("SELECT id FROM entretiens WHERE empreinte=? AND date=? ORDER BY id LIMIT 1",
                              (emp, d["date"])).fetchone()
    if existant:
        remplis = {k: v for k, v in d.items() if v and k != "date"}
        if remplis:
            reg.cx.execute("UPDATE entretiens SET %s, maj_le=? WHERE id=?" % ", ".join("%s=?" % k for k in remplis),
                           [*remplis.values(), maintenant(), existant[0]])
        return existant[0]
    quand = maintenant()
    cur = reg.cx.execute("INSERT INTO entretiens (empreinte, date, heure, etape, avec, lieu, notes, cree_le, maj_le) "
                         "VALUES (?,?,?,?,?,?,?,?,?)", (emp, d["date"], d["heure"], d["etape"], d["avec"], d["lieu"],
                                                        d["notes"], quand, quand))
    if noter:
        reg.noter(emp, "entretien ajouté · %s%s" % (d["date"], " · " + d["etape"] if d["etape"] else ""))
    return cur.lastrowid


def modifier(reg, emp, ident, donnees):
    """Remplace les champs d'un entretien (un champ vidé est effacé ; la date reste obligatoire). Sans commit."""
    if not un(reg, emp, ident):
        raise EntretienRefuse("entretien introuvable")
    d = _nettoyer(donnees)
    reg.cx.execute("UPDATE entretiens SET date=?, heure=?, etape=?, avec=?, lieu=?, notes=?, maj_le=? "
                   "WHERE id=? AND empreinte=?", (d["date"], d["heure"], d["etape"], d["avec"], d["lieu"], d["notes"],
                                                  maintenant(), ident, emp))


def supprimer(reg, emp, ident):
    """Retire un entretien et ses notes ; le journal le garde. Sans commit."""
    e = un(reg, emp, ident)
    if not e:
        raise EntretienRefuse("entretien introuvable")
    reg.cx.execute("DELETE FROM entretiens WHERE id=? AND empreinte=?", (ident, emp))
    reg.noter(emp, "entretien retiré · %s%s" % (e["date"], " · " + e["etape"] if e["etape"] else ""))
