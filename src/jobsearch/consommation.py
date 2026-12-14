"""Consommation de l'IA : les jetons de chaque appel au moteur, gardés dans la base.

Chaque tâche confiée à l'IA (évaluation, dossier, retouche, lecture d'une page…) laisse une ligne :
quand, quelle tâche, quel fournisseur et quel modèle, et ses comptes de jetons. Ni le message ni la
réponse ne sont gardés. La page Réglages › Consommation de l'IA en fait le résumé.

Les fournisseurs ne comptent pas l'entrée de la même façon : Claude et Grok donnent à part ce qui
est lu en cache, Codex et Antigravity l'incluent dans l'entrée. Ici, `entree` est toujours le total
lu par le modèle, et `cache_lu` la part de ce total servie par le cache.

Les sessions dans Chrome (formulaires, Indeed) ne rendent pas leurs comptes : elles n'y sont pas.
"""

import datetime as dt
import logging

from .db import Registre

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS consommation (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  quand TEXT NOT NULL,
  tache TEXT NOT NULL,
  fournisseur TEXT,
  modele TEXT,
  entree INTEGER NOT NULL DEFAULT 0,
  cache_lu INTEGER NOT NULL DEFAULT 0,
  cache_cree INTEGER NOT NULL DEFAULT 0,
  sortie INTEGER NOT NULL DEFAULT 0,
  cout_usd REAL
);
CREATE INDEX IF NOT EXISTS consommation_quand ON consommation(quand);
"""

# Fournisseurs dont `input_tokens` compte déjà ce qui est lu en cache (convention OpenAI et Google).
CACHE_INCLUS = frozenset({"codex", "antigravity"})

# Le nom d'une tâche (moteur.Tache.nom) dans les mots de l'application.
LIBELLES = {
    "évaluation": "Évaluation des annonces",
    "dossier": "Dossiers de candidature",
    "retouche": "Retouches du CV et de la lettre",
    "parcours-entretien": "Entretien sur ton parcours",
    "parcours-import": "Import de ton parcours",
    "postes-proposes": "Postes proposés",
    "ce-qui-compte-contexte": "Ce qui compte pour un poste",
    "lecture d'une annonce": "Lecture d'une annonce ajoutée",
    "lecture d'une page carrière": "Lecture des pages carrière",
    "examen d'une source": "Examen d'une source",
}
PERIODES = (("jour", "aujourd'hui", 0), ("semaine", "7 derniers jours", 6), ("mois", "30 derniers jours", 29))


def _schema(reg):
    reg.cx.executescript(SCHEMA)


def _entier(v):
    try:
        return max(0, int(v or 0))
    except (TypeError, ValueError):
        return 0


def comptes(usage, fournisseur):
    """{entree, cache_lu, cache_cree, sortie} d'un `Resultat.usage`, l'entrée toujours totale."""
    u = usage if isinstance(usage, dict) else {}
    entree, lu, cree = (_entier(u.get(k)) for k in
                        ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
    if fournisseur not in CACHE_INCLUS:
        entree += lu + cree
    return {"entree": entree, "cache_lu": min(lu, entree), "cache_cree": cree, "sortie": _entier(u.get("output_tokens"))}


def noter(tache, resultat, fournisseur=None, reg=None, quand=None):
    """Garde les jetons d'un appel. Ne lève jamais : une base occupée ne doit pas faire échouer
    l'évaluation ou le dossier qui vient de réussir."""
    try:
        c = comptes(getattr(resultat, "usage", None), fournisseur)
        if not any(c.values()):
            return False
        cout = getattr(resultat, "cout_usd", None)
        ouvert = reg is None
        reg = reg or Registre()
        try:
            _schema(reg)
            reg.cx.execute(
                "INSERT INTO consommation (quand, tache, fournisseur, modele, entree, cache_lu, cache_cree, sortie, cout_usd) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (quand or dt.datetime.now().isoformat(timespec="seconds"), str(getattr(tache, "nom", "") or "autre")[:80],
                 fournisseur, (getattr(resultat, "modele", None) or "")[:80] or None,
                 c["entree"], c["cache_lu"], c["cache_cree"], c["sortie"],
                 float(cout) if isinstance(cout, (int, float)) else None))
            reg.cx.commit()
        finally:
            if ouvert:
                reg.fermer()
        return True
    except Exception as e:                       # noqa: BLE001 : la mesure ne casse jamais la tâche
        log.warning("consommation non notée : %s", e)
        return False


def libelle(tache):
    if tache.startswith("essai"):
        return "Essais du moteur"
    return LIBELLES.get(tache, tache[:1].upper() + tache[1:])


def _depuis(aujourdhui, jours):
    return (aujourdhui - dt.timedelta(days=jours)).isoformat()


def _somme(reg, depuis, groupe=None):
    cols = "COUNT(*) AS appels, COALESCE(SUM(entree),0) AS entree, COALESCE(SUM(cache_lu),0) AS cache_lu, " \
           "COALESCE(SUM(sortie),0) AS sortie"
    if groupe is None:
        return dict(reg.cx.execute("SELECT %s FROM consommation WHERE quand >= ?" % cols, (depuis,)).fetchone())
    return [dict(r) for r in reg.cx.execute(
        "SELECT %s AS cle, %s FROM consommation WHERE quand >= ? GROUP BY %s ORDER BY entree + sortie DESC" % (groupe, cols, groupe),
        (depuis,))]


def _total(d):
    d["total"] = d["entree"] + d["sortie"]
    return d


def resume(reg, aujourdhui=None):
    """Ce que montre la page : les totaux par période, et sur 30 jours la part de chaque tâche et de
    chaque modèle, les plus gourmands d'abord."""
    _schema(reg)
    aujourdhui = aujourdhui or dt.date.today()
    periodes = [dict(_total(_somme(reg, _depuis(aujourdhui, n))), cle=cle, libelle=lib) for cle, lib, n in PERIODES]
    mois = _depuis(aujourdhui, 29)
    taches = [dict(_total(d), libelle=libelle(d["cle"])) for d in _somme(reg, mois, "tache")]
    modeles = [dict(_total(d), libelle=d["cle"] or "modèle non précisé")
               for d in _somme(reg, mois, "COALESCE(fournisseur,'') || ' · ' || COALESCE(modele,'')")]
    for m in modeles:
        f, _, nom = m["libelle"].partition(" · ")
        m["libelle"] = " · ".join(x for x in (f.capitalize(), nom) if x) or "modèle non précisé"
    return {"periodes": periodes, "taches": taches, "modeles": modeles,
            "vide": not reg.cx.execute("SELECT 1 FROM consommation LIMIT 1").fetchone()}

