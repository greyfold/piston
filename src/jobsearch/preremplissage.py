"""Prépare et lance un pré-remplissage : vérifications, valeurs, documents.

Lancé depuis le tableau de bord dans un processus à part (la fenêtre Chrome
reste ouverte tant que la personne en a besoin), ou en ligne de commande :
`jobsearch preremplir <empreinte> [--jobroom]`. Les preuves Job-Room partent toutes ensemble
(`lancer_jobroom`), après la connexion de la personne dans « Navigateur ».
"""

from pathlib import Path

from . import dossier as dmod
from .coordonnees import documents, valeurs_formulaire
from .db import ENVOYEES
from .lettre import corps_lettre


class PreremplissageImpossible(Exception):
    pass


def _dossier(reg, f):
    """Le dossier produit par la plateforme, s'il est prêt ; None sinon."""
    d = dmod.etat(reg, f["empreinte"])
    if d and d["etat"] in ("pret", "a_revoir"):
        return Path(d["chemin"])
    return None


def _lire(chemin, nom):
    p = chemin / nom
    return p.read_text(encoding="utf-8") if p.exists() else ""


def employeur(reg, emp):
    """(url, valeurs, documents) pour le formulaire de l'employeur."""
    f = reg.get(emp)
    if not f:
        raise PreremplissageImpossible("annonce introuvable")
    if f["statut"] not in ("retenue",) + tuple(ENVOYEES):
        raise PreremplissageImpossible("pas de Go sur cette annonce")
    url = f.get("url_postuler") or f.get("url")
    if not url:
        raise PreremplissageImpossible("aucun lien de postulation connu")
    chemin = _dossier(reg, f)
    if not chemin:
        raise PreremplissageImpossible("le dossier n'est pas prêt")
    dmod.mettre_a_date(reg, emp)                # lettre à la date du jour
    lettre_md = corps_lettre(_lire(chemin, "Lettre.md"))   # un champ texte : sans adresses, date ni objet
    valeurs = valeurs_formulaire(f, _lire(chemin, "Envoi.md"), lettre_md)
    return url, valeurs, documents(chemin, f)


def noter_preuve(emp, manuel=True, valeurs=None):
    """Appelé quand la ligne Job-Room est sauvegardée et constatée une seule fois dans la liste. Saisie en
    arrière-plan (`manuel` faux) : ce que l'application a tapé (`valeurs`) est gardé pour la liste à contrôler
    de Réglages › Job-Room, et la fin de la saisie fait un seul message (agent_claude.noter)."""
    import datetime as dt
    from . import actions
    from .db import Registre
    from .notify import notifier
    reg = Registre()
    try:
        f = reg.get(emp)
        if f.get("jobroom_saisie_le"):
            return "Déjà notée au registre."
        auj = dt.date.today().isoformat()
        actions.appliquer(reg, emp, "jobroom_saisie", {"date": auj,
                          "note": "Job-Room : saisie le %s (%s, ligne constatée une fois dans la liste)"
                          % (auj, "sauvegardée par toi" if manuel else "sauvegardée par l'application, à contrôler")})
        if manuel:
            notifier("Preuve Job-Room enregistrée", "%s — %s" % (f["entreprise"], f["titre"]))
        else:
            extra = dict((reg.get(emp) or {}).get("extra") or {})
            extra["jobroom_controle"] = {"saisie_le": auj, "valeurs": dict(valeurs or {}), "controle_le": None}
            reg.maj(emp, extra=extra)
            reg.commit()
        return "Notée au registre : « Saisie faite » le %s." % dt.date.today().strftime("%d.%m.%Y")
    finally:
        reg.fermer()


def preuve_controlee(reg, emp):
    """La personne a comparé la ligne de Job-Room avec le détail de l'application : la preuve quitte la
    liste à contrôler. Renvoie l'annonce, ou None si elle n'attendait pas de contrôle."""
    import datetime as dt
    f = reg.get(emp)
    c = ((f or {}).get("extra") or {}).get("jobroom_controle")
    if not c or c.get("controle_le"):
        return None
    extra = dict(f["extra"])
    extra["jobroom_controle"] = {**c, "controle_le": dt.date.today().isoformat()}
    reg.maj(emp, extra=extra)
    reg.noter(emp, "Job-Room : ligne contrôlée par toi")
    reg.commit()
    return f


def canal_depuis(url):
    """« jobup », « SuccessFactors », … d'après l'adresse de la page de confirmation."""
    from urllib.parse import urlparse
    hote = urlparse(url or "").netloc.lower()
    for motif, nom in (("jobup", "jobup"), ("jobs.ch", "jobs.ch"), ("successfactors", "SuccessFactors"),
                       ("smartrecruiters", "SmartRecruiters"), ("myworkday", "Workday"), ("workday", "Workday"),
                       ("greenhouse", "Greenhouse"), ("lever.co", "Lever"), ("umantis", "umantis"),
                       ("workable", "Workable"), ("teamtailor", "Teamtailor"), ("personio", "Personio"),
                       ("job-room", "Job-Room")):
        if motif in hote:
            return nom
    return "portail %s" % hote.removeprefix("www.") if hote else "portail"


def envoi_signale(f, url):
    """Ce qu'on dit à la personne quand une session de la VM signale une page de confirmation.
    Ce signal ne vaut pas envoi (une page piégée peut l'afficher) : rien n'est noté au registre,
    la personne vérifie et clique elle-même « Marquer envoyée », qui lance la preuve Job-Room."""
    return ("%s — %s : la page de %s semble confirmer l'envoi. Si la candidature est bien partie, "
            "clique « Marquer envoyée » dans le tableau de bord." % (f["entreprise"], f["titre"], canal_depuis(url)))[:300]


def noter_envoi(emp, url):
    """« Marquer envoyée » (date du jour, canal d'après le site), lettre figée à cette date. Une
    seule fois, et seulement depuis un Go. Réservé à ce que la personne demande elle-même
    (`jobsearch envoyee`) : ce qu'une session de la VM signale passe par `envoi_signale`."""
    import datetime as dt
    from . import actions
    from .db import Registre
    from .notify import notifier
    reg = Registre()
    try:
        f = reg.get(emp)
        if not f or f["statut"] != "retenue":
            return "Déjà notée (statut « %s »)." % (f or {}).get("statut")
        canal = canal_depuis(url)
        actions.appliquer(reg, emp, "candidature", {
            "date": dt.date.today().isoformat(), "canal": canal,
            "note": "Envoi constaté sur la page de confirmation : %s" % url[:200]})
        dmod.mettre_a_date(reg, emp)
        from . import agent_claude
        agent_claude.apres_envoi(reg, emp)        # la preuve Job-Room part toute seule
        notifier("Candidature envoyée", "%s — %s (%s). Preuve Job-Room à saisir." % (f["entreprise"], f["titre"], canal))
        return "Notée envoyée le %s (%s) ; lettre datée de ce jour ; relance dans 10 jours." % (
            dt.date.today().strftime("%d.%m.%Y"), canal)
    finally:
        reg.fermer()


def jobroom(reg, emp):
    """(valeurs, jetons anti-doublon) pour la preuve Job-Room. Refuse tout ce qui ferait une
    preuve fausse : candidature pas partie, preuve déjà inscrite au registre."""
    from . import profil
    from .courrier import jetons_employeur
    from .navigateur import valeurs_jobroom
    if not profil.option("jobroom"):
        raise PreremplissageImpossible("les preuves Job-Room sont désactivées (Réglages › Job-Room)")
    f = reg.get(emp)
    if not f:
        raise PreremplissageImpossible("annonce introuvable")
    if f["statut"] not in ENVOYEES or not f.get("postulee_le"):
        raise PreremplissageImpossible("pas de preuve Job-Room pour une candidature qui n'est pas partie")
    if f.get("jobroom_saisie_le"):
        raise PreremplissageImpossible("preuve déjà saisie le %s selon le registre" % f["jobroom_saisie_le"])
    from .doublons import decrire, meme_poste_engage
    deja = [g for g, _ in meme_poste_engage(reg, f) if g.get("jobroom_saisie_le")]
    if deja:
        raise PreremplissageImpossible("preuve déjà saisie pour le même poste : %s"
                                       % "; ".join(decrire(g) for g in deja))
    if not (f.get("extra") or {}).get("adresse_employeur"):
        # Dossier produit avant que l'adresse ne soit cherchée avec lui : on la cherche maintenant.
        from . import adresses
        if adresses.renseigner(reg, emp):
            f = reg.get(emp)
    chemin = _dossier(reg, f)
    v = valeurs_jobroom(f, _lire(chemin, "Envoi.md") if chemin else "")
    jetons = jetons_employeur(f["entreprise"])[:2] or [f["entreprise"].lower()]
    return v, jetons


def lancer_jobroom(emp=None):
    """La saisie des preuves Job-Room dans le Chrome de la machine virtuelle : la personne se connecte
    d'abord dans « Navigateur », puis l'application saisit toutes les preuves en attente (ou la seule
    preuve `emp`). Sans preuve à saisir, la tâche ne fait que la connexion."""
    from . import agent_claude, profil
    from .db import Registre
    if not profil.option("jobroom"):
        raise PreremplissageImpossible("les preuves Job-Room sont désactivées (Réglages › Job-Room)")
    reg = Registre()
    try:
        deja = agent_claude.en_cours(reg, "pre-jobroom")
        if deja:                                  # une saisie tourne déjà : elle prend toutes les preuves
            return deja["id"]
        if agent_claude.occupante(reg):
            raise PreremplissageImpossible("le navigateur est occupé par une autre tâche : attends qu'elle finisse")
        if emp:
            jobroom(reg, emp)                     # vérifications avant d'ouvrir quoi que ce soit
        return agent_claude.lancer(reg, "pre-jobroom", emp)
    except agent_claude.LancementImpossible as e:
        raise PreremplissageImpossible(str(e)) from e
    finally:
        reg.fermer()


def lancer_en_arriere_plan(emp, jobroom_=False):
    """Ouvre le pré-remplissage dans le Chrome de la machine virtuelle (la page du tableau de bord
    répond tout de suite) ; la personne le voit dans « Navigateur ». Un seul à la fois, comme les
    sessions Claude : Chrome n'est tenu que par une tâche."""
    if jobroom_:
        return lancer_jobroom(emp)
    from . import agent_claude
    from .db import Registre
    reg = Registre()
    try:
        if agent_claude.occupante(reg):
            raise PreremplissageImpossible("Chrome est occupé par une autre tâche : attends qu'elle finisse")
        return agent_claude.lancer(reg, "pre-formulaire", emp)
    except agent_claude.LancementImpossible as e:
        raise PreremplissageImpossible(str(e)) from e
    finally:
        reg.fermer()