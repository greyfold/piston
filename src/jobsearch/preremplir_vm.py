"""Le pré-remplissage sans Claude, dans la machine virtuelle : `python -m jobsearch.preremplir_vm`.

Lancé par le travailleur (POST /preremplir) pour la tâche JOBSEARCH_TACHE. Lit ce que le Mac a
préparé (`taches/<id>/donnees.json` : valeurs et documents du formulaire, ou valeurs Job-Room et
mots de l'anti-doublon de chaque preuve), remplit dans le Chrome de la VM (navigateur.py) et note
dans `evenements.jsonl` ce que le Mac doit appliquer : l'envoi constaté (que la personne confirme
elle-même), la connexion à Job-Room, chaque preuve sauvegardée ou déjà présente, la fin. Le Mac relève ces lignes (agent_claude.relever) et les vérifie.
"""

import sys

from . import navigateur
from .session_vm import donnees, noter


def main():
    d = donnees()
    try:
        if d.get("type") == "pre-formulaire":
            def a_l_envoi(url):
                noter({"type": "envoyee", "empreinte": d["empreinte"], "url": url})
                return "Signalée au tableau de bord : confirme l'envoi avec « Marquer envoyée »."
            navigateur.preremplir_employeur(d["lien"], d["valeurs"], d["documents"], a_l_envoi=a_l_envoi)
        elif d.get("type") == "pre-jobroom":
            etat, message = navigateur.saisir_preuves_jobroom(d.get("preuves") or [], noter)
            noter({"type": "etat", "etat": etat, "message": message})
            return 0 if etat == "fait" else 1
        elif d.get("type") == "pre-reconnexion":
            navigateur.reconnecter_portail(d["url"], d["identifiant"], d["mot_de_passe"], d.get("nom") or d.get("hote") or "")
        else:
            noter({"type": "etat", "etat": "arret", "message": "tâche de pré-remplissage inconnue"})
            return 1
    except navigateur.NavigateurOccupe as e:
        noter({"type": "etat", "etat": "arret", "message": str(e)})
        return 1
    except Exception as e:
        noter({"type": "etat", "etat": "arret", "message": "pré-remplissage interrompu : %s" % str(e)[:200]})
        return 1
    noter({"type": "etat", "etat": "fait", "message": "fenêtre fermée"})
    return 0


if __name__ == "__main__":
    sys.exit(main())
