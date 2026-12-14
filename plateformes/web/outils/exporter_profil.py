"""Exporte la définition du profil de l'app de bureau (profil.ETAPES, profil.CRITERES, les listes de pays,
de cantons et d'indicatifs) et les icônes Lucide de _macros.html (ICONES) vers public/js/definitions.js, que la
version web lit pour dessiner « Ma recherche » et ses écrans.

Une seule définition pour les deux : mêmes clés, mêmes types, mêmes choix, donc un profil passe de l'une à
l'autre sans conversion. Les textes qui parlent de l'ordinateur, de la machine virtuelle ou du passage du matin
sont remplacés ici par leur équivalent web (TEXTES_WEB) ; les étapes et champs qui n'ont pas de sens sur le web
sont retirés (RETIRES).

    uv run python plateformes/web/outils/exporter_profil.py            # écrit le fichier
    uv run python plateformes/web/outils/exporter_profil.py --verifier # échoue s'il n'est plus à jour
"""
import json
import re
import sys
from pathlib import Path

import jinja2

from jobsearch import config, pays, profil, telephone

CIBLE = Path(__file__).resolve().parents[1] / "public" / "js" / "definitions.js"
GABARITS = Path(profil.__file__).resolve().parent / "web" / "templates"

# Nationalité et date de naissance ne servent qu'au pré-remplissage des formulaires des employeurs par Chrome,
# qui n'existe pas sur le web : on ne les demande pas (minimisation des données).
RETIRES = {"identite.nationalite", "identite.date_naissance"}

# (étape ou clé de champ, attribut) → texte web.
TEXTES_WEB = {
    ("identite", "intro"): "Ce qui figure en tête de tes CV et de tes lettres ; chiffré dans ton navigateur, "
                           "le serveur ne le lit jamais.",
    ("identite.pays", "aide"): "",
    ("recherche", "intro"): "Ce que la recherche d'annonces cherche, et ce que le pré-tri écarte d'office.",
    ("recherche.niveau", "aide"): "Repris dans la consigne de notation de l'IA.",
    ("recherche.cantons", "aide"): "Chaque site d'emploi cherche dans ces cantons ; une annonce hors de ces "
                                   "cantons est écartée.",
    ("recherche.postes", "aide"): "Un poste par ligne, avec les autres intitulés sous lesquels il est publié. "
                                  "Chaque intitulé est cherché sur chaque site d'emploi ; une annonce dont le "
                                  "titre ne contient aucun de leurs mots est écartée.",
    ("formation", "intro"): "Tes diplômes, tels qu'ils figureront dans chaque CV.",
    ("certifications", "intro"): "Tes certifications, telles qu'elles figureront dans chaque CV.",
    ("langues", "intro"): "Les langues que tu parles et ton niveau, tels qu'ils figureront dans chaque CV.",
    ("objectifs", "intro"): "Le rythme de postulation à tenir, par semaine, par mois, ou les deux ; vide : "
                            "pas de suivi.",
    ("dossier.formations", "aide"): "Une ligne par diplôme : son titre, l'établissement qui l'a délivré et "
                                    "l'année où tu l'as obtenu (AAAA, ou MM.AAAA). Laisse l'année vide pour une "
                                    "formation en cours.",
    ("dossier.certifications", "aide"): "Une ligne par certification : son titre, l'organisme qui l'a délivrée "
                                        "et le mois où tu l'as obtenue (MM.AAAA, ou l'année seule).",
    ("dossier.langues", "aide"): "Le niveau est ton estimation, sur l'échelle européenne : pas besoin d'un "
                                 "certificat pour le choisir. Si un diplôme ou un test l'atteste, indique-le.",
    ("critere.taux_min", "aide"): "Sous 100 %, le pré-tri garde aussi les annonces à temps partiel.",
    ("critere.contrats", "aide"): "Aucune ou toutes cochées : pas de critère. Sans CDD ni mission, le pré-tri "
                                  "les écarte d'office.",
    ("critere.langues", "aide"): "Sans l'allemand, le pré-tri écarte les annonces en allemand.",
    ("exclusions.regles", "aide"): "« limite » : écartée, à revoir dans Offres pour vérifier le filtre.",
}

# Ce que les deux définitions portent et que le web n'utilise pas.
CHAMPS_GARDES = ("cle", "libelle", "type", "requis", "aide", "exemple", "choix", "prefixe", "en_tete", "vide",
                 "virgules", "large", "colonnes", "section")


def texte(cle, attribut, defaut):
    return TEXTES_WEB.get((cle, attribut), defaut)


def colonne(col):
    """(sous-clé, libellé, exemple[, choix[, "recherche"]]) → objet."""
    o = {"cle": col[0], "libelle": col[1], "exemple": col[2]}
    if len(col) > 3:
        o["choix"] = list(col[3])
    if len(col) > 4:
        o["recherche"] = True
    return o


def champ(c):
    o = {k: c[k] for k in CHAMPS_GARDES if c.get(k) not in (None, "", [], False)}
    o["aide"] = texte(c["cle"], "aide", c.get("aide", ""))
    if not o["aide"]:
        del o["aide"]
    if "colonnes" in o:
        o["colonnes"] = [colonne(col) for col in c["colonnes"]]
    return o


def critere(c):
    o = {k: v for k, v in c.items() if v not in (None, "", [])}
    if "choix" in o:
        o["choix"] = [list(x) for x in o["choix"]]
    aide = texte("critere." + c["cle"], "aide", c.get("aide", ""))
    if aide:
        o["aide"] = aide
    return o


def definition():
    etapes = []
    for e in profil.ETAPES:
        if e["id"] in RETIRES:
            continue
        etapes.append({"id": e["id"], "titre": e["titre"], "resume": e["resume"],
                       "intro": texte(e["id"], "intro", e["intro"]),
                       "champs": [champ(c) for c in e["champs"] if c["cle"] not in RETIRES]})
    return {
        "etapes": etapes,
        "criteres": [critere(c) for c in profil.CRITERES],
        "cantons": sorted(([k, v] for k, v in pays.CANTONS.items()), key=lambda x: x[1]),
        "indicatifs": dict(sorted(telephone.INDICATIFS.items())),
        "indicatif_defaut": "CH",
        "icones": icones(),
        "pretri": pretri(),
        "dossier": consignes_dossier(),
    }


def consignes_dossier():
    """Les consignes du dossier de candidature (dossier.py) et la méthode « Candidature ciblée » : la version web
    écrit l'analyse, le CV et la lettre avec les mêmes mots. Gabarits au format Python (« %(cle)s », « %% »).
    Sans la fiche d'envoi (formulaire et prétentions salariales : propres au passage par Chrome)."""
    from jobsearch import dossier, modeles
    return {
        "regles": dossier.REGLES,
        "accords": dict(dossier.ACCORDS),
        "pieces": {k: v for k, v in dossier.PIECES.items() if k != "envoi"},
        "methode": modeles.methode(),
        "nom_methode": dossier.NOM_METHODE,
        "pages_cv": dossier.PAGES_CV,
        "mots_par_page": dossier.MOTS_PAR_PAGE,
    }


def motif(m):
    """Le motif tel que prefilter._compiler le lit (les blocs YAML repliés insèrent des espaces autour des « | »)."""
    return re.sub(r"\s*\|\s*", "|", str(m).strip())


def pretri():
    """Les règles du pré-tri (config/criteres.yaml) et ce que le profil en tire (profil.appliquer) : la version
    web les applique telles quelles, dans le navigateur (prefilter.evaluer). Aucun montant n'y figure."""
    c = config.lire_yaml("criteres.yaml")
    regles = []
    for r in c.get("regles") or []:
        o = {k: r[k] for k in ("id", "passe", "champ", "motif") if k in r}
        o["regex"] = motif(r["regex"])
        if r.get("limite"):
            o["limite"] = True
        if r.get("sauf"):
            o["sauf"] = motif(r["sauf"])
        if r.get("sauf_champ"):
            o["sauf_champ"] = r["sauf_champ"]
        regles.append(o)
    return {
        "regles": regles,
        "au_choix": [[g, [list(x) for x in rs]] for g, rs in profil.regles_au_choix()],
        "regle_mots": profil.REGLE_MOTS,
        "mots_fonction": sorted(profil.MOTS_FONCTION),
        "mots_vides": sorted(profil.MOTS_VIDES),
        "flexion": profil._FLEXION,
        "raisons": c.get("raisons") or {},
    }


def icones():
    """Le dictionnaire ICONES de _macros.html : le tracé Lucide de chaque icône (le contenu du <svg>)."""
    source = (GABARITS / "_macros.html").read_text(encoding="utf-8")
    debut = source.index("{% set ICONES")
    bloc = source[debut:source.index("%}", source.index("} %}", debut)) + 2]
    return dict(sorted(jinja2.Environment().from_string(bloc).module.ICONES.items()))


def rendu():
    return ("// Généré par plateformes/web/outils/exporter_profil.py depuis src/jobsearch/profil.py : ne pas "
            "modifier à la main.\n"
            "export default " + json.dumps(definition(), ensure_ascii=False, indent=1) + ";\n")


def main():
    attendu = rendu()
    if "--verifier" in sys.argv:
        if not CIBLE.exists() or CIBLE.read_text(encoding="utf-8") != attendu:
            print("definitions.js n'est plus à jour : relance outils/exporter_profil.py", file=sys.stderr)
            return 1
        print("definitions.js est à jour.")
        return 0
    CIBLE.write_text(attendu, encoding="utf-8", newline="\n")
    print("Écrit :", CIBLE)
    return 0


if __name__ == "__main__":
    sys.exit(main())
