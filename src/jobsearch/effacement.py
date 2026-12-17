"""Effacer toutes les données de la personne, pour repartir de zéro (Réglages › Effacer mes données).

Ce qui part : la base (annonces, candidatures, parcours, tâches), le profil, la photo et le modèle personnel du CV, les dossiers de candidature,
les entretiens, les sauvegardes, les journaux, les passages, le cache des pages lues, les clés du coffre
du système et ce que les tâches avaient déposé dans le dossier partagé avec la VM.

Ce qui reste : la machine virtuelle et ce qu'elle contient (moteurs d'IA, leur connexion au compte de la
personne, Chrome), son dossier partagé (jeton du travailleur, mot de passe de l'écran), le jeton du tableau
de bord et les verrous. Ce sont des pièces de l'application, pas des données de la personne ; les garder
évite de réinstaller la VM (plusieurs minutes, quelques gigaoctets).

Rien ne s'efface pendant un passage : l'effacement prend le verrou du passage, et refuse s'il est tenu.
"""

import shutil
from pathlib import Path

from . import config, hote

# Ce qui, dans le dossier des données, appartient à la personne. Tout le reste (lima/, vm/, wsl/,
# partage-vm/, jeton, *.lock) est l'application elle-même.
PERSONNELLES = (
    "jobsearch.db", "jobsearch.db-wal", "jobsearch.db-shm", "jobsearch.db-journal",
    "profil.yaml", "coordonnees.yaml", "photo-cv.jpg", "photo-cv.png", "modele-cv.docx",
    "dossiers", "entretiens", "sauvegardes", "runs", "logs", "cache",
)


class EffacementRefuse(Exception):
    pass


def _retirer(chemin):
    """Efface un fichier ou un dossier sans suivre de lien (un lien est retiré, pas sa cible)."""
    if chemin.is_symlink() or chemin.is_file():
        chemin.unlink()
    elif chemin.is_dir():
        shutil.rmtree(chemin)


def _purger_taches():
    """Les dossiers que les tâches avaient déposés dans le partage (CV, lettre, coordonnées)."""
    from . import agent_claude
    noms = hote.partage_lister(agent_claude.partage(), "taches") or []
    return sum(1 for nom in noms if hote.partage_purger(agent_claude.partage(), "taches", nom))


def _retirer_cles(coffre=None):
    from . import cles, icloud
    for nom in cles.SERVICES:
        cles.retirer(nom, coffre)
    (coffre if coffre is not None else hote.coffre()).retirer(icloud.TROUSSEAU)   # le mot de passe pour app


def effacer(dossier=None, coffre=None, taches=True):
    """Efface les données de la personne. Rend la liste de ce qui n'a pas pu l'être (vide : tout est parti).
    EffacementRefuse si un passage est en cours."""
    dossier = Path(dossier or config.DATA)
    restes = []
    with hote.verrou(dossier / "passage.lock") as tenu:
        if not tenu:
            raise EffacementRefuse("un passage est en cours : attends qu'il se termine, puis recommence")
        for nom in PERSONNELLES:
            chemin = dossier / nom
            try:
                _retirer(chemin)
            except OSError:
                restes.append(nom)
        if taches:
            try:
                _purger_taches()
            except OSError:
                restes.append("partage-vm/taches")
        try:
            _retirer_cles(coffre)
        except Exception:
            restes.append(hote.libelle("coffre"))
    from . import profil
    profil.oublier()                    # le profil effacé ne doit plus servir depuis le cache
    return restes
