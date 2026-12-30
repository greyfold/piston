"""Le paquet du Microsoft Store (plateformes/windows/store/AppxManifest.xml) et sa construction.

Le Store a refusé Piston le 23.12.2026 : la capacité restreinte unvirtualizedResources (et les exceptions
desktop6 à la virtualisation) est réservée à certains jeux, et piston.exe demandait le runtime Visual C++.
Ces tests empêchent de les réintroduire et gardent le manifeste d'accord avec l'enveloppe.
"""

import re
import xml.etree.ElementTree as ET
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
WINDOWS = RACINE / "plateformes" / "windows"
MANIFESTE = WINDOWS / "store" / "AppxManifest.xml"
RESCAP = "{http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities}"


def _manifeste():
    return ET.parse(MANIFESTE).getroot()


def test_seule_capacite_restreinte_runfulltrust():
    racine = _manifeste()
    restreintes = sorted(e.get("Name") for e in racine.iter(RESCAP + "Capability"))
    assert restreintes == ["runFullTrust"]
    texte = MANIFESTE.read_text(encoding="utf-8")
    code = re.sub(r"<!--.*?-->", "", texte, flags=re.S)
    for interdit in ("unvirtualizedResources", "FileSystemWriteVirtualization", "RegistryWriteVirtualization",
                     "ExcludedDirectories", "ExcludedKeys", "desktop6"):
        assert interdit not in code, interdit


def test_aucune_capacite_hors_du_necessaire():
    racine = _manifeste()
    capacites = sorted((e.tag.split("}")[1], e.get("Name")) for e in racine.find("{*}Capabilities"))
    assert capacites == [("Capability", "runFullTrust"), ("DeviceCapability", "microphone")]


def test_la_tache_de_demarrage_est_celle_de_l_enveloppe_et_eteinte_au_depart():
    racine = _manifeste()
    taches = [e for e in racine.iter() if e.tag.endswith("}StartupTask")]
    assert len(taches) == 1
    tache = taches[0]
    ouverture = (WINDOWS / "app" / "src" / "ouverture.rs").read_text(encoding="utf-8")
    assert 'pub const TACHE: &str = "%s";' % tache.get("TaskId") in ouverture
    assert tache.get("Enabled") == "false"                          # la personne l'allume, depuis le menu
    extension = next(e for e in racine.iter() if e.tag.endswith("}Extension")
                     and e.get("Category") == "windows.startupTask")
    assert extension.get("Executable") == "piston.exe"
    parametres = [v for k, v in extension.attrib.items() if k.endswith("}Parameters")]
    assert parametres == ["--cache"]                                # l'icône seule, comme ouverture::ARGUMENTS
    assert 'pub const ARGUMENTS: [&str; 1] = ["--cache"];' in ouverture


def test_aucune_ecriture_run_ni_runonce_dans_le_paquet():
    # Le paquet ne compte ni sur Run (ouverture à la connexion) ni sur RunOnce (réouverture après le redémarrage
    # qui active WSL) : ses écritures dans HKCU sont virtualisées. L'enveloppe ne donne pas PISTON_APPLICATION
    # au superviseur dans le paquet, et hote/windows.py n'écrit RunOnce que s'il le reçoit.
    paquet = (WINDOWS / "app" / "src" / "paquet.rs").read_text(encoding="utf-8")
    assert "pub fn programme() -> Option<PathBuf> {\n    if famille().is_some() {\n        return None;" in paquet
    assert "RegisterApplicationRestart" in paquet
    windows = (RACINE / "src" / "jobsearch" / "hote" / "windows.py").read_text(encoding="utf-8")
    assert "EWX_RESTARTAPPS" in windows
    assert "auto-launch" not in (WINDOWS / "app" / "Cargo.toml").read_text(encoding="utf-8")


def test_identite_et_versions():
    racine = _manifeste()
    identite = racine.find("{*}Identity")
    assert identite.get("ProcessorArchitecture") == "{ARCH}"
    famille = racine.find("{*}Dependencies/{*}TargetDeviceFamily")
    assert famille.get("Name") == "Windows.Desktop"
    assert famille.get("MinVersion") == "10.0.19041.0"              # Windows 10 2004 : wsl --install, uap10
    assert [r.get("Language") for r in racine.iter() if r.tag.endswith("}Resource")] == ["fr-FR"]


def test_la_construction_lie_le_runtime_en_statique_et_le_verifie():
    config = (WINDOWS / "app" / ".cargo" / "config.toml").read_text(encoding="utf-8")
    assert "target_env = \"msvc\"" in config and "+crt-static" in config
    script = (WINDOWS / "construire.ps1").read_text(encoding="utf-8")
    assert script.count("verifier_runtime.py") >= 2                 # installateur et paquet du Store
    assert "win32comext\\mapi" in script and "pythonwin" in script  # les modules qui demandent MSVCP140 ou MFC
    # ARM64 : sans la dictée pour l'instant (liaisons de whisper.cpp), l'essai reste possible avec Ninja et
    # clang-cl (ggml refuse MSVC sur ARM), pour la seule cible ARM64.
    assert "PISTON_DICTEE_ARM64" in script
    assert "CC_aarch64_pc_windows_msvc" in script and "CMAKE_GENERATOR_aarch64_pc_windows_msvc" in script
    navigation = (WINDOWS / "app" / "src" / "navigation.rs").read_text(encoding="utf-8")
    assert "fn dictee_possible()" in navigation and "if dictee_possible()" in navigation


def test_whisper_cpp_vise_tous_les_pc_et_la_dictee_le_verifie():
    # Sans ce fichier, ggml s'optimise pour le processeur qui construit (GGML_NATIVE) : piston.exe pouvait
    # planter à la première dictée sur un PC sans AVX-512 ou SVE.
    script = (WINDOWS / "construire.ps1").read_text(encoding="utf-8")
    assert "CMAKE_PROJECT_INCLUDE" in script and "ggml-portable.cmake" in script
    cmake = (WINDOWS / "app" / "ggml-portable.cmake").read_text(encoding="utf-8")
    assert 'set(GGML_NATIVE OFF CACHE BOOL "" FORCE)' in cmake
    assert "GGML_AVX512" in cmake and "-mcpu=cortex-a75" in cmake
    dictee = (WINDOWS / "app" / "src" / "dictee.rs").read_text(encoding="utf-8")
    for instruction in ("avx2", "fma", "f16c", "bmi2", "dotprod"):
        assert '_feature_detected!("%s")' % instruction in dictee
    assert "if !processeur_compatible()" in dictee


def test_la_ci_construit_le_paquet_pour_x64_et_arm64():
    ci = (RACINE / ".github" / "workflows" / "windows.yml").read_text(encoding="utf-8")
    assert "windows-11-arm" in ci
    assert "LocalState" in ci
