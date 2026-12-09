#!/usr/bin/env python3
"""Sélecteur intelligent de tests et exécuteur de recette pour Piston.

Lit `tests/cartographie.yaml` pour relier chaque fichier modifié aux fonctionnalités touchées
(directes et par dépendance), lancer les tests unitaires/intégration ciblés ainsi que les tests
d'interface Playwright (comportement et rendu visuel), ou dérouler la recette complète avant
publication.

Exemples :
    uv run python scripts/tester.py                       # tests intelligents sur le diff Git courant
    uv run python scripts/tester.py --plan                # affiche le plan sans exécuter
    uv run python scripts/tester.py --depuis monorepo     # compare la branche courante à monorepo
    uv run python scripts/tester.py --fonctionnalite actions_tri_et_suivi
    uv run python scripts/tester.py release               # recette complète avant publication
    uv run python scripts/tester.py release --captures /tmp/captures
    uv run python scripts/tester.py --lister              # liste toutes les fonctionnalités
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import shlex
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import yaml

RACINE = Path(__file__).resolve().parents[1]
CARTOGRAPHIE = RACINE / "tests" / "cartographie.yaml"
TESTS_OPT_IN_LIVE = {"tests/test_live.py"}
TESTS_OPT_IN_NAVIGATEUR = {"tests/test_navigateur.py"}


def charger_cartographie(chemin: Path = CARTOGRAPHIE) -> dict[str, Any]:
    donnees = yaml.safe_load(chemin.read_text(encoding="utf-8"))
    if not isinstance(donnees, dict) or "fonctionnalites" not in donnees:
        raise ValueError(f"Cartographie invalide : {chemin}")
    return donnees


def normaliser(chemin: str) -> str:
    """Chemin POSIX relatif, sans « ./ » de tête (mais en gardant le point de `.claude/`, `.github/`…)."""
    chemin = chemin.strip().replace("\\", "/")
    while chemin.startswith("./"):
        chemin = chemin[2:]
    return chemin.lstrip("/")


def correspond_motif(chemin_rel: str, motif: str) -> bool:
    """Fait correspondre un chemin POSIX relatif à un motif glob (y compris `**`)."""
    chemin_rel = normaliser(chemin_rel)
    motif = normaliser(motif)
    if fnmatch.fnmatch(chemin_rel, motif):
        return True
    if motif.endswith("/**"):
        prefixe = motif[:-3]
        return chemin_rel == prefixe or chemin_rel.startswith(prefixe + "/")
    if "/**/" in motif:
        avant, apres = motif.split("/**/", 1)
        if chemin_rel.startswith(avant + "/"):
            reste = chemin_rel[len(avant) + 1:]
            return fnmatch.fnmatch(reste, apres) or any(
                fnmatch.fnmatch("/".join(reste.split("/")[i:]), apres)
                for i in range(len(reste.split("/")))
            )
    return False


def _git(args: list[str], racine: Path = RACINE) -> tuple[int, str]:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(racine),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return proc.returncode, proc.stdout


def fichiers_modifies_git(depuis: str | None = None, racine: Path = RACINE) -> tuple[list[str], str]:
    """Retourne (chemins relatifs POSIX, source_description) des fichiers touchés dans Git."""
    fichiers: set[str] = set()
    if depuis:
        code, out = _git(["diff", "--name-only", depuis], racine)
        if code != 0:
            raise RuntimeError(f"Impossible de comparer avec la référence Git « {depuis} ».")
        fichiers.update(l.strip() for l in out.splitlines() if l.strip())
        _, non_suivis = _git(["ls-files", "--others", "--exclude-standard"], racine)
        fichiers.update(l.strip() for l in non_suivis.splitlines() if l.strip())
        return sorted(fichiers), f"diff depuis {depuis} + fichiers non suivis"

    code, statut = _git(["status", "--porcelain", "-uall"], racine)
    if code == 0:
        for ligne in statut.splitlines():
            if len(ligne) < 4:
                continue
            chemin = ligne[3:].strip()
            if " -> " in chemin:
                chemin = chemin.split(" -> ", 1)[1].strip()
            chemin = chemin.strip('"')
            if chemin:
                fichiers.add(chemin.replace("\\", "/"))
    if fichiers:
        return sorted(fichiers), "copie de travail Git (index, modifications locales et non suivis)"

    # Copie de travail propre : si on est sur une branche de travail, comparer à sa base probable.
    _, branche = _git(["rev-parse", "--abbrev-ref", "HEAD"], racine)
    branche = branche.strip()
    for base in ("monorepo", "main", "master"):
        if base == branche:
            continue
        code_ref, _ = _git(["rev-parse", "--verify", base], racine)
        if code_ref != 0:
            continue
        code_mb, mb = _git(["merge-base", base, "HEAD"], racine)
        if code_mb != 0 or not mb.strip():
            continue
        _, diff_branche = _git(["diff", "--name-only", f"{mb.strip()}..HEAD"], racine)
        trouves = sorted({l.strip() for l in diff_branche.splitlines() if l.strip()})
        if trouves:
            return trouves, f"copie de travail propre : commits de la branche depuis {base}"

    return [], "copie de travail propre (aucun changement détecté)"


def planifier_depuis_fichiers(
    fichiers: list[str],
    carto: dict[str, Any],
    avec_dependances: bool = True,
) -> dict[str, Any]:
    """Calcule le plan de test ciblé à partir d'une liste de fichiers modifiés."""
    foncs: dict[str, dict[str, Any]] = carto["fonctionnalites"]
    normalises = sorted({normaliser(f) for f in fichiers if f.strip()})

    directes: list[str] = []
    fichiers_non_mappes: list[str] = []
    tests_unitaires: list[str] = []
    tests_interface: list[str] = []
    tests_opt_in_live: list[str] = []
    tests_opt_in_nav: list[str] = []

    def _ajouter_unique(cible: list[str], valeur: str) -> None:
        if valeur not in cible:
            cible.append(valeur)

    for chemin in normalises:
        touche = False
        for fid, f in foncs.items():
            if any(correspond_motif(chemin, m) for m in f.get("fichiers") or []):
                _ajouter_unique(directes, fid)
                touche = True
            # Si le fichier est un test appartenant à cette fonctionnalité
            for t in f.get("tests") or []:
                if t.split("::", 1)[0] == chemin:
                    _ajouter_unique(directes, fid)
                    touche = True
            for ti in f.get("tests_interface") or []:
                if ti.split("::", 1)[0] == chemin:
                    _ajouter_unique(directes, fid)
                    touche = True

        # Un fichier de test modifié s'exécute toujours directement
        if chemin.startswith("tests/test_") and chemin.endswith(".py"):
            if chemin.startswith("tests/test_interface_"):
                _ajouter_unique(tests_interface, chemin)
            elif chemin in TESTS_OPT_IN_LIVE:
                _ajouter_unique(tests_opt_in_live, chemin)
            elif chemin in TESTS_OPT_IN_NAVIGATEUR:
                _ajouter_unique(tests_opt_in_nav, chemin)
            else:
                _ajouter_unique(tests_unitaires, chemin)
            touche = True

        if not touche:
            fichiers_non_mappes.append(chemin)

    # Propagation transitive des dépendances
    indirectes: list[str] = []
    if avec_dependances:
        file_attente = list(directes)
        vus = set(directes)
        while file_attente:
            courant = file_attente.pop(0)
            for dep in foncs[courant].get("dependances") or []:
                if dep in foncs and dep not in vus:
                    vus.add(dep)
                    indirectes.append(dep)
                    file_attente.append(dep)

    toutes_foncs = directes + indirectes

    # Rassembler les tests unitaires, d'interface et opt-in
    cas_limites: list[tuple[str, str]] = []
    controles_visuels: list[tuple[str, str]] = []
    hors_automate: list[tuple[str, str]] = []

    for fid in toutes_foncs:
        f = foncs[fid]
        for t in f.get("tests") or []:
            if t in TESTS_OPT_IN_LIVE:
                _ajouter_unique(tests_opt_in_live, t)
            elif t in TESTS_OPT_IN_NAVIGATEUR:
                _ajouter_unique(tests_opt_in_nav, t)
            else:
                _ajouter_unique(tests_unitaires, t)
        for ti in f.get("tests_interface") or []:
            _ajouter_unique(tests_interface, ti)
        if fid in directes:
            for c in f.get("cas_limites") or []:
                cas_limites.append((fid, c))
            for v in f.get("controles_visuels") or []:
                controles_visuels.append((fid, v))
            for h in f.get("hors_automate") or []:
                hors_automate.append((fid, h))

    # Si un fichier n'est pas cartographié (ou si un fichier global de config/conftest change),
    # ajouter le socle transverse par sécurité.
    if fichiers_non_mappes or any(
        c in ("tests/conftest.py", "pyproject.toml", "tests/cartographie.yaml") for c in normalises
    ):
        for t in carto.get("socle_transverse") or []:
            _ajouter_unique(tests_unitaires, t)

    # Dédupliquer les sélections d'interface : si un fichier entier est présent, retirer ses nodeids enfants.
    fichiers_ui_entiers = {ti for ti in tests_interface if "::" not in ti}
    tests_interface = [
        ti for ti in tests_interface
        if "::" not in ti or ti.split("::", 1)[0] not in fichiers_ui_entiers
    ]

    return {
        "mode": "smart",
        "fichiers": normalises,
        "fichiers_non_mappes": fichiers_non_mappes,
        "fonctionnalites_directes": directes,
        "fonctionnalites_indirectes": indirectes,
        "tests_unitaires": tests_unitaires,
        "tests_interface": tests_interface,
        "tests_opt_in_navigateur": tests_opt_in_nav,
        "tests_opt_in_live": tests_opt_in_live,
        "cas_limites": cas_limites,
        "controles_visuels": controles_visuels,
        "hors_automate": hors_automate,
    }


def planifier_fonctionnalites(
    ids: list[str],
    carto: dict[str, Any],
    avec_dependances: bool = False,
) -> dict[str, Any]:
    foncs = carto["fonctionnalites"]
    inconnues = [i for i in ids if i not in foncs]
    if inconnues:
        raise ValueError(
            f"Fonctionnalité(s) inconnue(s) : {', '.join(inconnues)}. "
            f"Disponibles : {', '.join(sorted(foncs))}"
        )
    fichiers_fictifs: list[str] = []
    for fid in ids:
        fichiers_fictifs.extend(foncs[fid].get("tests") or [])
        fichiers_fictifs.extend(
            ti.split("::", 1)[0] for ti in (foncs[fid].get("tests_interface") or [])
        )
    # Construction explicite pour ne pas déborder sur d'autres fonctionnalités qui partagent un fichier de test
    directes = list(dict.fromkeys(ids))
    indirectes: list[str] = []
    if avec_dependances:
        file_attente = list(directes)
        vus = set(directes)
        while file_attente:
            courant = file_attente.pop(0)
            for dep in foncs[courant].get("dependances") or []:
                if dep in foncs and dep not in vus:
                    vus.add(dep)
                    indirectes.append(dep)
                    file_attente.append(dep)

    tests_unitaires: list[str] = []
    tests_interface: list[str] = []
    tests_opt_in_live: list[str] = []
    tests_opt_in_nav: list[str] = []
    cas_limites: list[tuple[str, str]] = []
    controles_visuels: list[tuple[str, str]] = []
    hors_automate: list[tuple[str, str]] = []

    def _add(cible: list[str], v: str) -> None:
        if v not in cible:
            cible.append(v)

    for fid in directes + indirectes:
        f = foncs[fid]
        for t in f.get("tests") or []:
            if t in TESTS_OPT_IN_LIVE:
                _add(tests_opt_in_live, t)
            elif t in TESTS_OPT_IN_NAVIGATEUR:
                _add(tests_opt_in_nav, t)
            else:
                _add(tests_unitaires, t)
        for ti in f.get("tests_interface") or []:
            _add(tests_interface, ti)
        for c in f.get("cas_limites") or []:
            cas_limites.append((fid, c))
        for v in f.get("controles_visuels") or []:
            controles_visuels.append((fid, v))
        for h in f.get("hors_automate") or []:
            hors_automate.append((fid, h))

    fichiers_ui_entiers = {ti for ti in tests_interface if "::" not in ti}
    tests_interface = [
        ti for ti in tests_interface
        if "::" not in ti or ti.split("::", 1)[0] not in fichiers_ui_entiers
    ]

    return {
        "mode": "fonctionnalite",
        "fichiers": [],
        "fichiers_non_mappes": [],
        "fonctionnalites_directes": directes,
        "fonctionnalites_indirectes": indirectes,
        "tests_unitaires": tests_unitaires,
        "tests_interface": tests_interface,
        "tests_opt_in_navigateur": tests_opt_in_nav,
        "tests_opt_in_live": tests_opt_in_live,
        "cas_limites": cas_limites,
        "controles_visuels": controles_visuels,
        "hors_automate": hors_automate,
    }


def planifier_release(carto: dict[str, Any]) -> dict[str, Any]:
    foncs = carto["fonctionnalites"]
    toutes = list(foncs.keys())
    hors_automate = [
        (fid, h)
        for fid, f in foncs.items()
        for h in (f.get("hors_automate") or [])
    ]
    return {
        "mode": "release",
        "fichiers": [],
        "fichiers_non_mappes": [],
        "fonctionnalites_directes": toutes,
        "fonctionnalites_indirectes": [],
        "tests_unitaires": ["tests"],
        "tests_interface": ["tests/test_interface_visuel.py", "tests/test_interface_comportement.py"],
        "tests_opt_in_navigateur": ["tests/test_navigateur.py"],
        "tests_opt_in_live": ["tests/test_live.py"],
        "cas_limites": [],
        "controles_visuels": [],
        "hors_automate": hors_automate,
    }


def afficher_plan(plan: dict[str, Any], carto: dict[str, Any], source: str = "") -> None:
    foncs = carto["fonctionnalites"]
    print(f"=== Plan de tests Piston ({plan['mode']}) ===")
    if source:
        print(f"Source des changements : {source}")
    if plan["fichiers"]:
        print(f"\nFichiers touchés ({len(plan['fichiers'])}) :")
        for f in plan["fichiers"]:
            print(f"  - {f}")
    if plan["fichiers_non_mappes"]:
        print(f"\n⚠ Fichiers hors cartographie ({len(plan['fichiers_non_mappes'])}) — penser à mettre à jour tests/cartographie.yaml :")
        for f in plan["fichiers_non_mappes"]:
            print(f"  - {f}")

    if plan["fonctionnalites_directes"]:
        print(f"\nFonctionnalités touchées ({len(plan['fonctionnalites_directes'])}) :")
        for fid in plan["fonctionnalites_directes"]:
            print(f"  - {fid} : {foncs[fid]['nom']}")
    if plan["fonctionnalites_indirectes"]:
        print(f"\nFonctionnalités impactées par dépendance ({len(plan['fonctionnalites_indirectes'])}) :")
        for fid in plan["fonctionnalites_indirectes"]:
            print(f"  - {fid} : {foncs[fid]['nom']}")

    print(f"\nTests unitaires / intégration ({len(plan['tests_unitaires'])}) :")
    for t in plan["tests_unitaires"]:
        print(f"  - {t}")

    print(f"\nTests d'interface Playwright — comportement et visuel ({len(plan['tests_interface'])}) :")
    if plan["tests_interface"]:
        for t in plan["tests_interface"]:
            print(f"  - {t}")
    else:
        print("  (aucune interface web touchée)")

    if plan["cas_limites"]:
        print("\nCas limites à vérifier :")
        for fid, c in plan["cas_limites"]:
            print(f"  - [{fid}] {c}")

    if plan["controles_visuels"]:
        print("\nContrôles visuels :")
        for fid, v in plan["controles_visuels"]:
            print(f"  - [{fid}] {v}")

    if plan["hors_automate"]:
        print("\nVérifications complémentaires / hors automate :")
        for fid, h in plan["hors_automate"]:
            print(f"  - [{fid}] {h}")


def _executer_pytest(cibles: list[str], extra: list[str], env_extra: dict[str, str] | None = None, marqueur: str | None = None) -> int:
    cmd = [sys.executable, "-m", "pytest"]
    if marqueur is not None:
        cmd.extend(["-m", marqueur])
    cmd.extend(extra)
    cmd.extend(cibles)
    env = os.environ.copy()
    env.setdefault("PYTHONUTF8", "1")
    if env_extra:
        env.update(env_extra)
    print("\n$ " + " ".join(shlex.quote(x) for x in cmd))
    debut = time.monotonic()
    res = subprocess.run(cmd, cwd=str(RACINE), env=env)
    duree = time.monotonic() - debut
    statut = "OK" if res.returncode == 0 else f"ÉCHEC (code {res.returncode})"
    print(f"→ {statut} en {duree:.1f} s")
    return res.returncode


def lister_fonctionnalites(carto: dict[str, Any]) -> None:
    foncs = carto["fonctionnalites"]
    print(f"Cartographie Piston : {len(foncs)} fonctionnalités\n")
    for fid, f in foncs.items():
        n_u = len(f.get("tests") or [])
        n_i = len(f.get("tests_interface") or [])
        n_r = len(f.get("routes") or [])
        print(f"  {fid:32s} [{f.get('domaine', '?'):12s}]  {f['nom']}")
        print(f"      routes: {n_r:2d} · tests: {n_u:2d} · interface: {n_i:2d} · dépendances: {', '.join(f.get('dependances') or []) or '—'}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description="Tests intelligents (diff Git + cartographie) et recette complète avant publication pour Piston."
    )
    p.add_argument(
        "mode",
        nargs="?",
        default="smart",
        choices=["smart", "release"],
        help="smart (défaut : ciblé sur les changements) ou release (toutes les fonctionnalités + interface).",
    )
    p.add_argument("--depuis", help="Référence Git de base pour le diff (ex. monorepo, main, HEAD~1).")
    p.add_argument("--fichiers", nargs="+", help="Liste explicite de fichiers modifiés (remplace Git).")
    p.add_argument("--fonctionnalite", "-f", action="append", help="Tester une fonctionnalité précise par identifiant (répétable).")
    p.add_argument("--plan", action="store_true", help="Afficher le plan de test sans exécuter pytest.")
    p.add_argument("--json", action="store_true", help="Afficher le plan au format JSON (implique --plan).")
    p.add_argument("--lister", action="store_true", help="Lister toutes les fonctionnalités cartographiées.")
    p.add_argument("--sans-interface", action="store_true", help="Ne pas lancer les tests Playwright (-m interface).")
    p.add_argument("--interface-seulement", action="store_true", help="Lancer uniquement les tests Playwright (-m interface).")
    p.add_argument("--sans-dependances", action="store_true", help="Ne pas propager aux fonctionnalités dépendantes.")
    p.add_argument("--avec-navigateur", action="store_true", help="En mode release, lancer aussi `-m navigateur` (Chrome).")
    p.add_argument("--avec-live", action="store_true", help="En mode release, lancer aussi `-m live` (sites réels).")
    p.add_argument("--captures", help="Dossier où enregistrer les captures d'écran des tests visuels Playwright.")
    p.add_argument("--pytest-args", default="", help="Options supplémentaires transmises à pytest (ex. \"-v -x\").")
    args = p.parse_args(argv)

    carto = charger_cartographie()

    if args.lister:
        lister_fonctionnalites(carto)
        return 0

    source = ""
    if args.mode == "release":
        plan = planifier_release(carto)
        source = "recette complète (toutes les fonctionnalités)"
    elif args.fonctionnalite:
        plan = planifier_fonctionnalites(
            args.fonctionnalite, carto, avec_dependances=not args.sans_dependances
        )
        source = "sélection par fonctionnalité"
    else:
        if args.fichiers:
            fichiers = args.fichiers
            source = "liste de fichiers explicite"
        else:
            fichiers, source = fichiers_modifies_git(depuis=args.depuis)
        plan = planifier_depuis_fichiers(
            fichiers, carto, avec_dependances=not args.sans_dependances
        )

    if args.json:
        print(json.dumps({**plan, "source": source}, ensure_ascii=False, indent=2))
        return 0

    afficher_plan(plan, carto, source=source)

    if args.plan:
        return 0

    if not plan["tests_unitaires"] and not plan["tests_interface"]:
        print("\nAucun changement détecté à tester. Utilise `--depuis monorepo`, `--fonctionnalite <id>` ou `release`.")
        return 0

    extra = shlex.split(args.pytest_args) if args.pytest_args else ["-q"]
    env_ui = {"PISTON_CAPTURES_DIR": str(Path(args.captures).resolve())} if args.captures else {}
    codes: list[int] = []

    if not args.interface_seulement and plan["tests_unitaires"]:
        print("\n--- Étape 1 : Tests unitaires et d'intégration ---")
        codes.append(_executer_pytest(plan["tests_unitaires"], extra))

    if not args.sans_interface and plan["tests_interface"]:
        print("\n--- Étape 2 : Tests d'interface Playwright (comportement et rendu visuel) ---")
        codes.append(_executer_pytest(plan["tests_interface"], extra, env_extra=env_ui, marqueur="interface"))

    if args.mode == "release" and args.avec_navigateur:
        print("\n--- Étape 3 : Tests pré-remplissage navigateur (-m navigateur) ---")
        codes.append(_executer_pytest(plan["tests_opt_in_navigateur"], extra, marqueur="navigateur"))

    if args.mode == "release" and args.avec_live:
        print("\n--- Étape 4 : Tests en ligne sur les sites réels (-m live) ---")
        codes.append(_executer_pytest(plan["tests_opt_in_live"], extra, marqueur="live"))

    echec = any(c != 0 for c in codes)
    print("\n=== Bilan ===")
    if echec:
        print("ÉCHEC : au moins une suite a échoué.")
        return 1
    if args.mode == "release":
        print(f"SUCCÈS : recette automatisée validée sur les {len(carto['fonctionnalites'])} fonctionnalités.")
        if args.captures:
            print(f"Captures visuelles enregistrées dans : {Path(args.captures).resolve()}")
    else:
        print("SUCCÈS : tous les tests ciblés sont passés.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
