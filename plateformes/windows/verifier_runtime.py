"""Vérifie qu'aucun programme de Piston pour Windows ne dépend d'une DLL du runtime Visual C++ absente.

Un PC neuf n'a pas le « Microsoft Visual C++ Redistributable » : un programme qui importe MSVCP140.dll ne s'y
lance pas (le Microsoft Store a refusé le paquet pour cela, politique 10.2.4). Ce script lit la table d'import
(et d'import différé) de chaque .exe, .dll et .pyd, sans rien charger ni exécuter, et échoue si une DLL du
runtime Visual C++ importée n'est :
- ni livrée à côté du binaire, ou dans le dossier du programme qui le charge (piston.exe à la racine, python.exe
  pour les modules de Python : Windows y cherche les DLL de l'application) ;
- ni couverte par une dépendance déclarée dans le manifeste du paquet (Microsoft.VCLibs.140.00.UWPDesktop).
Une DLL de débogage (vcruntime140d.dll, ucrtbased.dll…) n'est jamais permise : elle n'est pas redistribuable.

  python verifier_runtime.py <dossier-ou-fichier>... [--manifeste AppxManifest.xml]

Un dossier est vu comme l'arborescence installée (le paquet MSIX, ou les ressources de l'installateur) ; un
fichier seul (piston.exe de target\\release) ne doit dépendre d'aucune DLL du runtime. Code de sortie 1 en cas
d'erreur. Bibliothèque standard seulement : il tourne avec le Python embarqué pendant la construction.
"""

import re
import struct
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

EXTENSIONS = (".exe", ".dll", ".pyd")

# Les DLL du runtime Visual C++ (toutes versions 14.x), et leurs variantes de débogage.
RUNTIME = re.compile(
    r"^(msvcp140(_1|_2|_atomic_wait|_codecvt_ids)?|vcruntime140(_1|_threads)?|concrt140|vccorlib140|vcomp140"
    r"|vcamp140|mfc140\w*|mfcm140\w*)(d)?\.dll$|^ucrtbased\.dll$", re.IGNORECASE)

# Ce qu'apporte le paquet-cadre du Store, s'il est déclaré en dépendance.
CADRES = {
    "microsoft.vclibs.140.00.uwpdesktop": re.compile(
        r"^(msvcp140(_1|_2|_atomic_wait|_codecvt_ids)?|vcruntime140(_1)?|concrt140|vccorlib140|vcomp140)\.dll$",
        re.IGNORECASE),
}

# Les programmes qui chargent les autres binaires : Windows cherche les DLL dans leur dossier.
PROGRAMMES = ("piston.exe", "python.exe", "pythonw.exe")


class PEInvalide(ValueError):
    pass


def imports(donnees):
    """Les noms des DLL importées (import ordinaire et différé) par un binaire PE, en minuscules."""
    if donnees[:2] != b"MZ" or len(donnees) < 0x40:
        raise PEInvalide("pas un binaire Windows")
    pe = struct.unpack_from("<I", donnees, 0x3C)[0]
    if donnees[pe:pe + 4] != b"PE\0\0":
        raise PEInvalide("signature PE absente")
    coff = pe + 4
    nb_sections, = struct.unpack_from("<H", donnees, coff + 2)
    taille_opt, = struct.unpack_from("<H", donnees, coff + 16)
    opt = coff + 20
    magie, = struct.unpack_from("<H", donnees, opt)
    if magie == 0x20B:                                   # PE32+ (x64, ARM64)
        base, = struct.unpack_from("<Q", donnees, opt + 24)
        nb_rep, = struct.unpack_from("<I", donnees, opt + 108)
        repertoires = opt + 112
    elif magie == 0x10B:                                 # PE32 (x86)
        base, = struct.unpack_from("<I", donnees, opt + 28)
        nb_rep, = struct.unpack_from("<I", donnees, opt + 92)
        repertoires = opt + 96
    else:
        raise PEInvalide("en-tête facultatif inconnu (0x%x)" % magie)
    sections = []
    for i in range(nb_sections):
        s = opt + taille_opt + 40 * i
        taille_v, adresse_v, taille_b, pointeur_b = struct.unpack_from("<IIII", donnees, s + 8)
        sections.append((adresse_v, max(taille_v, taille_b), pointeur_b))

    def decalage(rva):
        for adresse_v, taille, pointeur_b in sections:
            if adresse_v <= rva < adresse_v + taille:
                return rva - adresse_v + pointeur_b
        raise PEInvalide("adresse hors des sections (0x%x)" % rva)

    def chaine(rva):
        debut = decalage(rva)
        fin = donnees.index(b"\0", debut)
        return donnees[debut:fin].decode("ascii", "replace").lower()

    def repertoire(indice):
        if indice >= nb_rep:
            return 0, 0
        return struct.unpack_from("<II", donnees, repertoires + 8 * indice)

    noms = []
    rva, taille = repertoire(1)                          # IMAGE_DIRECTORY_ENTRY_IMPORT
    if rva and taille:
        p = decalage(rva)
        while True:
            champs = struct.unpack_from("<IIIII", donnees, p)
            if not any(champs):
                break
            noms.append(chaine(champs[3]))
            p += 20
    rva, taille = repertoire(13)                         # IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT
    if rva and taille:
        p = decalage(rva)
        while True:
            attributs, nom = struct.unpack_from("<II", donnees, p)
            if not nom:
                break
            noms.append(chaine(nom if attributs & 1 else nom - base))
            p += 32
    return noms


def cadres_declares(manifeste):
    """Les paquets-cadres déclarés en dépendance par le manifeste MSIX (noms en minuscules)."""
    if not manifeste:
        return set()
    racine = ET.parse(manifeste).getroot()
    return {e.get("Name", "").lower() for e in racine.iter() if e.tag.endswith("}PackageDependency")}


def _binaires(chemin):
    if chemin.is_file():
        return [chemin]
    return sorted(f for f in chemin.rglob("*") if f.is_file() and f.suffix.lower() in EXTENSIONS)


def _dossiers_de_recherche(binaire, racine):
    """Le dossier du binaire, et celui du programme qui le charge (le plus proche en remontant)."""
    dossiers = [binaire.parent]
    if racine is None:
        return dossiers
    d = binaire.parent
    while True:
        if any((d / p).is_file() for p in PROGRAMMES):
            dossiers.append(d)
            break
        if d == racine or racine not in d.parents:
            break
        d = d.parent
    return dossiers


def _contient(dossier, nom):
    """Le dossier contient-il ce fichier ? Sans tenir compte de la casse, comme Windows."""
    return any(f.name.lower() == nom and f.is_file() for f in dossier.iterdir())


def verifier(chemins, manifeste=None):
    """La liste des erreurs (vide si tout est couvert)."""
    cadres = cadres_declares(manifeste)
    couvertures = [CADRES[c] for c in cadres if c in CADRES]
    erreurs = []
    for chemin in map(Path, chemins):
        if not chemin.exists():
            erreurs.append("%s : introuvable" % chemin)
            continue
        racine = chemin if chemin.is_dir() else None
        for binaire in _binaires(chemin):
            try:
                dlls = imports(binaire.read_bytes())
            except (PEInvalide, struct.error, ValueError) as e:
                if binaire.suffix.lower() in (".exe", ".pyd"):
                    erreurs.append("%s : illisible (%s)" % (binaire, e))
                continue
            nom = binaire.relative_to(racine) if racine else binaire
            for dll in sorted(set(dlls)):
                m = RUNTIME.match(dll)
                if not m:
                    continue
                if dll.startswith("ucrtbased") or m.group(4):
                    erreurs.append("%s importe %s, une DLL de débogage, jamais redistribuable" % (nom, dll))
                    continue
                if racine is not None and any(_contient(d, dll) for d in _dossiers_de_recherche(binaire, racine)):
                    continue
                if any(c.match(dll) for c in couvertures):
                    continue
                erreurs.append("%s importe %s, ni livrée avec lui ni couverte par une dépendance du manifeste"
                               % (nom, dll))
    return erreurs


def main(arguments):
    manifeste = None
    if "--manifeste" in arguments:
        i = arguments.index("--manifeste")
        manifeste = arguments[i + 1]
        arguments = arguments[:i] + arguments[i + 2:]
    if not arguments:
        print(__doc__)
        return 2
    erreurs = verifier(arguments, manifeste)
    for e in erreurs:
        print("runtime Visual C++ : " + e)
    if erreurs:
        print("%d dépendance(s) au runtime Visual C++ non couverte(s) : l'application ne se lancerait pas sur un "
              "Windows neuf." % len(erreurs))
        return 1
    print("Runtime Visual C++ : toutes les dépendances sont couvertes (%s)." % ", ".join(arguments))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
