"""Intégrité de la cartographie des fonctionnalités (`tests/cartographie.yaml`)
et logique du sélecteur intelligent de tests (`scripts/tester.py`).

Ce fichier garantit que la cartographie ne dérive jamais silencieusement :
- tout fichier de `src/jobsearch/` et `config/` est cartographié ;
- toute route HTTP de `jobsearch.web.app` est cartographiée ;
- tout fichier `tests/test_*.py` est référencé ;
- aucune référence cassée (fichier de test inexistant ou dépendance inconnue).
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parents[1]
SCRIPT = RACINE / "scripts" / "tester.py"


def _charger_module_tester():
    spec = importlib.util.spec_from_file_location("piston_tester", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


tester = _charger_module_tester()


def test_cartographie_schema_et_references_valides():
    carto = tester.charger_cartographie()
    assert carto.get("version") == 1
    foncs = carto["fonctionnalites"]
    assert len(foncs) >= 15

    # Toutes les références du socle transverse existent
    for t in carto.get("socle_transverse") or []:
        assert (RACINE / t).is_file(), f"Socle transverse introuvable : {t}"

    for fid, f in foncs.items():
        for cle in ("nom", "domaine", "description", "fichiers", "tests"):
            assert cle in f, f"{fid} : clé obligatoire manquante ({cle})"
        assert f["fichiers"], f"{fid} : aucun fichier déclaré"
        # Une liste YAML dont un élément contient « : » devient un dictionnaire : le mettre entre guillemets.
        for cle, valeur in f.items():
            if isinstance(valeur, list):
                for x in valeur:
                    assert isinstance(x, str), f"{fid}.{cle} : élément non textuel (guillemets manquants ?) {x!r}"
        for dep in f.get("dependances") or []:
            assert dep in foncs, f"{fid} : dépendance inconnue « {dep} »"
            assert dep != fid, f"{fid} : dépendance circulaire sur soi-même"
        for t in f.get("tests") or []:
            chemin = t.split("::", 1)[0]
            assert (RACINE / chemin).is_file(), f"{fid} : fichier de test introuvable ({chemin})"
        for ti in f.get("tests_interface") or []:
            chemin = ti.split("::", 1)[0]
            assert (RACINE / chemin).is_file(), f"{fid} : test d'interface introuvable ({chemin})"
        for t in (f.get("tests") or []) + (f.get("tests_interface") or []):
            if "::" in t:
                chemin, nom = t.split("::", 1)
                nom = nom.split("[", 1)[0]
                source = (RACINE / chemin).read_text(encoding="utf-8")
                assert f"def {nom}(" in source, f"{fid} : test « {nom} » absent de {chemin}"


def test_chaque_fichier_source_et_config_est_cartographie():
    carto = tester.charger_cartographie()
    motifs = [
        m
        for f in carto["fonctionnalites"].values()
        for m in (f.get("fichiers") or [])
    ]
    non_mappes = []
    for dossier in (RACINE / "src" / "jobsearch", RACINE / "config"):
        for p in sorted(dossier.rglob("*")):
            if not p.is_file() or "__pycache__" in p.parts or p.suffix == ".pyc":
                continue
            rel = p.relative_to(RACINE).as_posix()
            if not any(tester.correspond_motif(rel, m) for m in motifs):
                non_mappes.append(rel)
    assert not non_mappes, (
        "Fichier(s) non cartographié(s) dans tests/cartographie.yaml : " + ", ".join(non_mappes)
    )


def test_chaque_route_web_est_cartographiee():
    from jobsearch.web.app import app

    carto = tester.charger_cartographie()
    routes_carto = {
        r
        for f in carto["fonctionnalites"].values()
        for r in (f.get("routes") or [])
    }
    routes_app = {
        r.path
        for r in app.routes
        if getattr(r, "methods", None) and (set(r.methods) - {"HEAD", "OPTIONS"})
    }
    manquantes = sorted(routes_app - routes_carto)
    obsoletes = sorted(routes_carto - routes_app)
    assert not manquantes, f"Route(s) absente(s) de tests/cartographie.yaml : {manquantes}"
    assert not obsoletes, f"Route(s) obsolète(s) dans tests/cartographie.yaml : {obsoletes}"


def test_chaque_fichier_de_test_est_reference():
    carto = tester.charger_cartographie()
    references = set(carto.get("socle_transverse") or [])
    for f in carto["fonctionnalites"].values():
        for t in (f.get("tests") or []) + (f.get("tests_interface") or []):
            references.add(t.split("::", 1)[0])
    presents = {p.relative_to(RACINE).as_posix() for p in (RACINE / "tests").glob("test_*.py")}
    orphelins = sorted(presents - references)
    assert not orphelins, (
        "Fichier(s) de test non référencé(s) dans tests/cartographie.yaml : " + ", ".join(orphelins)
    )


def test_planification_smart_css_declenche_interface_et_design_system():
    carto = tester.charger_cartographie()
    plan = tester.planifier_depuis_fichiers(["src/jobsearch/web/static/style.css"], carto)
    assert "design_system_et_interface" in plan["fonctionnalites_directes"]
    assert "tests/test_design_system.py" in plan["tests_unitaires"]
    assert "tests/test_interface_visuel.py" in plan["tests_interface"]
    assert "tests/test_interface_comportement.py" in plan["tests_interface"]
    # Les dépendances UI sont propagées
    assert "actions_tri_et_suivi" in plan["fonctionnalites_indirectes"]


def test_planification_smart_backend_pur_sans_interface_inutile():
    carto = tester.charger_cartographie()
    plan = tester.planifier_depuis_fichiers(
        ["src/jobsearch/vm/wsl.py"], carto, avec_dependances=False
    )
    assert plan["fonctionnalites_directes"] == ["vm_et_travailleur"]
    assert "tests/test_wsl.py" in plan["tests_unitaires"]
    assert plan["tests_interface"] == []


def test_planification_smart_fichier_inconnu_declenche_socle_transverse():
    carto = tester.charger_cartographie()
    plan = tester.planifier_depuis_fichiers(["fichier_inconnu_quelconque.txt"], carto)
    assert plan["fichiers_non_mappes"] == ["fichier_inconnu_quelconque.txt"]
    for t in carto["socle_transverse"]:
        assert t in plan["tests_unitaires"]


def test_planification_smart_filtre_les_opt_in_live_et_navigateur():
    carto = tester.charger_cartographie()
    plan = tester.planifier_depuis_fichiers(["src/jobsearch/sources/jobup.py"], carto)
    assert "tests/test_live.py" not in plan["tests_unitaires"]
    assert "tests/test_live.py" in plan["tests_opt_in_live"]


def test_planification_smart_fichier_test_modifie_s_execute_directement():
    carto = tester.charger_cartographie()
    plan = tester.planifier_depuis_fichiers(["tests/test_interface_comportement.py"], carto)
    assert "tests/test_interface_comportement.py" in plan["tests_interface"]


def test_chemins_a_point_et_prefixe_dot_slash_normalises():
    # `.claude/…` garde son point (un lstrip("./") le mangerait) ; « ./ » de tête et « \\ » sont retirés.
    assert tester.normaliser("./.claude/rules/tests.md") == ".claude/rules/tests.md"
    assert tester.normaliser("src\\jobsearch\\db.py") == "src/jobsearch/db.py"
    carto = tester.charger_cartographie()
    plan = tester.planifier_depuis_fichiers([".claude/rules/tests.md"], carto, avec_dependances=False)
    assert plan["fichiers_non_mappes"] == []
    assert plan["fonctionnalites_directes"] == ["outillage_tests"]


def test_planification_par_fonctionnalite_et_inconnue():
    carto = tester.charger_cartographie()
    plan = tester.planifier_fonctionnalites(["ajout_annonce"], carto)
    assert plan["fonctionnalites_directes"] == ["ajout_annonce"]
    assert "tests/test_ajout.py" in plan["tests_unitaires"]
    assert any("test_validation_url" in t for t in plan["tests_interface"])

    with pytest.raises(ValueError, match="inconnue"):
        tester.planifier_fonctionnalites(["fonction_qui_n_existe_pas"], carto)


def test_cli_tester_mode_json_et_lister(capsys):
    code = tester.main(["--fichiers", "src/jobsearch/web/static/tri.js", "--json"])
    assert code == 0
    donnees = json.loads(capsys.readouterr().out)
    assert "actions_tri_et_suivi" in donnees["fonctionnalites_directes"]
    assert any("test_pile_de_tri" in t for t in donnees["tests_interface"])

    code_liste = tester.main(["--lister"])
    assert code_liste == 0
    sortie = capsys.readouterr().out
    assert "Cartographie Piston" in sortie
    assert "actions_tri_et_suivi" in sortie
