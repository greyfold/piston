"""Le poids des exigences d'une annonce : éliminatoire, complémentaire ou atout.

Une annonce ne pèse pas toutes ses exigences de la même façon : « anglais courant requis » écarte
une candidature, « allemand un atout » la départage. Ce module dit, pour chaque exigence relevée par
l'IA (`evaluation.py`), de quel niveau elle est, et en tire le score de profil.

Le niveau se lit d'abord dans les mots de l'annonce (analyse des mots-clés, en français, en anglais
et en allemand) :

- éliminatoire : « requis », « indispensable », « obligatoire », « exigé », « impératif »,
  « au minimum », « required », « must », « mandatory », « zwingend », « Voraussetzung »… ;
- atout : « un atout », « un plus », « apprécié », « souhaité », « idéalement », « nice to have »,
  « preferred », « von Vorteil », « wünschenswert »… ;
- complémentaire : une exigence du poste que l'annonce ne marque ni comme l'une ni comme l'autre.

Le marqueur se cherche dans le membre de phrase qui porte l'exigence, puis dans sa phrase, puis dans
l'intitulé de sa section (« Profil requis », « Atouts », « Nice to have », « Von Vorteil »). Quand
l'annonce ne dit rien, le niveau donné par l'IA (jugé sur le contexte) est gardé ; quand elle le dit,
ses mots l'emportent sur l'IA. L'indice (le marqueur cité) n'est gardé que s'il figure dans l'annonce.

Le score de profil est la couverture pondérée des exigences (éliminatoire ×3, complémentaire ×2,
atout ×1 ; oui 1, partiel ½, non 0). Une exigence éliminatoire que le profil ne couvre pas du tout le
plafonne sous le seuil où l'avis peut être oui (`evaluation.avis`).

Rien de propre à une personne ici : le lexique est celui des annonces, pour tout le monde.
"""

import re

from . import ats

NIVEAUX = (
    ("eliminatoire", "Éliminatoire", 3),
    ("complementaire", "Complémentaire", 2),
    ("atout", "Atout", 1),
)
CLES = tuple(c for c, _, _ in NIVEAUX)
LIBELLES = {c: lib for c, lib, _ in NIVEAUX}
POIDS = {c: p for c, _, p in NIVEAUX}
COUVERTURE = {"oui": 1.0, "partiel": 0.5, "non": 0.0}
NIVEAU_PAR_DEFAUT = "complementaire"
PLAFOND_ELIMINATOIRE = 35   # sous CHIFFRE_BAS (evaluation.py) : jamais « oui » d'office

# Marqueurs, écrits pliés (minuscules, sans accents) : ils se cherchent dans le texte plié.
MARQUEURS = {
    "eliminatoire": r"""
        requis|requise|requises|exigee?s?|indispensables?|obligatoires?|imperati(?:f|fs|ve|ves|vement)
        |necessaires?|essentiel(?:le)?s?|sine\ qua\ non|prerequis|au\ minimum|minimum|vous\ devez|devez
        |condition\ (?:prealable|necessaire)
        |required|requirements?\ (?:is|are)|must(?:-have|\ have)?|mandatory|essential|prerequisites?
        |at\ least|minimum\ of|non-negotiable
        |zwingend|zwingende[nrs]?|voraussetzung(?:en)?|vorausgesetzt|unabdingbar|unerlasslich|erforderlich
        |notwendig|mindestens|muss|mussen|pflicht|setzen\ wir\ voraus""",
    "atout": r"""
        (?:un|est\ un|constitue\ un|serait\ un)\ (?:atout|plus|avantage)|atouts?|appreciee?s?|souhaitee?s?
        |souhaitables?|idealement|de\ preference|preferablement|bienvenue?s?|serait\ apprecie
        |nice[\ -]to[\ -]have|nice[\ -]to[\ -]haves|(?:is\ )?a\ plus|an\ advantage|advantageous|desirable|desired
        |preferred|preferably|ideally|bonus|beneficial|would\ be\ great
        |von\ vorteil|wunschenswert|erwunscht|idealerweise|ein\ plus|willkommen|vorteilhaft""",
}
_INTITULE = re.compile(r"^[ \t]*(?:#{1,6}[ \t]*(?P<md>[^\n]+?)[ \t#]*"
                       r"|\*\*(?P<gras>[^*\n]{2,80}?)\*\*[ \t]*:?"
                       r"|(?P<dp>[^\n.:*#]{2,60}?)[ \t]*:)[ \t]*$")


def plier(texte):
    return re.sub(r"\s+", " ", ats.sans_accents((texte or "").lower()))


# Motifs verbeux : les blancs et les retours à la ligne ne comptent pas, « \ » est une espace.
_MARQUEURS = {niveau: re.compile(r"\b(?:%s)\b" % motif, re.X | re.I) for niveau, motif in MARQUEURS.items()}


def marqueurs(texte):
    """{niveau: [marqueurs trouvés]} dans un texte (plié ou non) ; un « un atout » ne compte pas
    aussi comme « atout » éliminatoire, et un marqueur d'atout ne fait pas un marqueur éliminatoire."""
    t = plier(texte)
    trouves = {}
    for niveau, motif in _MARQUEURS.items():
        vus = [m.group(0) for m in motif.finditer(t)]
        if vus:
            trouves[niveau] = vus
    return trouves


def _niveau_net(texte):
    """(niveau, marqueur) si le texte porte des marqueurs d'un seul niveau ; (None, "") sinon."""
    trouves = marqueurs(texte)
    if len(trouves) == 1:
        niveau, vus = next(iter(trouves.items()))
        return niveau, vus[0]
    return None, ""


def _racines(texte):
    return {ats.racine(m) for m in ats.mots(texte)
            if len(m) >= 2 and m not in ats.VIDES and m not in ats.GENERIQUES}


def _lignes(annonce):
    """[(ligne, intitulé de sa section)] : chaque ligne de l'annonce avec le dernier intitulé vu."""
    sortie, intitule = [], ""
    for ligne in ats.normaliser(annonce or "").splitlines():
        if not ligne.strip():
            continue
        m = _INTITULE.match(ligne)
        if m:
            intitule = (m.group("md") or m.group("gras") or m.group("dp")).strip(" *:-")
            continue
        sortie.append((ligne, intitule))
    return sortie


def _membres(phrase):
    return [m for m in re.split(r"[,;()]|\s[–—-]\s|\s(?:et|ou|and|or|und|oder)\s", phrase) if m.strip()]


def _meilleur(passages, cibles):
    """Le passage qui contient le plus de mots de l'exigence ; None si moins de la moitié y sont."""
    meilleur, score = None, 0.0
    for p in passages:
        s = len(cibles & _racines(p)) / len(cibles)
        if s > score:
            meilleur, score = p, s
    return meilleur if score >= 0.5 else None


def niveau_dans_l_annonce(exigence, annonce):
    """(niveau, marqueur) que l'annonce donne à cette exigence par ses mots ; (None, "") si elle ne
    dit rien ou se contredit. Cherche dans le membre de phrase, puis la phrase, puis la section."""
    cibles = _racines(exigence)
    if not cibles:
        return None, ""
    lignes = _lignes(annonce)
    phrases = [(p, intitule) for ligne, intitule in lignes for p in re.split(r"(?<=[.!?])\s+", ligne) if p.strip()]
    trouvee = _meilleur([p for p, _ in phrases], cibles)
    if trouvee is None:
        return None, ""
    intitule = next(i for p, i in phrases if p == trouvee)
    membre = _meilleur(_membres(trouvee), cibles)
    for passage in (membre, trouvee, intitule):
        if passage:
            niveau, marqueur = _niveau_net(passage)
            if niveau:
                return niveau, marqueur
    return None, ""


def classer(exigences, annonce):
    """Fixe le niveau de chaque exigence (les mots de l'annonce d'abord, l'IA ensuite), ne garde
    l'indice que s'il est dans l'annonce, et trie : éliminatoires, complémentaires, atouts."""
    texte = plier(annonce)
    for e in exigences or []:
        niveau, marqueur = niveau_dans_l_annonce(e.exigence, annonce)
        if niveau:
            e.niveau, e.indice = niveau, marqueur
        else:
            e.niveau = e.niveau if e.niveau in POIDS else NIVEAU_PAR_DEFAUT
            indice = plier(e.indice).strip(" «»\"'")
            e.indice = indice if indice and indice in texte else ""
    return sorted(exigences or [], key=lambda e: CLES.index(e.niveau))


def _valeur(e, champ):
    return e.get(champ) if isinstance(e, dict) else getattr(e, champ, None)


def score(exigences, defaut=None):
    """Le score de profil sur 100 : couverture pondérée des exigences, plafonnée à
    PLAFOND_ELIMINATOIRE si une exigence éliminatoire n'est pas couverte du tout. `defaut` si
    l'annonce n'a aucune exigence relevée."""
    total = obtenu = 0.0
    manque_eliminatoire = False
    for e in exigences or []:
        niveau = _valeur(e, "niveau") if _valeur(e, "niveau") in POIDS else NIVEAU_PAR_DEFAUT
        couverture = COUVERTURE.get(_valeur(e, "couverture"), 0.0)
        total += POIDS[niveau]
        obtenu += POIDS[niveau] * couverture
        manque_eliminatoire |= niveau == "eliminatoire" and couverture == 0
    if not total:
        return defaut
    note = round(100 * obtenu / total)
    return min(note, PLAFOND_ELIMINATOIRE) if manque_eliminatoire else note


def bilan(exigences):
    """Par niveau, combien d'exigences et combien couvertes : [{niveau, libelle, total, couvertes,
    partielles, manquantes}], dans l'ordre des niveaux, sans les niveaux absents. Pour l'affichage ;
    vide pour une évaluation d'avant les niveaux."""
    if not any(_valeur(e, "niveau") in POIDS for e in exigences or []):
        return []
    lignes = []
    for cle, libelle, _ in NIVEAUX:
        du_niveau = [e for e in exigences or []
                     if (_valeur(e, "niveau") if _valeur(e, "niveau") in POIDS else NIVEAU_PAR_DEFAUT) == cle]
        if du_niveau:
            compte = lambda c: sum(1 for e in du_niveau if _valeur(e, "couverture") == c)
            lignes.append({"niveau": cle, "libelle": libelle, "total": len(du_niveau), "couvertes": compte("oui"),
                           "partielles": compte("partiel"), "manquantes": compte("non")})
    return lignes


def eliminatoires_manquantes(exigences):
    """Les exigences éliminatoires que le profil ne couvre pas du tout."""
    return [e for e in exigences or [] if _valeur(e, "niveau") == "eliminatoire" and _valeur(e, "couverture") == "non"]


REGLE = ("- exigences : relève toutes les exigences du poste (4 à 12), y compris les atouts, chacune avec son "
         "niveau. Le niveau se lit dans les mots de l'annonce : « eliminatoire » quand elle l'exige (requis, "
         "indispensable, obligatoire, exigé, impératif, minimum, required, must, mandatory, zwingend, "
         "Voraussetzung… ou une section « profil requis », « must have ») ; « atout » quand elle le souhaite "
         "seulement (un atout, un plus, apprécié, souhaité, idéalement, nice to have, preferred, von Vorteil, "
         "wünschenswert… ou une section « atouts », « nice to have ») ; « complementaire » sinon. Quand l'annonce "
         "ne marque rien, juge sur le contexte (un diplôme ou une langue de travail sans lesquels le poste ne "
         "s'exerce pas est éliminatoire) ; dans le doute, complementaire. indice : les mots exacts de l'annonce "
         "qui donnent ce niveau, vide s'il n'y en a pas.\n"
         "- adequation_profil (0-100) : ton estimation de la couverture des exigences par le profil, comme un "
         "recruteur la mesurerait. L'application la recalcule à partir des exigences (éliminatoire ×3, "
         "complémentaire ×2, atout ×1) : ce sont la couverture et le niveau de chaque exigence qui comptent, "
         "mesure-les avec soin.")
