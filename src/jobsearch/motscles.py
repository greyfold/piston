"""Couverture des mots-clés d'un CV face à l'annonce.

Par `jobsearch.ats`, la mesure de la méthode « Candidature ciblée » livrée avec l'application.
On lui passe la marque de l'employeur et les mots de l'annonce qui ne sont pas des mots-clés
(pronoms, « missions », numéros de téléphone, noms de personnes, sigles des services qui recrutent).
L'annonce est d'abord nettoyée (« &nbsp; », « l-Unité ») et réduite à ce qui décrit le poste.
"""

import re

from . import ats
from .prefilter import plier

# Mots fréquents dans une annonce qui ne sont pas des mots-clés de CV.
PAS_DES_MOTS_CLES = {
    "vous", "vos", "votre", "nous", "notre", "nos", "leur", "leurs", "missions", "vos missions",
    "votre profil", "profil", "mission", "poste", "postes", "domaines", "domaine", "vous collaborez",
    "you", "your", "our", "we", "us", "role", "the role", "about us", "what you", "you will",
    "tel", "telephone", "e mail", "email", "www", "ch", "sa", "ag", "en tant que", "tant que",
    "bonnes connaissances", "capacite", "assurant",
}

# Version de la mesure, gardée dans motscles.json : une mesure plus ancienne est refaite à l'affichage.
VERSION = 2


def a_ignorer(entreprise):
    marques = {m for m in re.split(r"[^a-z0-9]+", plier(entreprise or "")) if len(m) >= 3}
    return PAS_DES_MOTS_CLES | marques


def analyser(cv, annonce, entreprise="", seuil=30, lieu=""):
    """{taux, presents: [(terme, n)], absents: [(terme, n)], format: [...]}."""
    brut = ats.normaliser(ats.texte_annonce(annonce))
    sigles, organismes = ats.organismes(brut)
    ignores = ats.a_ignorer(annonce) | a_ignorer(entreprise) | ats.personnes(brut) | sigles \
        | set(ats.mots(lieu or ""))
    presents, absents = ats.couverture(cv, ats.passages_du_poste(brut), seuil, ignores, organismes)
    # Un numéro (« tel 032 889 ») n'est jamais un mot-clé.
    presents = [(t, n) for t, n in presents if not re.search(r"\d", t)]
    absents = [(t, n) for t, n in absents if not re.search(r"\d", t)]
    total = len(presents) + len(absents)
    return {"version": VERSION, "taux": round(100.0 * len(presents) / total) if total else None,
            "presents": [list(x) for x in presents], "absents": [list(x) for x in absents],
            "format": list(ats.format_cv(cv))}
