#!/usr/bin/env python3
"""Qualification des issues et backlog de Piston : ce que font les scripts, après les agents.

Le workflow `.github/workflows/qualification-issues.yml` confie chaque nouvelle issue à deux agents (Claude Code
dans GitHub Actions) qui ne font que lire et décider :
- le product owner (`.github/agents/product-owner.md`) la qualifie : doublon, déjà corrigée, en cours, infos
  manquantes, hors périmètre, indésirable ou à faire ;
- le product manager (`.github/agents/product-manager.md`) la place dans le backlog (le projet GitHub
  « Piston — Backlog ») : priorité, effort, version visée, prochaine étape, tâches.

Leur décision est un JSON (sortie structurée de l'action). Ce script la vérifie et l'applique : étiquettes,
commentaire, fermeture, éléments et champs du projet. Une issue est un texte public, écrit par n'importe qui : un
agent qu'elle aurait trompé ne peut rien faire lui-même, et ce script n'applique que ce qui entre dans des
bornes fixes (verdicts, étiquettes, priorités, longueurs). Le jeton du projet ne passe jamais par un agent.

Commandes (lancées par le workflow ; `preparer-projet` une fois, à la main, avec le jeton du projet) :
  garde            l'issue à qualifier et la limite par jour
  qualifier        applique la décision du product owner (variable QUALIFICATION)
  instantane       écrit le backlog actuel pour le product manager (--dossier)
  planifier        applique la décision du product manager (variables PLAN et QUALIFICATION)
  preparer-projet  crée le projet et ses champs s'ils manquent, le relie au dépôt
"""

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
from pathlib import Path

DEPOT = os.environ.get("GITHUB_REPOSITORY") or "greyfold/piston"
PROPRIETAIRE = DEPOT.split("/")[0]
TITRE_PROJET = "Piston — Backlog"

# Verdict du product owner → étiquette d'état ; les verdicts qui ferment l'issue, quand il en est sûr.
VERDICTS = {
    "qualifie": "qualifié",
    "en_cours": "qualifié",
    "doublon": "duplicate",
    "deja_corrige": "déjà corrigé",
    "infos_manquantes": "infos manquantes",
    "hors_perimetre": "wontfix",
    "indesirable": "invalid",
}
FERMETURE = {"doublon": "not planned", "deja_corrige": "completed", "indesirable": "not planned"}
# Les verdicts qui vont au backlog.
AU_BACKLOG = ("qualifie", "en_cours")
# Les étiquettes de sujet que l'agent peut ajouter.
SUJETS = ("bug", "enhancement", "question", "documentation", "accessibility")
TYPES = {"erreur": "Erreur", "amelioration": "Amélioration", "question": "Question"}
A_QUALIFIER = "à qualifier"
# Les étiquettes propres à la qualification : créées au besoin (nom → couleur, description).
ETIQUETTES = {
    "qualifié": ("0e8a16", "Qualifiée par le product owner, placée au backlog"),
    "déjà corrigé": ("5319e7", "Déjà corrigé dans une version publiée ou dans develop"),
    "infos manquantes": ("fbca04", "Il manque de quoi comprendre ou reproduire"),
    A_QUALIFIER: ("d4c5f9", "Pas encore qualifiée : limite du jour atteinte ou agent en échec"),
}

PRIORITES = ("P0", "P1", "P2", "P3")
EFFORTS = ("S", "M", "L", "XL")
STATUTS = {"a_faire": "Todo", "en_cours": "In Progress"}
# Les champs du projet : à options, puis en texte. « Type » est réservé par GitHub (types d'issues) : la nature
# de l'issue va dans « Catégorie ».
CATEGORIE = "Catégorie"
CHAMPS_OPTIONS = {"Priorité": PRIORITES, "Effort": EFFORTS, CATEGORIE: tuple(TYPES.values())}
CHAMPS_TEXTE = ("Zone", "Version visée", "Prochaine étape", "Issue d'origine")

MAX_COMMENTAIRE, MAX_RESUME, MAX_TEXTE, MAX_TITRE = 2500, 600, 300, 120
MAX_TACHES, MAX_REPRIORISATIONS = 5, 3


class DecisionInvalide(ValueError):
    pass


# --- Accès à GitHub (remplacé dans les tests) -------------------------------------------------------------------


def gh(*args, entree=None):
    """Lance `gh` et rend sa sortie ; le jeton vient de GH_TOKEN."""
    r = subprocess.run(["gh", *args], input=entree, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("gh %s : %s" % (" ".join(args[:3]), r.stderr.strip()[:500]))
    return r.stdout


def sortie(**valeurs):
    """Les sorties de l'étape (GITHUB_OUTPUT), ou la console hors d'Actions."""
    lignes = "".join("%s=%s\n" % (k, v) for k, v in valeurs.items())
    chemin = os.environ.get("GITHUB_OUTPUT")
    if chemin:
        with open(chemin, "a", encoding="utf-8") as f:
            f.write(lignes)
    else:
        sys.stdout.write(lignes)


# --- Bornes -------------------------------------------------------------------------------------------------------


def _texte(v, maximum):
    """Un texte d'agent : une chaîne, sans caractère de contrôle (hors retours à la ligne), coupée."""
    if not isinstance(v, str):
        return ""
    v = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f​-‏‪-‮⁦-⁩]", "", v).strip()
    return v[:maximum]


def _sans_mention(v):
    """Pas de mention « @quelqu'un » : le commentaire n'interpelle personne."""
    return re.sub(r"@(?=[A-Za-z0-9])", "&#64;", v)


def _ligne(v, maximum):
    return re.sub(r"\s+", " ", _texte(v, maximum * 2)).strip()[:maximum]


def _numero(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, int) and v > 0:
        return v
    if isinstance(v, str) and v.strip().lstrip("#").isdigit():
        n = int(v.strip().lstrip("#"))
        return n if n > 0 else None
    return None


def _commit(v):
    """Un SHA de commit (7 à 40 caractères hexadécimaux), sinon vide."""
    v = v.strip().lower() if isinstance(v, str) else ""
    return v if re.fullmatch(r"[0-9a-f]{7,40}", v) else ""


def _fichier(v):
    """Un chemin du dépôt, avec sa ligne au besoin (« src/jobsearch/x.py:120 ») : (chemin, ligne), sinon ("", None).
    Ni chemin absolu, ni « .. », ni autre caractère que lettres, chiffres, « _ », « - », « . » et « / »."""
    m = re.fullmatch(r"([A-Za-z0-9_.\-]+(?:/[A-Za-z0-9_.\-]+)*)(?::(\d{1,6}))?",
                     v.strip() if isinstance(v, str) else "")
    if not m or any(s in (".", "..") for s in m.group(1).split("/")):
        return "", None
    return m.group(1), int(m.group(2)) if m.group(2) else None


def reference(q):
    """La référence de la correction, en liens vers GitHub, pour le commentaire public : seulement pour une issue
    déjà corrigée ou en cours, et seulement à partir d'un SHA et d'un chemin dans leurs bornes."""
    if q["verdict"] not in ("deja_corrige", "en_cours"):
        return ""
    liens = []
    if q["commit"]:
        liens.append("commit [`%s`](https://github.com/%s/commit/%s)" % (q["commit"][:7], DEPOT, q["commit"]))
    chemin, ligne = _fichier(q["fichier"])
    if chemin:
        version = q["commit"] or "develop"
        liens.append("code [`%s`](https://github.com/%s/blob/%s/%s%s)" % (
            q["fichier"], DEPOT, version, chemin, "#L%d" % ligne if ligne else ""))
    return ("Référence : " + " · ".join(liens)) if liens else ""


def lire_decision(brut):
    """La sortie structurée d'un agent (une chaîne JSON, parfois vide) : un dict, ou DecisionInvalide."""
    if isinstance(brut, dict):
        return brut
    if not isinstance(brut, str) or not brut.strip():
        raise DecisionInvalide("pas de décision de l'agent")
    try:
        d = json.loads(brut)
    except ValueError:
        raise DecisionInvalide("décision illisible") from None
    if not isinstance(d, dict):
        raise DecisionInvalide("décision illisible")
    return d


def valider_qualification(d, numero):
    """La décision du product owner, dans ses bornes."""
    verdict = d.get("verdict")
    if verdict not in VERDICTS:
        raise DecisionInvalide("verdict inconnu : %r" % (verdict,))
    liee = _numero(d.get("issue_liee"))
    if liee == numero:
        liee = None
    fichier = _fichier(d.get("fichier"))
    return {
        "verdict": verdict,
        "sur": d.get("sur") is True,
        "issue_liee": liee,
        "type": d.get("type") if d.get("type") in TYPES else None,
        "etiquettes": [e for e in SUJETS if e in (d.get("etiquettes") or [])],
        "resume": _texte(d.get("resume"), MAX_RESUME),
        "correction": _ligne(d.get("correction"), MAX_TEXTE),
        "commit": _commit(d.get("commit")),
        "fichier": "%s:%d" % fichier if fichier[1] else fichier[0],
        "commentaire": _sans_mention(_texte(d.get("commentaire"), MAX_COMMENTAIRE)),
    }


def valider_plan(d):
    """La décision du product manager, dans ses bornes."""
    if d.get("priorite") not in PRIORITES:
        raise DecisionInvalide("priorité inconnue : %r" % (d.get("priorite"),))
    if d.get("effort") not in EFFORTS:
        raise DecisionInvalide("effort inconnu : %r" % (d.get("effort"),))
    taches = []
    for t in (d.get("taches") or [])[:MAX_TACHES]:
        if isinstance(t, dict) and _ligne(t.get("titre"), MAX_TITRE):
            taches.append({"titre": _ligne(t.get("titre"), MAX_TITRE), "detail": _texte(t.get("detail"), MAX_RESUME)})
    reprio = []
    for r in (d.get("reprioriser") or [])[:MAX_REPRIORISATIONS]:
        if isinstance(r, dict) and isinstance(r.get("item_id"), str) and r.get("priorite") in PRIORITES:
            reprio.append({"item_id": r["item_id"], "priorite": r["priorite"]})
    return {
        "priorite": d["priorite"],
        "effort": d["effort"],
        "statut": STATUTS.get(d.get("statut"), STATUTS["a_faire"]),
        "zone": _ligne(d.get("zone"), MAX_TITRE),
        "version_visee": _ligne(d.get("version_visee"), 40),
        "prochaine_etape": _ligne(d.get("prochaine_etape"), MAX_TEXTE),
        "taches": taches,
        "reprioriser": reprio,
    }


# --- Garde : l'issue et la limite par jour ------------------------------------------------------------------------


def numero_demande():
    n = _numero(os.environ.get("NUMERO") or "")
    if n is None:
        raise SystemExit("numéro d'issue invalide : %r" % os.environ.get("NUMERO"))
    return n


def etiquettes_presentes(numero):
    d = json.loads(gh("issue", "view", str(numero), "--repo", DEPOT, "--json", "labels"))
    return {e["name"] for e in d.get("labels") or []}


def creer_etiquettes():
    existantes = {e["name"] for e in json.loads(gh("label", "list", "--repo", DEPOT, "--limit", "200",
                                                    "--json", "name"))}
    for nom, (couleur, description) in ETIQUETTES.items():
        if nom not in existantes:
            gh("label", "create", nom, "--repo", DEPOT, "--color", couleur, "--description", description)


def mettre_a_qualifier(numero):
    creer_etiquettes()
    gh("issue", "edit", str(numero), "--repo", DEPOT, "--add-label", A_QUALIFIER)


def garde(limite, manuel=False, maintenant=None):
    """L'issue à qualifier, si la limite du jour le permet (une relance à la main passe toujours). Au-delà :
    étiquette « à qualifier », pour une relance plus tard."""
    numero = numero_demande()
    if manuel:
        return numero, True
    depuis = (maintenant or dt.datetime.now(dt.timezone.utc)) - dt.timedelta(days=1)
    total = int(gh("api", "-X", "GET", "search/issues", "-f",
                   "q=repo:%s is:issue created:>=%s" % (DEPOT, depuis.strftime("%Y-%m-%dT%H:%M:%SZ")),
                   "--jq", ".total_count").strip() or 0)
    if total > limite:
        mettre_a_qualifier(numero)
        return numero, False
    return numero, True


# --- Le product owner -----------------------------------------------------------------------------------------


def qualifier(numero, brut):
    """Applique la décision du product owner. Sans décision lisible : « à qualifier », verdict « echec »."""
    try:
        q = valider_qualification(lire_decision(brut), numero)
    except DecisionInvalide as e:
        print("Qualification impossible : %s" % e)
        mettre_a_qualifier(numero)
        return "echec"
    creer_etiquettes()
    ajouter = [VERDICTS[q["verdict"]]] + q["etiquettes"]
    args = ["issue", "edit", str(numero), "--repo", DEPOT, "--add-label", ",".join(ajouter)]
    if A_QUALIFIER in etiquettes_presentes(numero):
        args += ["--remove-label", A_QUALIFIER]
    gh(*args)
    commentaire = q["commentaire"]
    if q["verdict"] == "doublon" and q["issue_liee"] and "#%d" % q["issue_liee"] not in commentaire:
        commentaire = (commentaire + "\n\n" if commentaire else "") + "Doublon de #%d." % q["issue_liee"]
    ref = reference(q)
    if ref:
        commentaire = (commentaire + "\n\n" if commentaire else "") + ref
    # Fermée seulement si l'agent en est sûr, et avec sa preuve : l'issue originale (doublon), le commit (corrigé).
    fermer = (q["sur"] and q["verdict"] in FERMETURE and (q["verdict"] != "doublon" or q["issue_liee"])
              and (q["verdict"] != "deja_corrige" or q["commit"]))
    if commentaire:
        pied = "\n\n<sub>Qualifié automatiquement par l'agent product owner du projet%s.</sub>" % (
            " ; une erreur ? Rouvre l'issue" if fermer else "")
        gh("issue", "comment", str(numero), "--repo", DEPOT, "--body-file", "-", entree=commentaire + pied)
    if fermer:
        gh("issue", "close", str(numero), "--repo", DEPOT, "--reason", FERMETURE[q["verdict"]])
    return q["verdict"]


# --- Le backlog (projet GitHub) -------------------------------------------------------------------------------


def projet():
    """Le projet du backlog : {"number", "id"}."""
    d = json.loads(gh("project", "list", "--owner", PROPRIETAIRE, "--format", "json", "--limit", "100"))
    for p in d.get("projects") or []:
        if p.get("title") == TITRE_PROJET:
            return {"number": str(p["number"]), "id": p["id"]}
    raise SystemExit("projet « %s » introuvable : lancer `preparer-projet`" % TITRE_PROJET)


def champs(p):
    """Les champs du projet : nom → {"id", "options": {nom → id}}."""
    d = json.loads(gh("project", "field-list", p["number"], "--owner", PROPRIETAIRE, "--format", "json",
                      "--limit", "100"))
    return {f["name"]: {"id": f["id"], "options": {o["name"]: o["id"] for o in f.get("options") or []}}
            for f in d.get("fields") or []}


def elements(p):
    d = json.loads(gh("project", "item-list", p["number"], "--owner", PROPRIETAIRE, "--format", "json",
                      "--limit", "500"))
    return d.get("items") or []


def preparer_projet():
    d = json.loads(gh("project", "list", "--owner", PROPRIETAIRE, "--format", "json", "--limit", "100"))
    if not any(p.get("title") == TITRE_PROJET for p in d.get("projects") or []):
        gh("project", "create", "--owner", PROPRIETAIRE, "--title", TITRE_PROJET, "--format", "json")
    p = projet()
    try:
        gh("project", "link", p["number"], "--owner", PROPRIETAIRE, "--repo", DEPOT)
    except RuntimeError as e:
        print("Lien au dépôt : %s" % e)
    presents = champs(p)
    for nom, options in CHAMPS_OPTIONS.items():
        if nom not in presents:
            gh("project", "field-create", p["number"], "--owner", PROPRIETAIRE, "--name", nom,
               "--data-type", "SINGLE_SELECT", "--single-select-options", ",".join(options))
    for nom in CHAMPS_TEXTE:
        if nom not in presents:
            gh("project", "field-create", p["number"], "--owner", PROPRIETAIRE, "--name", nom, "--data-type", "TEXT")
    print("Projet « %s » prêt : n° %s" % (TITRE_PROJET, p["number"]))
    return p


def instantane(dossier):
    """Le backlog actuel, pour le product manager : backlog.json (les éléments, sans leur texte) et
    qualification.json (la décision du product owner, dans ses bornes)."""
    dossier = Path(dossier)
    dossier.mkdir(parents=True, exist_ok=True)
    p = projet()
    resume = []
    for e in elements(p):
        c = e.get("content") or {}
        ligne = {"item_id": e.get("id"), "titre": _ligne(c.get("title") or e.get("title"), MAX_TITRE),
                 "numero": c.get("number"), "genre": c.get("type")}
        for cle, valeur in e.items():
            if cle not in ("id", "content", "title", "repository", "labels") and isinstance(valeur, (str, int)):
                ligne[cle] = _ligne(str(valeur), MAX_TEXTE)
        resume.append(ligne)
    (dossier / "backlog.json").write_text(json.dumps(resume, ensure_ascii=False, indent=1), encoding="utf-8")
    numero = numero_demande()
    q = valider_qualification(lire_decision(os.environ.get("QUALIFICATION") or ""), numero)
    q["numero"] = numero
    (dossier / "qualification.json").write_text(json.dumps(q, ensure_ascii=False, indent=1), encoding="utf-8")
    return len(resume)


def _poser(p, ch, item, nom, valeur):
    """Un champ d'un élément : une option (par son nom) ou un texte ; ignoré si le champ ou l'option manque."""
    f = ch.get(nom)
    if not f or valeur in (None, ""):
        return
    args = ["project", "item-edit", "--id", item, "--project-id", p["id"], "--field-id", f["id"]]
    if f["options"]:
        if valeur not in f["options"]:
            return
        args += ["--single-select-option-id", f["options"][valeur]]
    else:
        args += ["--text", valeur]
    gh(*args)


def planifier(numero, brut_plan, brut_qualification):
    """Place l'issue au backlog (et ses tâches, s'il y en a) selon la décision du product manager."""
    plan = valider_plan(lire_decision(brut_plan))
    q = valider_qualification(lire_decision(brut_qualification), numero)
    p = projet()
    ch = champs(p)
    existants = {e.get("id") for e in elements(p)}
    item = json.loads(gh("project", "item-add", p["number"], "--owner", PROPRIETAIRE, "--url",
                         "https://github.com/%s/issues/%d" % (DEPOT, numero), "--format", "json"))["id"]
    valeurs = {"Status": plan["statut"], "Priorité": plan["priorite"], "Effort": plan["effort"],
               CATEGORIE: TYPES.get(q["type"] or ""), "Zone": plan["zone"], "Version visée": plan["version_visee"],
               "Prochaine étape": plan["prochaine_etape"]}
    for nom, valeur in valeurs.items():
        _poser(p, ch, item, nom, valeur)
    for t in plan["taches"]:
        tache = json.loads(gh("project", "item-create", p["number"], "--owner", PROPRIETAIRE, "--title",
                              "#%d · %s" % (numero, t["titre"]), "--body", t["detail"], "--format", "json"))["id"]
        for nom, valeur in (("Status", STATUTS["a_faire"]), ("Priorité", plan["priorite"]),
                            (CATEGORIE, valeurs[CATEGORIE]), ("Zone", plan["zone"]),
                            ("Version visée", plan["version_visee"]), ("Issue d'origine", "#%d" % numero)):
            _poser(p, ch, tache, nom, valeur)
    for r in plan["reprioriser"]:
        if r["item_id"] in existants and r["item_id"] != item:
            _poser(p, ch, r["item_id"], "Priorité", r["priorite"])
    return item


# --- Ligne de commande ----------------------------------------------------------------------------------------


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sous = a.add_subparsers(dest="commande", required=True)
    sous.add_parser("garde")
    sous.add_parser("qualifier")
    i = sous.add_parser("instantane")
    i.add_argument("--dossier", required=True)
    sous.add_parser("planifier")
    sous.add_parser("preparer-projet")
    args = a.parse_args(argv)
    if args.commande == "garde":
        numero, suite = garde(int(os.environ.get("LIMITE_JOUR") or 20), os.environ.get("MANUEL") == "true")
        sortie(numero=numero, suite="oui" if suite else "non")
    elif args.commande == "qualifier":
        sortie(verdict=qualifier(numero_demande(), os.environ.get("QUALIFICATION") or ""))
    elif args.commande == "instantane":
        print("%d éléments au backlog" % instantane(args.dossier))
    elif args.commande == "planifier":
        print("Au backlog : %s" % planifier(numero_demande(), os.environ.get("PLAN") or "",
                                             os.environ.get("QUALIFICATION") or ""))
    else:
        preparer_projet()


if __name__ == "__main__":
    main()
