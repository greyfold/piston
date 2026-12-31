"""Retouches : la personne commente son CV ou sa lettre, l'IA les reprend, et l'application apprend.

La personne sélectionne un passage dans l'aperçu et le commente, ou fait un commentaire sur la pièce entière.
Chaque commentaire part aussitôt dans la file du dossier : un seul est traité à la fois (chacun part de la
version laissée par le précédent), les autres attendent ; un résultat qui arrive remonte en tête, non lu. Chacun
dit ce qu'il faut changer, et de préférence pourquoi : c'est ce qui apprend le plus. L'IA réécrit la pièce en ne
touchant qu'à ce que les commentaires visent, sous les règles absolues du dossier (rien d'inventé, format figé, guides de
Harvard), dit ce qu'elle a changé et pourquoi, ce qu'elle a refusé de faire, et propose une préférence générale
à retenir pour les dossiers suivants.

L'application ne la croit pas sur parole : le document doit garder son format, les passages qu'elle dit avoir
changés sont vérifiés mot pour mot, l'écart réel est calculé ici (difflib), puis le dossier est rendu et
contrôlé à nouveau (`dossier.finir`) ; un contrôle qui passait et échoue après la retouche est signalé.

La personne tranche ensuite : garder la retouche ou revenir à la version d'avant, retenir la préférence ou
non (elle peut la reformuler). Tout est journalisé dans la table `retouches` : demande, explication,
changements, écart, contrôles avant et après, décision, préférence. Les préférences retenues entrent dans la
demande de chaque pièce des dossiers suivants (`bloc_preferences`), et se gèrent dans Réglages › Préférences
d'écriture.

La personne peut aussi écrire elle-même dans la pièce (`modifier`) : le Word et le PDF sont refaits à partir du
Markdown, et la modification entre dans l'historique des retouches, avec sa version d'avant.
"""

import datetime as dt
import difflib
import hashlib
import json
import re
import threading
import unicodedata
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from . import evaluation, moteur, profil
from .db import Registre, maintenant

SCHEMA = """
CREATE TABLE IF NOT EXISTS retouches (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  empreinte TEXT NOT NULL, piece TEXT NOT NULL,
  passage TEXT DEFAULT '', demande TEXT NOT NULL, pourquoi TEXT DEFAULT '',
  etat TEXT NOT NULL, cree_le TEXT NOT NULL, fini_le TEXT, decide_le TEXT,
  version_avant TEXT, empreinte_apres TEXT,
  resume TEXT DEFAULT '', changements TEXT DEFAULT '[]', refus TEXT DEFAULT '', ecart TEXT DEFAULT '[]',
  ampleur REAL, faits_nouveaux TEXT DEFAULT '[]', alertes TEXT DEFAULT '[]',
  dossier_avant TEXT DEFAULT '{}', controles_avant TEXT DEFAULT '[]', controles_apres TEXT DEFAULT '[]',
  couverture_avant INTEGER, couverture_apres INTEGER,
  lecon TEXT DEFAULT '', portee TEXT DEFAULT 'annonce', lecon_active INTEGER DEFAULT 0,
  erreur TEXT, commentaires TEXT DEFAULT '[]', lu_le TEXT, version_apres TEXT
);
CREATE INDEX IF NOT EXISTS retouches_empreinte ON retouches(empreinte);
"""

PIECES = {"cv": ("CV.md", "CV"), "lettre": ("Lettre.md", "lettre")}
# en_attente : dans la file du dossier ; en_cours : l'IA travaille ; a_valider : la personne tranche ; gardee /
# annulee : tranché ; sans_effet : l'IA n'a rien changé (demande refusée ou déjà satisfaite) ; echec : rien n'a
# changé, l'erreur est notée. Un résultat (a_valider, sans_effet, echec) est « non lu » tant que `lu_le` est vide.
# manuelle : la personne a modifié la pièce elle-même (`modifier`), rien à trancher.
ETATS = ("en_attente", "en_cours", "a_valider", "gardee", "annulee", "sans_effet", "echec", "manuelle")
FINIS = ("a_valider", "sans_effet", "echec")
LIBELLES_ETAT = {"en_attente": "en attente", "en_cours": "en cours", "a_valider": "à valider", "gardee": "gardée", "annulee": "annulée",
                 "sans_effet": "sans effet", "echec": "échec", "manuelle": "à la main"}
DEMANDE_MAX, PASSAGE_MAX, POURQUOI_MAX, LECON_MAX = 2000, 2000, 1000, 300
PIECE_MAX = 40000             # caractères d'une pièce modifiée à la main
FILE_MAX = 15                # commentaires en attente sur un dossier
ATTENTE_DOSSIER_S = 10        # la file attend qu'un dossier en préparation (Refaire, mots-clés) soit fini…
ATTENTE_DOSSIER_MAX = 180     # … au plus 30 minutes
PREFERENCES_MAX = 25          # préférences par pièce envoyées à l'IA, les plus récentes d'abord
AMPLEUR_ALERTE = 0.4          # part des lignes changées au-delà de laquelle une retouche ciblée est signalée

# Aucun montant de salaire ne part vers l'IA ni n'entre dans les journaux (règle de l'application) : une
# demande qui parle de salaire avec un nombre est refusée avant tout appel. Un budget ou un chiffre d'affaires
# (« budget de CHF 2 mio ») reste permis : c'est un résultat du CV.
_SALAIRE = r"(?:salaires?|salary|salaries|gehalt|geh[aä]lter|lohn|l[oö]hne|stipendio|r[ée]mun[ée]rations?|pr[ée]tentions?)"
_MONTANT = re.compile(r"(?i)\b%s\b[^.\n]{0,40}\d|\d[^.\n]{0,40}\b%s\b" % (_SALAIRE, _SALAIRE))


class RetoucheImpossible(Exception):
    """La retouche ne peut pas se faire ou se trancher ; le message se lit tel quel par la personne."""


class Changement(BaseModel):
    avant: str = Field(description="le passage d'origine, copié mot pour mot du document reçu ; vide pour un ajout")
    apres: str = Field(description="le nouveau passage, copié mot pour mot du document rendu ; vide pour une suppression")
    raison: str = Field(description="pourquoi ce changement répond à la demande, en une phrase")


class Lecon(BaseModel):
    texte: str = Field(description="la préférence de la personne que cette demande révèle, en une phrase à "
                                   "l'impératif, valable pour d'autres annonces, sans nom d'employeur, de poste ni "
                                   "d'annonce ; vide si la demande ne vaut que pour cette annonce")
    portee: Literal["generale", "annonce"] = Field(description="generale si elle vaut pour les prochains dossiers")


class Reponse(BaseModel):
    document: str = Field(description="la pièce entière après la retouche, au même format que reçue")
    resume: str = Field(description="ce qui a changé, en une ou deux phrases adressées à la personne (tutoiement)")
    changements: list[Changement] = Field(description="chaque passage modifié, ajouté ou retiré")
    refus: str = Field(description="ce qui n'a pas été appliqué et pourquoi (invention, règle du CV, contradiction) ; "
                                   "vide si tout l'a été")
    lecon: Lecon = Field(description="la préférence générale la plus utile que révèlent les commentaires")
    faits_nouveaux: list[str] = Field(description="les faits apportés par la demande qui ne figurent ni dans le "
                                                  "profil ni dans les preuves (un résultat, un outil, une mission) ; "
                                                  "vide sinon")


CONSIGNE = """%(prenom)s a relu %(la_piece)s de son dossier et l'a commenté : un ou plusieurs commentaires, chacun sur un passage cité ou sur la pièce entière. Tu réécris la pièce pour répondre à chacun, avec la plus grande exigence de qualité :
- Tu ne changes que ce que les commentaires visent. Tout le reste reste identique, mot pour mot : structure, ordre, puces, format des dates, mise en forme. Un commentaire vague (« plus percutant ») se traduit en changements précis et peu nombreux, là où ils servent le plus l'annonce.
- Si un passage est cité, c'est lui qu'il faut changer. Il a été sélectionné dans l'aperçu du Word ou du PDF : la mise en forme, les puces, les retours et les coupures de ligne peuvent différer de la pièce reçue. S'il n'a pas été retrouvé, prends le passage le plus proche et dis-le dans le résumé.
- Rien d'inventé. Ce que %(prenom)s affirme dans ses commentaires est vrai et peut s'écrire ; tout fait qui n'est ni dans les commentaires, ni dans le profil, ni dans les preuves est interdit. Un fait apporté par un commentaire et absent du profil va aussi dans « faits_nouveaux ».
- Les règles du dossier restent absolues, même si un commentaire les contredit : la partie contraire n'est pas appliquée et s'explique dans « refus », le reste l'est. Deux commentaires qui se contredisent : le plus précis l'emporte, et tu le dis dans « refus ».
- Les commentaires présents priment sur une préférence passée qui les contredit.
- Avant de répondre, relis la pièce entière comme le recruteur de cette annonce : la retouche doit l'améliorer, sans répétition, sans rupture de ton ni de format ; corrige ce que la retouche aurait abîmé autour d'elle.
- « changements » : chaque passage avant et après, copiés mot pour mot, avec la raison. « lecon » : la préférence générale la plus utile que révèlent les commentaires et leurs explications (comme « Toujours chiffrer la taille des équipes dirigées »), jamais une consigne propre à cette annonce ; portée « annonce » si elle ne vaut que pour elle.

%(regles)s"""

FORMAT_LETTRE = """La lettre reçue commence par une note de travail, puis une ligne « --- », puis la lettre : rends ce même format, la note mise à jour si l'anecdote change."""


def _schema(reg):
    reg.cx.executescript(SCHEMA)
    colonnes = {r[1] for r in reg.cx.execute("PRAGMA table_info(retouches)")}
    for nom, genre in (("commentaires", "TEXT DEFAULT '[]'"), ("lu_le", "TEXT"), ("version_apres", "TEXT")):
        if nom not in colonnes:                     # base d'avant les commentaires sur l'aperçu
            reg.cx.execute("ALTER TABLE retouches ADD COLUMN %s %s" % (nom, genre))


def _normaliser(t):
    """Pour retrouver un passage copié depuis l'aperçu : sans mise en forme Markdown, accents ni casse, les
    espaces et retours à la ligne ramenés à un seul."""
    t = unicodedata.normalize("NFKD", t or "")
    t = "".join(ch for ch in t if not unicodedata.combining(ch))
    t = re.sub(r"(?m)^\s*(?:#{1,6}|[-*+•])\s+", " ", t)
    t = re.sub(r"[*_`|]", " ", t).replace("’", "'")
    return re.sub(r"\s+", " ", t).strip().lower()


def _compact(t):
    """Les lettres et les chiffres seuls : un passage sélectionné dans un PDF garde les traits d'union de fin de
    ligne et perd parfois une espace."""
    return re.sub(r"[\W_]+", "", _normaliser(t))


def contient(document, passage):
    """Vrai si `passage` figure dans `document`, mise en forme, espaces et ponctuation ignorés."""
    p = _normaliser(passage)
    if not p:
        return False
    if p in _normaliser(document):
        return True
    c = _compact(passage)
    return len(c) >= 12 and c in _compact(document)


def montant_salaire(texte):
    """Vrai si le texte parle de salaire avec un nombre."""
    return bool(_MONTANT.search(texte or ""))


def _empreinte(texte):
    return hashlib.sha256((texte or "").encode("utf-8")).hexdigest()[:16]


def ecart(avant, apres):
    """L'écart réel entre deux versions, calculé ici : [{"avant": [lignes], "apres": [lignes]}] et la part des
    lignes touchées (0 à 1)."""
    a = [l for l in (avant or "").splitlines()]
    b = [l for l in (apres or "").splitlines()]
    blocs, touchees = [], 0
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        retire = [l for l in a[i1:i2] if l.strip()]
        ajoute = [l for l in b[j1:j2] if l.strip()]
        if retire or ajoute:
            blocs.append({"avant": retire, "apres": ajoute})
            touchees += max(len(retire), len(ajoute))
    total = max(len([l for l in a if l.strip()]), 1)
    return blocs, min(touchees / total, 1.0)


def _structure(piece, texte):
    """Ce qui ne doit pas changer d'une version à l'autre : les titres de section du CV, la séparation entre
    la note de travail et la lettre."""
    if piece == "cv":
        return [l.strip() for l in texte.splitlines() if re.match(r"^#{1,2} ", l)][2:]     # nom et titre à part
    return ["---"] if re.search(r"(?m)^---\s*$", texte) else []


# --- Préférences apprises ------------------------------------------------------------------


def preferences(reg, piece=None, actives=True):
    """Les préférences retenues (ou toutes, `actives=False`), les plus récentes d'abord."""
    _schema(reg)
    q = "SELECT r.*, a.entreprise, a.titre FROM retouches r LEFT JOIN annonces a ON a.empreinte = r.empreinte " \
        "WHERE r.lecon != ''"
    args = []
    if actives:
        q += " AND r.lecon_active = 1"
    else:
        q += " AND r.etat IN ('gardee', 'annulee')"
    if piece:
        q += " AND r.piece = ?"
        args.append(piece)
    return [dict(r) for r in reg.cx.execute(q + " ORDER BY COALESCE(r.decide_le, r.cree_le) DESC, r.id DESC", args)]


def bloc_preferences(reg, piece):
    """Le bloc des préférences d'une pièce, ajouté à la demande faite à l'IA ; vide s'il n'y en a pas."""
    vues, lignes = set(), []
    for p in preferences(reg, piece):
        cle = _normaliser(p["lecon"])
        if cle in vues:
            continue
        vues.add(cle)
        lignes.append("- %s%s" % (p["lecon"], " (explication : %s)" % p["pourquoi"] if p["pourquoi"] else ""))
        if len(lignes) >= PREFERENCES_MAX:
            break
    if not lignes:
        return ""
    return ("<preferences_apprises piece=\"%s\">\nCe que %s a demandé en retouchant ses dossiers précédents. Applique "
            "ces préférences, sauf si elles contredisent les règles du dossier ou cette annonce.\n%s\n"
            "</preferences_apprises>") % (piece, profil.prenom(), "\n".join(lignes))


RETOUCHES_DU_DOSSIER_MAX = 20     # retouches d'un dossier reprises quand il est refait, les plus anciennes d'abord


def bloc_du_dossier(reg, emp, piece):
    """Les retouches que la personne a faites sur ce dossier-ci et n'a pas annulées (gardées, ou encore à
    valider : la pièce les contient), pour qu'un dossier refait, raccourci ou révisé ne les perde pas.
    Les faits qu'elles apportent sont donnés comme vrais. Vide s'il n'y en a pas."""
    _schema(reg)
    rs = [_lue(r) for r in reg.cx.execute(
        "SELECT * FROM retouches WHERE empreinte=? AND piece=? AND etat IN ('gardee', 'a_valider') ORDER BY id",
        (emp, piece))][-RETOUCHES_DU_DOSSIER_MAX:]
    lignes, faits = [], []
    for r in rs:
        for c in r["commentaires"]:
            texte = re.sub(r"\s+", " ", c.get("texte") or "").strip()
            if not texte:
                continue
            passage = re.sub(r"\s+", " ", c.get("passage") or "").strip()
            lignes.append("- « %s »%s" % (texte, " (sur le passage : « %s »)" % passage[:300] if passage else ""))
        if r.get("pourquoi"):
            lignes.append("  Pourquoi : %s" % re.sub(r"\s+", " ", r["pourquoi"]).strip())
        if r.get("resume"):
            lignes.append("  Appliqué ainsi : %s" % re.sub(r"\s+", " ", r["resume"]).strip())
        faits += [x for x in r["faits_nouveaux"] if x not in faits]
    if not lignes:
        return ""
    bloc = ("<retouches_du_dossier piece=\"%s\">\nCe que %s a demandé en retouchant %s de ce dossier-ci, et gardé. "
            "La nouvelle version doit toutes les respecter, sans qu'on ait à les redemander, sauf si elles "
            "contredisent les règles du dossier ; les passages cités viennent d'une version précédente.\n%s"
            % (piece, profil.prenom(), "le CV" if piece == "cv" else "la lettre", "\n".join(lignes)))
    if faits:
        bloc += ("\nFaits affirmés par %s dans ces retouches, vrais et utilisables :\n%s"
                 % (profil.prenom(), "\n".join("- %s" % x for x in faits)))
    return bloc + "\n</retouches_du_dossier>"


def consignes_apprises(reg, piece, emp=None):
    """Ce que les retouches apprennent à une nouvelle écriture d'une pièce : les retouches de ce dossier-ci
    (s'il est donné), puis les préférences retenues pour tous les dossiers."""
    blocs = [bloc_du_dossier(reg, emp, piece) if emp else "", bloc_preferences(reg, piece)]
    return "\n\n".join(b for b in blocs if b)


def integrer_au_dossier_refait(reg, emp):
    """Le dossier est refait : les retouches encore à valider y sont reprises (`bloc_du_dossier`), elles
    deviennent gardées. Les revenir en arrière n'aurait plus de sens : leur version d'avant est remplacée."""
    _schema(reg)
    n = reg.cx.execute("UPDATE retouches SET etat='gardee', decide_le=?, lu_le=COALESCE(lu_le, ?) "
                       "WHERE empreinte=? AND etat='a_valider'", (maintenant(), maintenant(), emp)).rowcount
    if n:
        reg.noter(emp, "dossier refait · %d retouche(s) à valider reprise(s) et gardée(s)" % n)
    return n


def activer(reg, ident, actif):
    """Retient ou écarte une préférence (Réglages › Préférences d'écriture)."""
    _schema(reg)
    r = lire(reg, ident)
    if not r or not r["lecon"] or r["etat"] not in ("gardee", "annulee"):
        raise RetoucheImpossible("préférence introuvable")
    reg.cx.execute("UPDATE retouches SET lecon_active=? WHERE id=?", (int(bool(actif)), ident))
    reg.commit()


# --- Lecture -------------------------------------------------------------------------------


def _lue(r):
    d = dict(r)
    for k in ("changements", "ecart", "faits_nouveaux", "alertes", "controles_avant", "controles_apres",
              "commentaires"):
        d[k] = json.loads(d.get(k) or "[]")
    if not d["commentaires"] and d.get("demande"):  # retouche d'avant les commentaires : une seule demande
        d["commentaires"] = [{"passage": d.get("passage") or "", "texte": d["demande"]}]
    d["dossier_avant"] = json.loads(d.get("dossier_avant") or "{}")
    d["libelle_etat"] = LIBELLES_ETAT.get(d["etat"], d["etat"])
    d["non_lu"] = d["etat"] in FINIS and not d.get("lu_le")
    d["nom_piece"] = PIECES.get(d["piece"], ("", d["piece"]))[1]
    return d


def lire(reg, ident):
    _schema(reg)
    r = reg.cx.execute("SELECT * FROM retouches WHERE id=?", (ident,)).fetchone()
    return _lue(r) if r else None


def du_dossier(reg, emp):
    """Les retouches d'un dossier, la plus récente d'abord ; une « en cours » morte (tableau de bord redémarré)
    se lit « échec »."""
    _schema(reg)
    from . import dossier
    d = dossier.etat(reg, emp)
    rs = [_lue(r) for r in reg.cx.execute("SELECT * FROM retouches WHERE empreinte=? ORDER BY id DESC", (emp,))]
    for r in rs:
        if r["etat"] == "en_cours" and (not d or d["etat"] != "en_cours"):
            r["etat"], r["libelle_etat"] = "echec", LIBELLES_ETAT["echec"]
            r["erreur"] = r.get("erreur") or "tâche arrêtée"
    return rs


def file_affichee(rs):
    """Les retouches d'un dossier rangées pour la colonne : les résultats à voir en tête (le plus récent
    d'abord), puis celle en cours, puis la file dans son ordre ; le reste en historique."""
    resultats = sorted((r for r in rs if r["etat"] == "a_valider" or r["non_lu"]),
                       key=lambda r: (r.get("fini_le") or "", r["id"]), reverse=True)
    vus = {r["id"] for r in resultats}
    return {"resultats": resultats,
            "en_cours": [r for r in rs if r["etat"] == "en_cours"],
            "attente": sorted((r for r in rs if r["etat"] == "en_attente"), key=lambda r: r["id"]),
            "passees": [r for r in rs if r["id"] not in vus and r["etat"] not in ("en_cours", "en_attente")]}


def cle_suivi(rs):
    """Ce qui change quand une retouche du dossier change d'état : la page se met à jour quand elle change."""
    return ",".join("%d:%s" % (r["id"], r["etat"]) for r in sorted(rs, key=lambda r: r["id"]))


# --- Retouche ------------------------------------------------------------------------------


def verifier_demande(piece, demande, passage="", pourquoi=""):
    """Les champs de la demande, nettoyés ; lève RetoucheImpossible avec ce qu'il faut corriger."""
    if piece not in PIECES:
        raise RetoucheImpossible("choisis le CV ou la lettre")
    demande, passage, pourquoi = ((x or "").strip() for x in (demande, passage, pourquoi))
    if not demande:
        raise RetoucheImpossible("dis ce qu'il faut changer")
    for valeur, n, nom in ((demande, DEMANDE_MAX, "la demande"), (passage, PASSAGE_MAX, "le passage"),
                           (pourquoi, POURQUOI_MAX, "l'explication")):
        if len(valeur) > n:
            raise RetoucheImpossible("%s dépasse %d caractères" % (nom, n))
    if any(montant_salaire(x) for x in (demande, passage, pourquoi)):
        raise RetoucheImpossible("pas de montant de salaire dans une retouche : l'application n'en envoie jamais à l'IA")
    return piece, demande, passage, pourquoi


def _dossier_pret(reg, emp, piece):
    """Le dossier dont on retouche une pièce ; lève RetoucheImpossible s'il n'existe pas, est en préparation
    ou n'a pas cette pièce."""
    from . import dossier
    f, d = reg.get(emp), dossier.etat(reg, emp)
    if not f or not d:
        raise RetoucheImpossible("dossier introuvable")
    if d["etat"] in dossier.EN_PREPARATION:
        raise RetoucheImpossible("le dossier est déjà en préparation : attends qu'il soit fini")
    if not (Path(d["chemin"]) / PIECES[piece][0]).exists():
        raise RetoucheImpossible("ce dossier n'a pas de %s à retoucher" % PIECES[piece][1])
    return d


def _resume_demande(commentaires):
    """La colonne `demande` d'une retouche à plusieurs commentaires : leurs textes à la suite (journal,
    historique)."""
    return " · ".join(c["texte"] for c in commentaires)[:DEMANDE_MAX]


def _mettre_en_cours(reg, emp, piece, d, ident=None, ligne=None):
    """La retouche `ident` (en attente), ou une nouvelle faite de `ligne`, part : le dossier passe « en cours »
    (rien d'autre ne le touche pendant ce temps). Les retouches encore à valider le restent : celle-ci part de
    la version actuelle."""
    maintenant_ = maintenant()
    avant = (json.dumps({k: d.get(k) for k in ("etat", "etape", "erreur")}, ensure_ascii=False),
             json.dumps(d.get("controles") or [], ensure_ascii=False), d.get("couverture"))
    if ident is None:
        ident = reg.cx.execute(
            "INSERT INTO retouches (empreinte, piece, passage, demande, pourquoi, commentaires, etat, cree_le, "
            "dossier_avant, controles_avant, couverture_avant) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (emp, piece) + ligne + ("en_cours", maintenant_) + avant).lastrowid
    else:
        reg.cx.execute("UPDATE retouches SET etat='en_cours', dossier_avant=?, controles_avant=?, "
                       "couverture_avant=? WHERE id=?", avant + (ident,))
    reg.cx.execute("UPDATE dossiers SET etat='en_cours', debut=?, erreur=NULL, etape=? WHERE empreinte=?",
                   (maintenant_, "retouche %s" % ("du CV" if piece == "cv" else "de la lettre"), emp))
    reg.commit()
    return ident


def demarrer(reg, emp, piece, demande, passage="", pourquoi=""):
    """Une retouche d'un seul commentaire, qui part tout de suite, hors de la file ; rend son identifiant."""
    _schema(reg)
    piece, demande, passage, pourquoi = verifier_demande(piece, demande, passage, pourquoi)
    d = _dossier_pret(reg, emp, piece)
    commentaires = json.dumps([{"passage": passage, "texte": demande}], ensure_ascii=False)
    return _mettre_en_cours(reg, emp, piece, d, ligne=(passage, demande, pourquoi, commentaires))


# --- File des commentaires -----------------------------------------------------------------


def en_retouche(d):
    """Vrai si le dossier est « en cours » à cause d'une retouche (et non d'une préparation complète)."""
    return bool(d) and d["etat"] == "en_cours" and (d.get("etape") or "").startswith("retouche")


def commenter(reg, emp, piece, texte, passage=""):
    """Met un commentaire dans la file du dossier ; il part dès que ceux d'avant sont traités (`lancer_file`).
    Rend son identifiant."""
    from . import dossier
    _schema(reg)
    piece, texte, passage, _ = verifier_demande(piece, texte, passage)
    f, d = reg.get(emp), dossier.etat(reg, emp)
    if not f or not d:
        raise RetoucheImpossible("dossier introuvable")
    if d["etat"] in dossier.EN_PREPARATION and not en_retouche(d):
        raise RetoucheImpossible("le dossier est en préparation : attends qu'il soit fini")
    if not (Path(d["chemin"]) / PIECES[piece][0]).exists():
        raise RetoucheImpossible("ce dossier n'a pas de %s à retoucher" % PIECES[piece][1])
    attente = reg.cx.execute("SELECT COUNT(*) FROM retouches WHERE empreinte=? AND etat='en_attente'",
                             (emp,)).fetchone()[0]
    if attente >= FILE_MAX:
        raise RetoucheImpossible("%d commentaires attendent déjà : laisse l'IA avancer" % FILE_MAX)
    cur = reg.cx.execute(
        "INSERT INTO retouches (empreinte, piece, passage, demande, commentaires, etat, cree_le) VALUES (?,?,?,?,?,?,?)",
        (emp, piece, passage, texte, json.dumps([{"passage": passage, "texte": texte}], ensure_ascii=False),
         "en_attente", maintenant()))
    reg.commit()
    return cur.lastrowid


def retirer(reg, emp, ident):
    """Retire un commentaire de la file avant que l'IA ne le prenne."""
    _schema(reg)
    n = reg.cx.execute("DELETE FROM retouches WHERE id=? AND empreinte=? AND etat='en_attente'", (ident, emp)).rowcount
    reg.commit()
    if not n:
        raise RetoucheImpossible("ce commentaire est déjà en cours ou n'existe plus")


def marquer_lu(reg, emp, ident):
    """La personne a ouvert le résultat d'une retouche : il n'est plus « non lu »."""
    _schema(reg)
    reg.cx.execute("UPDATE retouches SET lu_le=? WHERE id=? AND empreinte=? AND lu_le IS NULL AND etat IN (%s)"
                   % ",".join("?" * len(FINIS)), (maintenant(), ident, emp) + FINIS)
    reg.commit()


def suivante(reg, emp):
    """Le prochain commentaire de la file, mis en route ; None si la file est vide. Lève DossierOccupe si le
    dossier est en préparation : la file attend."""
    from . import dossier
    _schema(reg)
    r = reg.cx.execute("SELECT id, piece FROM retouches WHERE empreinte=? AND etat='en_attente' ORDER BY id LIMIT 1",
                       (emp,)).fetchone()
    if not r:
        return None
    d = dossier.etat(reg, emp)
    if d and d["etat"] in dossier.EN_PREPARATION:
        raise DossierOccupe()
    try:
        d = _dossier_pret(reg, emp, r["piece"])
    except RetoucheImpossible as e:                 # dossier effacé, pièce disparue : ce commentaire échoue
        reg.cx.execute("UPDATE retouches SET etat='echec', fini_le=?, erreur=? WHERE id=?", (maintenant(), str(e), r["id"]))
        reg.commit()
        return suivante(reg, emp)
    return _mettre_en_cours(reg, emp, r["piece"], d, ident=r["id"])


def traiter_file(reg, emp, c=None, prevenir=True):
    """Traite les commentaires du dossier un par un, dans l'ordre ; rend [(identifiant, état final)]. Lève
    DossierOccupe si le dossier est en préparation."""
    faits = []
    while True:
        ident = suivante(reg, emp)
        if ident is None:
            return faits
        try:
            fin = retoucher(reg, ident, c)
        except Exception:
            fin = "echec"                         # l'erreur est notée sur la retouche
        faits.append((ident, fin))
        if prevenir:
            _prevenir(reg, emp, ident, fin)


class DossierOccupe(Exception):
    """Le dossier est en préparation (Refaire, mots-clés) : la file attend qu'il soit fini."""


_TRAVAILLEURS = {}
_VERROU = threading.Lock()


def lancer_file(emp):
    """Lance en arrière-plan le traitement de la file du dossier, s'il ne tourne pas déjà."""
    with _VERROU:
        t = _TRAVAILLEURS.get(emp)
        if t and t.is_alive():
            return t

        def tache():
            import time
            r = Registre()
            try:
                for _ in range(ATTENTE_DOSSIER_MAX):
                    try:
                        traiter_file(r, emp)
                        return
                    except DossierOccupe:
                        time.sleep(ATTENTE_DOSSIER_S)
            finally:
                r.fermer()
                with _VERROU:
                    if _TRAVAILLEURS.get(emp) is threading.current_thread():
                        del _TRAVAILLEURS[emp]
                # Un commentaire arrivé juste après la dernière lecture de la file : on repart.
                r2 = Registre()
                try:
                    _schema(r2)
                    reste = r2.cx.execute("SELECT 1 FROM retouches WHERE empreinte=? AND etat='en_attente' LIMIT 1",
                                          (emp,)).fetchone()
                except Exception:
                    reste = None
                finally:
                    r2.fermer()
                if reste:
                    lancer_file(emp)
        t = threading.Thread(target=tache, name="retouches-%s" % emp[:12], daemon=True)
        _TRAVAILLEURS[emp] = t
        t.start()
        return t


def reprendre(reg):
    """Au démarrage du tableau de bord : une retouche « en cours » est morte avec lui (le document reprend sa
    version d'avant, le dossier son état), puis les files qui attendaient repartent."""
    from . import dossier
    _schema(reg)
    for r in reg.cx.execute("SELECT * FROM retouches WHERE etat='en_cours'").fetchall():
        r = _lue(r)
        d = dossier.etat(reg, r["empreinte"])
        if d:
            chemin = Path(d["chemin"])
            fichier = chemin / PIECES[r["piece"]][0]
            sauvegarde = chemin / ("%s.avant-retouche-%d.md" % (fichier.stem, r["id"]))
            if sauvegarde.is_file():
                fichier.write_text(sauvegarde.read_text(encoding="utf-8"), encoding="utf-8")
                try:
                    dossier.finir(reg, r["empreinte"])
                except Exception:
                    pass
            if d["etat"] in ("en_cours", "interrompu"):
                _remettre(reg, r["empreinte"], dict(d, **r["dossier_avant"]))
        reg.cx.execute("UPDATE retouches SET etat='echec', fini_le=?, erreur=? WHERE id=?",
                       (maintenant(), "tâche arrêtée (tableau de bord redémarré)", r["id"]))
    reg.commit()
    emps = [x[0] for x in reg.cx.execute("SELECT DISTINCT empreinte FROM retouches WHERE etat='en_attente'")]
    for emp in emps:
        lancer_file(emp)
    return emps


def _consigne(piece):
    from . import dossier
    v = dossier._valeurs()
    regles = dossier.HARVARD if piece == "cv" else dossier.HARVARD_LETTRE + "\n\n" + FORMAT_LETTRE
    return CONSIGNE % {"prenom": v["prenom"], "la_piece": "son CV" if piece == "cv" else "sa lettre",
                       "regles": regles}


def _message(reg, f, r, document, chemin):
    """L'annonce, l'analyse (l'angle retenu), la lettre ou le CV à côté pour la cohérence, la pièce à retoucher,
    les préférences déjà apprises, puis la demande."""
    from . import dossier
    autour = {}
    for nom, fichier in (("analyse", "Analyse.md"), ("cv", "CV.md") if r["piece"] == "lettre" else ("", "")):
        if nom and (chemin / fichier).exists():
            autour[nom] = (chemin / fichier).read_text(encoding="utf-8")
    autour["%s_a_retoucher" % r["piece"]] = document
    blocs = [dossier._donnees(f, None, autour)]
    prefs = bloc_preferences(reg, r["piece"])
    if prefs:
        blocs.append(prefs)
    plusieurs = len(r["commentaires"]) > 1
    demande = ["<commentaires>"] if plusieurs else []
    for i, c in enumerate(r["commentaires"], 1):
        if plusieurs:
            demande.append("<commentaire n=\"%d\">" % i)
        demande += ["<demande>", c["texte"], "</demande>"]
        if c.get("passage"):
            retrouve = contient(document, c["passage"])
            demande += ["<passage_cite retrouve=\"%s\">" % ("oui" if retrouve else "non, à rapprocher"),
                        c["passage"], "</passage_cite>"]
        if plusieurs:
            demande.append("</commentaire>")
    if plusieurs:
        demande.append("</commentaires>")
    if r["pourquoi"]:
        demande += ["<pourquoi>", r["pourquoi"], "</pourquoi>"]
    blocs.append("\n".join(demande))
    return "\n\n".join(blocs)


def _verifier_reponse(piece, avant, rep):
    """Le document rendu par l'IA, rendu sûr, et les alertes de la vérification : format, passages cités."""
    doc = (rep.document or "").strip()
    if not doc:
        raise RetoucheImpossible("l'IA n'a rendu aucun document")
    doc += "\n"
    alertes = []
    if piece == "lettre" and _structure(piece, avant) and not _structure(piece, doc):
        doc = avant.split("\n---", 1)[0].rstrip() + "\n---\n" + doc      # la note de travail reste en tête
    if piece == "cv":
        if not doc.startswith("# ") or not re.search(r"(?m)^## ", doc):
            raise RetoucheImpossible("l'IA a rendu un CV hors du format (nom puis titre)")
        if _structure(piece, doc) != _structure(piece, avant):
            alertes.append("Les sections du CV ont changé : vérifie qu'aucune n'a disparu.")
    changements = []
    for c in rep.changements:
        ok = (not c.avant.strip() or contient(avant, c.avant)) and (not c.apres.strip() or contient(doc, c.apres))
        changements.append({"avant": c.avant.strip(), "apres": c.apres.strip(), "raison": c.raison.strip(),
                            "verifie": ok})
    if any(not c["verifie"] for c in changements):
        alertes.append("Un passage décrit par l'IA ne se retrouve pas mot pour mot : fie-toi à l'écart réel.")
    return doc, changements, alertes


def retoucher(reg, ident, c=None):
    """Fait la retouche `ident` (déjà démarrée) : appel à l'IA, vérification, nouvelle version, rendu et
    contrôles. Rend l'état final de la retouche."""
    from . import dossier
    r = lire(reg, ident)
    if not r or r["etat"] != "en_cours":
        raise RetoucheImpossible("retouche introuvable")
    emp, piece = r["empreinte"], r["piece"]
    f, d = reg.get(emp), dossier.etat(reg, emp)
    chemin = Path(d["chemin"])
    fichier = chemin / PIECES[piece][0]
    d = dict(d, **r["dossier_avant"])           # l'état d'avant la retouche, à rendre si elle ne change rien
    avant = fichier.read_text(encoding="utf-8")
    sauvegarde = None
    try:
        c = c or moteur.ouvrir()
        t = moteur.Tache("retouche", dossier.regles_absolues() + "\n\n" + _consigne(piece),
                         contexte=dossier.contexte_fixe(), schema=Reponse, modele=evaluation.MODELE, effort="high",
                         delai_s=900)
        res = c.executer(t, _message(reg, f, r, avant, chemin))
        rep = res.objet if isinstance(res.objet, Reponse) else Reponse.model_validate(res.brut or json.loads(res.texte))
        doc, changements, alertes = _verifier_reponse(piece, avant, rep)
        lecon = re.sub(r"\s+", " ", rep.lecon.texte or "").strip()[:LECON_MAX]
        faits = [x.strip() for x in rep.faits_nouveaux if x and x.strip()][:10]
        commun = (rep.resume.strip(), json.dumps(changements, ensure_ascii=False), rep.refus.strip(),
                  json.dumps(faits, ensure_ascii=False), lecon, rep.lecon.portee if lecon else "annonce")
        if _normaliser(doc) == _normaliser(avant):
            reg.cx.execute("UPDATE retouches SET etat='sans_effet', fini_le=?, resume=?, changements=?, refus=?, "
                           "faits_nouveaux=?, lecon=?, portee=? WHERE id=?", (maintenant(),) + commun + (ident,))
            _remettre(reg, emp, d)
            reg.noter(emp, "retouche %s sans effet · « %s »" % (PIECES[piece][1], r["demande"][:160]))
            reg.commit()
            return "sans_effet"
        sauvegarde = chemin / ("%s.avant-retouche-%d.md" % (fichier.stem, ident))
        sauvegarde.write_text(avant, encoding="utf-8")
        fichier.write_text(doc, encoding="utf-8")
        dossier.finir(reg, emp, c)                  # Word, PDF, mesure et contrôles ; un CV trop long est raccourci
    except Exception as e:
        reg.cx.rollback()
        if sauvegarde is not None:                  # le dossier revient tel qu'il était
            fichier.write_text(avant, encoding="utf-8")
            try:
                dossier.finir(reg, emp)
            except Exception:
                pass
        _remettre(reg, emp, d)
        reg.cx.execute("UPDATE retouches SET etat='echec', fini_le=?, erreur=? WHERE id=?",
                       (maintenant(), str(e)[:500], ident))
        reg.noter(emp, "retouche %s en échec · %s" % (PIECES[piece][1], str(e)[:200]))
        reg.commit()
        if isinstance(e, RetoucheImpossible):
            raise
        raise RetoucheImpossible(str(e)) from e
    final = fichier.read_text(encoding="utf-8")
    version_apres = "%s.apres-retouche-%d.md" % (fichier.stem, ident)
    (chemin / version_apres).write_text(final, encoding="utf-8")     # pour la défaire plus tard, même recouverte
    blocs, ampleur = ecart(avant, final)
    apres = dossier.etat(reg, emp)
    ok_avant = {x["cq"] for x in r["controles_avant"] if x.get("ok")}
    casses = [x["cq"] for x in apres.get("controles") or [] if not x.get("ok") and x["cq"] in ok_avant]
    if casses:
        alertes.append("La retouche fait échouer : %s." % " ; ".join(casses))
    cs = r["commentaires"]
    if cs and all(c.get("passage") for c in cs) and ampleur > AMPLEUR_ALERTE + .1 * (len(cs) - 1):
        alertes.append("La retouche visait un passage mais touche %d %% des lignes." % round(ampleur * 100))
    reg.cx.execute(
        "UPDATE retouches SET etat='a_valider', fini_le=?, version_avant=?, version_apres=?, empreinte_apres=?, resume=?, "
        "changements=?, refus=?, faits_nouveaux=?, lecon=?, portee=?, ecart=?, ampleur=?, alertes=?, controles_apres=?, "
        "couverture_apres=? WHERE id=?",
        (maintenant(), sauvegarde.name, version_apres, _empreinte(final)) + commun[:6] + (
            json.dumps(blocs, ensure_ascii=False), round(ampleur, 3), json.dumps(alertes, ensure_ascii=False),
            json.dumps(apres.get("controles") or [], ensure_ascii=False), apres.get("couverture"), ident))
    reg.noter(emp, "retouche %s · « %s »" % (PIECES[piece][1], r["demande"][:200]))
    reg.commit()
    return "a_valider"


def _remettre(reg, emp, d):
    """Le dossier reprend l'état qu'il avait avant la retouche (l'erreur d'une retouche se lit sur elle)."""
    etat = d["etat"] if d["etat"] in ("pret", "a_revoir") else "a_revoir"
    reg.cx.execute("UPDATE dossiers SET etat=?, fin=?, erreur=?, etape=? WHERE empreinte=?",
                   (etat, maintenant(), d.get("erreur"), d.get("etape"), emp))


def _prevenir(reg, emp, ident, fin):
    """Notification de fin de retouche ; ne lève jamais."""
    try:
        from . import notify
        f, r = reg.get(emp) or {}, lire(reg, ident) or {}
        titre = {"a_valider": "Retouche à valider", "sans_effet": "Retouche sans effet",
                 "echec": "Retouche impossible"}.get(fin)
        if not titre:
            return
        detail = (r.get("erreur") if fin == "echec" else r.get("refus") if fin == "sans_effet" and r.get("refus")
                  else r.get("resume")) or ""
        notify.notifier(titre, "%s · %s\n%s" % (f.get("entreprise"), f.get("titre"), detail[:200]),
                        lien="/dossier/%s#retouches" % emp)
    except Exception:
        pass


# --- Modification à la main ----------------------------------------------------------------
#
# La personne écrit elle-même dans son CV ou sa lettre : un seul éditeur, quel que soit le format affiché, qui
# travaille sur la source (CV.md, Lettre.md) ; le Word et le PDF sont refaits à partir d'elle (`dossier.finir`).
# L'éditeur montre la pièce bloc par bloc, comme `dossier.rendre_docx` la lit : une ligne non vide du Markdown
# est un paragraphe (« # » le nom, « ## » une section, « ### » un poste, « - » une puce), « ** » le gras.

TYPES_BLOC = (("### ", "h3"), ("## ", "h2"), ("# ", "h1"))
_PUCE = re.compile(r"^\s*[-*] ")


def separer_note(piece, texte):
    """(note de travail, ce qui s'écrit dans le document) : la note de la lettre, avant « --- », ne se montre pas
    dans l'éditeur ni dans le Word ; elle reste en tête du fichier."""
    if piece == "lettre" and "\n---" in texte:
        note, corps = texte.split("\n---", 1)
        return note + "\n---\n", corps.split("\n", 1)[1] if "\n" in corps else ""
    return "", texte


def blocs(piece, texte):
    """Les paragraphes de la pièce pour l'éditeur : [{"type", "source", "espace", "morceaux", "suite"}], où
    `source` est la ligne telle qu'écrite, `espace` dit qu'une ligne vide la précède, `morceaux` est
    [(texte, gras)] et `suite` dit que le Word en fait une ligne de plus du paragraphe d'avant (dossier.rendre_docx) :
    un groupe de l'en-tête du CV (adresse, contact), un bloc d'adresse de la lettre."""
    from .dossier import genre_entete
    from .lettre import est_ligne_date
    _, corps = separer_note(piece, texte)
    from .lettre import _ligne_de_date
    rendus, vide, sections, groupe = [], False, 0, None
    avant_date = piece == "lettre" and _ligne_de_date(corps.splitlines()) is not None
    for ligne in corps.splitlines():
        l = ligne.rstrip()
        if not l.strip():
            vide = bool(rendus)
            continue
        genre, reste = "p", l
        for prefixe, g in TYPES_BLOC:
            if l.startswith(prefixe):
                genre, reste = g, l[len(prefixe):]
                break
        else:
            if _PUCE.match(l):
                genre, reste = "li", _PUCE.sub("", l)
        sections += genre == "h2"
        if avant_date and est_ligne_date(l):
            avant_date = False
        morceaux = [(m, bool(i % 2)) for i, m in enumerate(reste.split("**")) if m]
        g = (genre_entete(l) if piece == "cv" and genre == "p" and sections == 1
             else "lettre" if avant_date and genre == "p" else None)
        suite = bool(g and g == groupe and not (g == "lettre" and vide))
        groupe = g
        rendus.append({"type": genre, "source": l, "espace": vide, "morceaux": morceaux, "suite": suite})
        vide = False
    return rendus


def verifier_modification(piece, texte):
    """Le texte saisi dans l'éditeur, nettoyé ; lève RetoucheImpossible avec ce qu'il faut corriger."""
    if piece not in PIECES:
        raise RetoucheImpossible("choisis le CV ou la lettre")
    texte = (texte or "").replace("\r\n", "\n").replace("\r", "\n")
    texte = "\n".join(l.rstrip() for l in texte.split("\n")).strip("\n")
    if not texte.strip():
        raise RetoucheImpossible("le document est vide")
    if len(texte) > PIECE_MAX:
        raise RetoucheImpossible("le document dépasse %d caractères" % PIECE_MAX)
    if montant_salaire(texte):
        raise RetoucheImpossible("pas de montant de salaire dans le dossier : l'application n'en garde aucun")
    if piece == "cv" and (not texte.startswith("# ") or not re.search(r"(?m)^## ", texte)):
        raise RetoucheImpossible("le CV doit garder ton nom en tête et ses titres de section")
    return texte + "\n"


SEANCE_S = 30 * 60            # des modifications à la main à moins de 30 minutes l'une de l'autre : une seule séance


def _seance(reg, emp, piece):
    """La modification à la main en cours sur cette pièce : la dernière retouche du dossier, faite à la main sur
    la même pièce il y a moins de SEANCE_S. None sinon."""
    r = reg.cx.execute("SELECT * FROM retouches WHERE empreinte=? ORDER BY id DESC LIMIT 1", (emp,)).fetchone()
    if not r or r["etat"] != "manuelle" or r["piece"] != piece or not r["fini_le"]:
        return None
    try:
        age = (dt.datetime.now() - dt.datetime.fromisoformat(r["fini_le"])).total_seconds()
    except ValueError:
        return None
    return _lue(r) if age < SEANCE_S else None


def modifier(reg, emp, piece, texte):
    """Enregistre la pièce modifiée à la main (le document sans la note de travail de la lettre, qui reste). Le
    Word et le PDF se refont ensuite (`dossier.rendre_plus_tard`, ou au téléchargement). Une séance d'écriture
    (sauvegardes successives, SEANCE_S) n'est qu'une entrée de l'historique des retouches, avec la version d'avant
    la séance et l'écart depuis elle. Rend l'identifiant de cette entrée, ou None si rien n'a changé."""
    from . import dossier
    _schema(reg)
    texte = verifier_modification(piece, texte)
    if en_retouche(dossier.etat(reg, emp)):
        raise RetoucheImpossible("l'IA retouche ce dossier : attends qu'elle ait fini pour écrire dedans")
    d = _dossier_pret(reg, emp, piece)
    chemin = Path(d["chemin"])
    fichier = chemin / PIECES[piece][0]
    avant = fichier.read_text(encoding="utf-8")
    note, _ = separer_note(piece, avant)
    nouveau = note + texte
    lignes = lambda t: [l.rstrip() for l in t.splitlines() if l.strip()]
    if lignes(nouveau) == lignes(avant):            # rien de changé, hors lignes vides et espaces de fin
        return None
    seance = _seance(reg, emp, piece)
    base = chemin / (seance["version_avant"] or "") if seance else None
    if not base or not base.is_file():
        seance = None
        horodatage = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        base = chemin / ("%s.avant-modification-%s.md" % (fichier.stem, horodatage))
        base.write_text(avant, encoding="utf-8")
        version_apres = "%s.apres-modification-%s.md" % (fichier.stem, horodatage)
    else:
        version_apres = seance["version_apres"]
    fichier.write_text(nouveau, encoding="utf-8")
    (chemin / version_apres).write_text(nouveau, encoding="utf-8")   # pour défaire une retouche qui suivra
    origine = base.read_text(encoding="utf-8")
    blocs_ecart, ampleur = ecart(origine, nouveau)
    n = sum(max(len(b["avant"]), len(b["apres"])) for b in blocs_ecart)
    resume = "%d ligne%s changée%s" % (n, "s" if n > 1 else "", "s" if n > 1 else "")
    maintenant_ = maintenant()
    if seance and not blocs_ecart:                  # revenu au texte d'avant la séance : elle s'efface
        reg.cx.execute("DELETE FROM retouches WHERE id=?", (seance["id"],))
        for nom in (seance["version_avant"], version_apres):
            (chemin / nom).unlink(missing_ok=True)
        reg.commit()
        return None
    if seance:
        ident = seance["id"]
        reg.cx.execute("UPDATE retouches SET fini_le=?, decide_le=?, empreinte_apres=?, resume=?, ecart=?, ampleur=? "
                       "WHERE id=?", (maintenant_, maintenant_, _empreinte(nouveau), resume,
                                      json.dumps(blocs_ecart, ensure_ascii=False), round(ampleur, 3), ident))
    else:
        ident = reg.cx.execute(
            "INSERT INTO retouches (empreinte, piece, demande, commentaires, etat, cree_le, fini_le, decide_le, lu_le, "
            "version_avant, version_apres, empreinte_apres, resume, ecart, ampleur, dossier_avant, controles_avant, "
            "couverture_avant) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (emp, piece, "Modifié à la main", "[]", "manuelle", maintenant_, maintenant_, maintenant_, maintenant_,
             base.name, version_apres, _empreinte(nouveau), resume, json.dumps(blocs_ecart, ensure_ascii=False),
             round(ampleur, 3), json.dumps({k: d.get(k) for k in ("etat", "etape", "erreur")}, ensure_ascii=False),
             json.dumps(d.get("controles") or [], ensure_ascii=False), d.get("couverture"))).lastrowid
        reg.noter(emp, "%s modifié%s à la main" % ("CV" if piece == "cv" else "lettre", "" if piece == "cv" else "e"))
    reg.commit()
    return ident


# --- Décision ------------------------------------------------------------------------------


def defaire(avant, apres, courant):
    """Le document `courant` sans les changements qui ont mené de `avant` à `apres`, quand ce qui a suivi a laissé
    intactes les lignes qu'ils touchaient ; None sinon."""
    if courant == apres:
        return avant
    a, b, c = apres.splitlines(True), avant.splitlines(True), courant.splitlines(True)
    place = {}                                      # ligne de `apres` -> la même ligne dans `courant`
    for i, j, n in difflib.SequenceMatcher(None, a, c, autojunk=False).get_matching_blocks():
        for k in range(n):
            place[i + k] = j + k
    remplacements = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        if i2 > i1:
            lignes = [place.get(i) for i in range(i1, i2)]
            if None in lignes or lignes != list(range(lignes[0], lignes[0] + len(lignes))):
                return None
            debut, fin = lignes[0], lignes[-1] + 1
        elif i1 in place and (i1 == 0 or place.get(i1 - 1) == place[i1] - 1):
            debut = fin = place[i1]
        elif i1 - 1 in place and i1 == len(a):
            debut = fin = place[i1 - 1] + 1
        elif not a:
            debut = fin = 0
        else:
            return None
        remplacements.append((debut, fin, b[j1:j2]))
    for debut, fin, lignes in sorted(remplacements, key=lambda x: x[0], reverse=True):
        c[debut:fin] = lignes
    return "".join(c)



def decider(reg, ident, garder, retenir=False, lecon=None):
    """La décision de la personne sur une retouche à valider : la garder ou revenir à la version d'avant ;
    retenir sa préférence (éventuellement reformulée) pour les prochains dossiers."""
    from . import dossier
    r = lire(reg, ident)
    if not r:
        raise RetoucheImpossible("retouche introuvable")
    if r["etat"] != "a_valider":
        raise RetoucheImpossible("cette retouche est déjà tranchée")
    d = dossier.etat(reg, r["empreinte"])
    if not d or (d["etat"] == "en_cours" and not garder):
        raise RetoucheImpossible("une retouche est en cours sur ce dossier : attends qu'elle soit finie"
                                 if en_retouche(d) else "le dossier est en préparation : attends qu'il soit fini")
    lecon = r["lecon"] if lecon is None else re.sub(r"\s+", " ", lecon).strip()
    if len(lecon) > LECON_MAX:
        raise RetoucheImpossible("la préférence dépasse %d caractères" % LECON_MAX)
    if montant_salaire(lecon):
        raise RetoucheImpossible("pas de montant de salaire dans une préférence")
    fichier = Path(d["chemin"]) / PIECES[r["piece"]][0]
    if not garder:
        avant = Path(d["chemin"]) / (r["version_avant"] or "")
        if not r["version_avant"] or not avant.is_file():
            raise RetoucheImpossible("la version d'avant n'existe plus")
        courant = fichier.read_text(encoding="utf-8") if fichier.exists() else None
        apres = Path(d["chemin"]) / (r.get("version_apres") or "")
        if courant is None:
            raise RetoucheImpossible("le document n'existe plus")
        if _empreinte(courant) == r["empreinte_apres"]:
            texte = avant.read_text(encoding="utf-8")
        elif r.get("version_apres") and apres.is_file():
            # D'autres retouches sont passées depuis : on ne défait que celle-ci, si elles ont touché ailleurs.
            texte = defaire(avant.read_text(encoding="utf-8"), apres.read_text(encoding="utf-8"), courant)
            if texte is None:
                raise RetoucheImpossible("une retouche plus récente a touché les mêmes lignes : reviens d'abord sur elle")
        else:
            raise RetoucheImpossible("le document a changé depuis cette retouche : demande plutôt une nouvelle retouche")
        fichier.write_text(texte, encoding="utf-8")
        dossier.finir(reg, r["empreinte"])          # rendu et contrôles, sans IA
    reg.cx.execute("UPDATE retouches SET etat=?, decide_le=?, lecon=?, lecon_active=? WHERE id=?",
                   ("gardee" if garder else "annulee", maintenant(), lecon, int(bool(retenir and lecon)), ident))
    reg.noter(r["empreinte"], "retouche %s %s%s" % (r["nom_piece"], "gardée" if garder else "annulée",
                                                    " · préférence retenue" if retenir and lecon else ""))
    reg.commit()
    return "gardee" if garder else "annulee"
