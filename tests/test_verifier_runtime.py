"""Le contrôle de construction Windows : aucune DLL du runtime Visual C++ importée sans être livrée ou couverte.

Le Microsoft Store a refusé Piston parce que piston.exe importait MSVCP140.dll, absent d'un Windows neuf
(politique 10.2.4). `plateformes/windows/verifier_runtime.py` lit les tables d'import des binaires du paquet ;
ces tests lui donnent des binaires PE fabriqués ici (x64 et x86, import ordinaire et différé).
"""

import importlib.util
import struct
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "plateformes" / "windows" / "verifier_runtime.py"
_spec = importlib.util.spec_from_file_location("verifier_runtime", SCRIPT)
vr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vr)

RVA_SECTION, POINTEUR_SECTION = 0x1000, 0x200


def binaire_pe(dlls=(), differees=(), pe32=False, base=0x140000000, rva_differees=True):
    """Un binaire PE minimal : une section .idata, avec ses imports ordinaires et différés."""
    section = bytearray()
    noms = {}
    for n in list(dlls) + list(differees):
        noms[n] = len(section)
        section += n.encode() + b"\0"
    while len(section) % 4:
        section += b"\0"
    debut_imp = len(section)
    for n in dlls:
        section += struct.pack("<IIIII", 0, 0, 0, RVA_SECTION + noms[n], 0)
    section += b"\0" * 20
    debut_diff = len(section)
    for n in differees:
        rva = RVA_SECTION + noms[n]
        section += struct.pack("<IIIIIIII", 1 if rva_differees else 0, rva if rva_differees else rva + base,
                               0, 0, 0, 0, 0, 0)
    section += b"\0" * 32

    taille_opt = 224 if pe32 else 240
    entete = bytearray(POINTEUR_SECTION)
    entete[0:2] = b"MZ"
    struct.pack_into("<I", entete, 0x3C, 0x40)
    entete[0x40:0x44] = b"PE\0\0"
    struct.pack_into("<HHIIIHH", entete, 0x44, 0x14C if pe32 else 0x8664, 1, 0, 0, 0, taille_opt, 0x22)
    opt = 0x58
    if pe32:
        struct.pack_into("<H", entete, opt, 0x10B)
        struct.pack_into("<I", entete, opt + 28, base & 0xFFFFFFFF)
        struct.pack_into("<I", entete, opt + 92, 16)
        rep = opt + 96
    else:
        struct.pack_into("<H", entete, opt, 0x20B)
        struct.pack_into("<Q", entete, opt + 24, base)
        struct.pack_into("<I", entete, opt + 108, 16)
        rep = opt + 112
    if dlls:
        struct.pack_into("<II", entete, rep + 8 * 1, RVA_SECTION + debut_imp, 20 * (len(dlls) + 1))
    if differees:
        struct.pack_into("<II", entete, rep + 8 * 13, RVA_SECTION + debut_diff, 32 * (len(differees) + 1))
    s = opt + taille_opt
    entete[s:s + 8] = b".idata\0\0"
    struct.pack_into("<IIII", entete, s + 8, len(section), RVA_SECTION, len(section), POINTEUR_SECTION)
    return bytes(entete) + bytes(section)


def test_lit_les_imports_ordinaires_et_differes_en_x64_et_x86():
    b = binaire_pe(["KERNEL32.dll", "MSVCP140.dll"], ["Shell32.DLL"])
    assert vr.imports(b) == ["kernel32.dll", "msvcp140.dll", "shell32.dll"]
    assert vr.imports(binaire_pe(["VCRUNTIME140.dll"], pe32=True, base=0x400000)) == ["vcruntime140.dll"]
    # Import différé à l'ancienne des binaires 32 bits (adresses virtuelles) : la base de l'image est retirée.
    assert vr.imports(binaire_pe([], ["comctl32.dll"], pe32=True, base=0x400000, rva_differees=False)) == ["comctl32.dll"]
    assert vr.imports(binaire_pe()) == []


@pytest.mark.parametrize("donnees", [b"", b"MZ", b"ELF" + b"\0" * 100, b"MZ" + b"\0" * 0x3E + b"\x40\0\0\0" + b"XX"])
def test_un_fichier_qui_n_est_pas_un_binaire_windows_est_refuse(donnees):
    with pytest.raises((vr.PEInvalide, struct.error)):
        vr.imports(donnees)


def test_le_programme_qui_importe_msvcp140_sans_le_livrer_echoue(tmp_path):
    (tmp_path / "piston.exe").write_bytes(binaire_pe(["KERNEL32.dll", "MSVCP140.dll"]))
    erreurs = vr.verifier([tmp_path])
    assert len(erreurs) == 1 and "piston.exe importe msvcp140.dll" in erreurs[0]
    assert vr.main([str(tmp_path)]) == 1


def test_le_programme_lie_en_statique_passe(tmp_path):
    (tmp_path / "piston.exe").write_bytes(binaire_pe(["KERNEL32.dll", "api-ms-win-crt-runtime-l1-1-0.dll"]))
    assert vr.verifier([tmp_path]) == []
    assert vr.main([str(tmp_path)]) == 0


def test_un_module_de_python_trouve_le_vcruntime_livre_a_cote_de_python_exe(tmp_path):
    py = tmp_path / "python"
    (py / "Lib" / "site-packages" / "lxml").mkdir(parents=True)
    (py / "python.exe").write_bytes(binaire_pe(["python314.dll", "VCRUNTIME140.dll"]))
    (py / "VCRUNTIME140.DLL").write_bytes(binaire_pe(["KERNEL32.dll"]))      # la casse ne compte pas
    (py / "Lib" / "site-packages" / "lxml" / "etree.pyd").write_bytes(binaire_pe(["vcruntime140.dll"]))
    (tmp_path / "piston.exe").write_bytes(binaire_pe(["KERNEL32.dll"]))
    assert vr.verifier([tmp_path]) == []
    # Mais pas MSVCP140, que le Python de python.org ne livre pas.
    (py / "Lib" / "site-packages" / "mapi.pyd").write_bytes(binaire_pe(["msvcp140.dll", "vcruntime140.dll"]))
    erreurs = vr.verifier([tmp_path])
    assert len(erreurs) == 1 and "mapi.pyd importe msvcp140.dll" in erreurs[0]


def test_le_dossier_du_programme_ne_couvre_pas_un_autre_programme(tmp_path):
    # vcruntime140.dll livré pour python.exe ne sert pas à piston.exe, à la racine.
    (tmp_path / "python").mkdir()
    (tmp_path / "python" / "python.exe").write_bytes(binaire_pe(["vcruntime140.dll"]))
    (tmp_path / "python" / "vcruntime140.dll").write_bytes(binaire_pe())
    (tmp_path / "piston.exe").write_bytes(binaire_pe(["vcruntime140.dll"]))
    erreurs = vr.verifier([tmp_path])
    assert erreurs == ["piston.exe importe vcruntime140.dll, ni livrée avec lui ni couverte par une dépendance du manifeste"]


def test_une_dependance_vclibs_du_manifeste_couvre_le_runtime(tmp_path):
    (tmp_path / "piston.exe").write_bytes(binaire_pe(["MSVCP140.dll", "VCRUNTIME140_1.dll"]))
    manifeste = tmp_path / "AppxManifest.xml"
    manifeste.write_text(
        '<Package xmlns="http://schemas.microsoft.com/appx/manifest/foundation/windows10"><Dependencies>'
        '<PackageDependency Name="Microsoft.VCLibs.140.00.UWPDesktop" MinVersion="14.0.24217.0" '
        'Publisher="CN=Microsoft Corporation, O=Microsoft Corporation, L=Redmond, S=Washington, C=US" />'
        '</Dependencies></Package>', encoding="utf-8")
    assert vr.verifier([tmp_path], manifeste) == []
    assert vr.main([str(tmp_path), "--manifeste", str(manifeste)]) == 0
    # Le cadre n'apporte pas MFC.
    (tmp_path / "ide.pyd").write_bytes(binaire_pe(["mfc140u.dll"]))
    assert len(vr.verifier([tmp_path], manifeste)) == 1


def test_un_manifeste_sans_dependance_ne_couvre_rien(tmp_path):
    (tmp_path / "piston.exe").write_bytes(binaire_pe(["msvcp140.dll"]))
    manifeste = tmp_path / "AppxManifest.xml"
    manifeste.write_text('<Package xmlns="http://schemas.microsoft.com/appx/manifest/foundation/windows10"/>',
                         encoding="utf-8")
    assert len(vr.verifier([tmp_path], manifeste)) == 1


@pytest.mark.parametrize("dll", ["vcruntime140d.dll", "MSVCP140D.dll", "ucrtbased.dll"])
def test_une_dll_de_debogage_n_est_jamais_permise(tmp_path, dll):
    (tmp_path / "piston.exe").write_bytes(binaire_pe([dll]))
    (tmp_path / dll).write_bytes(binaire_pe())                                # même livrée
    erreurs = vr.verifier([tmp_path])
    assert len(erreurs) == 1 and "débogage" in erreurs[0]


def test_un_fichier_seul_ne_peut_compter_sur_rien_a_cote(tmp_path):
    exe = tmp_path / "piston.exe"
    exe.write_bytes(binaire_pe(["vcruntime140.dll"]))
    (tmp_path / "vcruntime140.dll").write_bytes(binaire_pe())
    assert len(vr.verifier([exe])) == 1


def test_les_binaires_illisibles_et_les_chemins_absents(tmp_path):
    (tmp_path / "casse.pyd").write_bytes(b"pas un binaire")
    (tmp_path / "donnees.dll").write_bytes(b"une ressource nommee .dll")        # une .dll de données passe
    erreurs = vr.verifier([tmp_path, tmp_path / "absent"])
    assert any("casse.pyd : illisible" in e for e in erreurs)
    assert any("absent : introuvable" in e for e in erreurs)
    assert not any("donnees.dll" in e for e in erreurs)
    assert vr.main([]) == 2
