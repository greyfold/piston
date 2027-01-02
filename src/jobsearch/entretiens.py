"""Les entretiens d'une candidature : la préparation, et chaque entretien tenu avec ses notes.

La préparation : une fiche par annonce, dans data/entretiens/<empreinte>.md. En tête du
fichier, entre deux lignes « --- », le rendez-vous en YAML (date, heure, lieu, acces, avec,
convocation) ; le reste est la préparation en Markdown, rédigée en conversation. Le tableau
de bord la montre dans l'onglet « Préparation » de l'annonce. La fiche vit hors de la base :
elle se réécrit librement, rien du registre n'en dépend.

Les entretiens eux-mêmes (premier, deuxième, technique…) sont des lignes de la table
`entretiens` : date, heure, étape, avec qui, où, et les notes de la personne. L'onglet
« Suivi » de l'annonce les montre, les ajoute et les modifie. Un mail d'invitation reconnu
par le courrier en ajoute un, lié au mail (`courrier_id`), daté par le rendez-vous lu dans
le mail ou, à défaut, par le jour du mail. Seul un créneau confirmé explicitement par
l'entreprise ou la personne est définitif. L'accueil ne prend jamais le jour du mail pour un rendez-vous.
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
        e = _ligne(r, reg)
        if not e["date_connue"] or not e["jour"] or (e["empreinte"], e["jour"]) in vus:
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


def _table_courriers(reg):
    return reg.cx.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='courriers'").fetchone() is not None


def _ligne(r, reg=None):
    """Un entretien de la table, avec `jour` (date) et, s'il vient d'un mail, `courrier` : {recu_le, expediteur,
    objet, extrait, lien}."""
    e = dict(r)
    e["jour"] = _date(e["date"])
    e["a_confirmer"] = bool(e.get("a_confirmer"))
    e["courrier"] = None
    if reg is not None and e.get("courrier_id") and _table_courriers(reg):
        c = reg.cx.execute("SELECT recu_le, expediteur, objet, extrait, lien FROM courriers WHERE id=?",
                           (e["courrier_id"],)).fetchone()
        e["courrier"] = dict(c) if c else None
    # Proposé par mail sans rendez-vous lisible : la date posée est celle du mail, pas celle de l'entretien.
    e["date_connue"] = not (e["a_confirmer"] and not e["heure"] and e["courrier"]
                            and e["date"] == str(e["courrier"]["recu_le"])[:10])
    return e


def tenus(reg, emp):
    """Les entretiens enregistrés d'une annonce, dans l'ordre des dates."""
    return [_ligne(r, reg) for r in reg.cx.execute(
        "SELECT * FROM entretiens WHERE empreinte=? ORDER BY date, COALESCE(heure, ''), id", (emp,))]


def un(reg, emp, ident):
    r = reg.cx.execute("SELECT * FROM entretiens WHERE id=? AND empreinte=?", (ident, emp)).fetchone()
    return _ligne(r, reg) if r else None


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
                    "lieu": fiche.get("lieu") or None, "notes": None, "preparation": True,
                    "a_confirmer": False, "courrier": None, "date_connue": True})
    # Un entretien proposé par mail dont la date n'est pas connue vient après les autres : il n'a pas encore eu lieu.
    out.sort(key=lambda e: (not e["date_connue"], e["date"], e["heure"] or ""))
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
    # Le même jour déjà enregistré, sauf une invitation dont la date n'est encore que celle du mail.
    existant = next((r for r in reg.cx.execute("SELECT * FROM entretiens WHERE empreinte=? AND date=? ORDER BY id",
                                               (emp, d["date"])).fetchall() if _ligne(r, reg)["date_connue"]), None)
    if existant:
        remplis = {k: v for k, v in d.items() if v and k != "date"}
        reg.cx.execute("UPDATE entretiens SET %sa_confirmer=0, maj_le=? WHERE id=?"
                       % "".join("%s=?, " % k for k in remplis), [*remplis.values(), maintenant(), existant["id"]])
        return existant["id"]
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
    reg.cx.execute("UPDATE entretiens SET date=?, heure=?, etape=?, avec=?, lieu=?, notes=?, a_confirmer=0, maj_le=? "
                   "WHERE id=? AND empreinte=?", (d["date"], d["heure"], d["etape"], d["avec"], d["lieu"], d["notes"],
                                                  maintenant(), ident, emp))


def supprimer(reg, emp, ident):
    """Retire un entretien et ses notes ; le journal le garde. Sans commit."""
    e = un(reg, emp, ident)
    if not e:
        raise EntretienRefuse("entretien introuvable")
    reg.cx.execute("DELETE FROM entretiens WHERE id=? AND empreinte=?", (ident, emp))
    reg.noter(emp, "entretien retiré · %s%s" % (e["date"], " · " + e["etape"] if e["etape"] else ""))


# --- Entretiens proposés par mail -------------------------------------------------------------------------------


def depuis_courrier(reg, emp, courrier_id, recu_le, texte, confirme=False):
    """L'entretien d'un mail d'invitation, lié au mail : daté par le rendez-vous lu dans `texte` (objet et contenu),
    sinon par le jour du mail. Une confirmation explicite exige une date et une heure uniques. Un mail déjà lié n'en
    ajoute pas d'autre ; un entretien déjà noté au jour lu est lié au mail plutôt que doublé. Renvoie l'id, ou
    None si l'annonce n'existe pas. Sans commit."""
    from .dates import rendez_vous
    if not reg.get(emp):
        return None
    deja = reg.cx.execute("SELECT id FROM entretiens WHERE courrier_id=?", (courrier_id,)).fetchone()
    if deja:
        return deja[0]
    recu = _date(recu_le) or dt.date.today()
    date, heure = rendez_vous(texte, recu, unique=confirme)
    ferme = bool(confirme and date and heure)
    existants = tenus(reg, emp)
    meme = next((e for e in existants if e["date_connue"] and e["date"] == date), None)
    # Seule une invitation encore sans date peut être complétée à distance pour un autre jour.
    # Un nouveau tour ne doit pas écraser un rendez-vous saisi par la personne.
    attentes = [e for e in existants if not e["date_connue"] and e["date"] <= recu.isoformat()]
    if not meme and len(attentes) == 1:
        meme = attentes[0]
    quand = maintenant()
    if meme:
        if date and meme["a_confirmer"] and (ferme or not meme["date_connue"]):
            reg.cx.execute("UPDATE entretiens SET date=?, heure=?, courrier_id=?, a_confirmer=?, maj_le=? WHERE id=?",
                           (date, heure, courrier_id, int(not ferme), quand, meme["id"]))
            reg.noter(emp, "entretien %s par mail · %s%s" % ("confirmé" if ferme else "proposé",
                                                              date, " " + heure if heure else ""))
        elif not meme["courrier_id"]:
            reg.cx.execute("UPDATE entretiens SET courrier_id=?, maj_le=? WHERE id=?", (courrier_id, quand, meme["id"]))
        return meme["id"]
    cur = reg.cx.execute("INSERT INTO entretiens (empreinte, date, heure, cree_le, maj_le, courrier_id, a_confirmer) "
                         "VALUES (?,?,?,?,?,?,?)", (emp, date or recu.isoformat(), heure, quand, quand, courrier_id,
                                                    int(not ferme)))
    reg.noter(emp, "entretien %s par mail du %s%s" % ("confirmé" if ferme else "proposé", recu.isoformat(), " · rendez-vous lu : %s%s" % (
        date, " " + heure if heure else "") if date else " · date à confirmer"))
    return cur.lastrowid


def reprendre_courriers(reg):
    """Les invitations déjà appliquées avant que les entretiens soient liés aux mails (migration du 17.12)."""
    if not _table_courriers(reg):
        return 0
    n = 0
    for c in reg.cx.execute("SELECT id, recu_le, empreinte, objet, extrait FROM courriers WHERE classe='entretien' "
                            "AND etat='applique' AND empreinte IS NOT NULL ORDER BY recu_le").fetchall():
        if depuis_courrier(reg, c["empreinte"], c["id"], c["recu_le"], "%s\n%s" % (c["objet"] or "", c["extrait"] or "")):
            n += 1
    return n
