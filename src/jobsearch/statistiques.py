"""Les statistiques des candidatures : ce que disent les candidatures envoyées, en chiffres.

Elles ne s'ouvrent qu'à partir de SEUIL candidatures envoyées : avant, un taux de réponse ou un délai
médian ne dirait rien. Tout se lit dans le registre (statut, date d'envoi, date de réponse, source,
canal) ; rien n'est écrit, rien ne part vers l'IA.
"""

import datetime as dt
import statistics

from .db import ENVOYEES

SEUIL = 5                    # candidatures envoyées avant que les statistiques s'ouvrent
SEMAINES = 8                 # le rythme montre les huit dernières semaines, celle-ci comprise
REPONDUES = ("entretien", "offre", "refus")
ENTRETIENS = ("entretien", "offre")


def _date(s):
    """La date (AAAA-MM-JJ) d'une valeur du registre, ou None si elle est absente ou illisible."""
    try:
        return dt.date.fromisoformat(str(s or "")[:10])
    except ValueError:
        return None


def _taux(n, sur):
    return round(100 * n / sur) if sur else None


def nombre_envoyees(reg):
    """Le nombre de candidatures envoyées (envoyée, entretien, offre ou refus)."""
    return reg.cx.execute("SELECT COUNT(*) FROM annonces WHERE statut IN (%s)" % ",".join("?" * len(ENVOYEES)),
                          ENVOYEES).fetchone()[0]


def ouvertes(reg):
    return nombre_envoyees(reg) >= SEUIL


def etat(reg):
    """{"ouvertes", "envoyees", "seuil", "manque"} : ce qu'il faut pour le menu et la page fermée."""
    n = nombre_envoyees(reg)
    return {"ouvertes": n >= SEUIL, "envoyees": n, "seuil": SEUIL, "manque": max(SEUIL - n, 0)}


def _repondue(f):
    return f["statut"] in REPONDUES or bool(f.get("reponse_le"))


def _groupe(fiches, cle):
    """Une ligne par valeur de `cle` (liste ou texte) : envoyées, réponses, entretiens et taux."""
    lignes = {}
    for f in fiches:
        valeurs = cle(f) or ["inconnue"]
        for v in valeurs:
            l = lignes.setdefault(v, {"nom": v, "envoyees": 0, "reponses": 0, "entretiens": 0})
            l["envoyees"] += 1
            l["reponses"] += _repondue(f)
            l["entretiens"] += f["statut"] in ENTRETIENS
    for l in lignes.values():
        l["taux_reponse"] = _taux(l["reponses"], l["envoyees"])
        l["taux_entretien"] = _taux(l["entretiens"], l["envoyees"])
    return sorted(lignes.values(), key=lambda l: (-l["envoyees"], l["nom"]))


def _rythme(fiches, aujourdhui):
    """Les SEMAINES dernières semaines (du lundi au dimanche), la plus ancienne d'abord."""
    lundi = aujourdhui - dt.timedelta(days=aujourdhui.weekday())
    debuts = [lundi - dt.timedelta(weeks=i) for i in range(SEMAINES - 1, -1, -1)]
    comptes = dict.fromkeys(debuts, 0)
    for f in fiches:
        d = _date(f.get("postulee_le"))
        if d and debuts[0] <= d <= aujourdhui:
            comptes[d - dt.timedelta(days=d.weekday())] += 1
    plus_haut = max(comptes.values()) or 1
    return [{"debut": d.isoformat(), "n": n, "part": round(100 * n / plus_haut), "en_cours": d == lundi}
            for d, n in comptes.items()]


def calculer(reg, aujourdhui=None):
    """Les chiffres de la page Statistiques, ou None tant qu'elle est fermée."""
    aujourdhui = aujourdhui or dt.date.today()
    fiches = reg.liste(ENVOYEES, ordre="postulee_le")
    n = len(fiches)
    if n < SEUIL:
        return None
    reponses = sum(_repondue(f) for f in fiches)
    entretiens = sum(f["statut"] in ENTRETIENS for f in fiches)
    offres = sum(f["statut"] == "offre" for f in fiches)
    refus = sum(f["statut"] == "refus" for f in fiches)
    delais = []
    for f in fiches:
        envoi, reponse = _date(f.get("postulee_le")), _date(f.get("reponse_le"))
        if envoi and reponse and reponse >= envoi:
            delais.append((reponse - envoi).days)
    return {
        "envoyees": n,
        "reponses": reponses, "taux_reponse": _taux(reponses, n),
        "entretiens": entretiens, "taux_entretien": _taux(entretiens, n),
        "offres": offres, "refus": refus, "en_attente": n - reponses,
        "delai_median": round(statistics.median(delais)) if delais else None,
        "rythme": _rythme(fiches, aujourdhui),
        "par_source": _groupe(fiches, lambda f: f.get("sources")),
        "par_canal": _groupe([f for f in fiches if f.get("canal_envoi")], lambda f: [f["canal_envoi"]]),
    }
