"""Une candidature spontanée : un employeur choisi par la personne, sans annonce publiée.

Elle entre au registre comme une annonce (une fiche, sans doublon), mais déjà
retenue : la personne a choisi l'employeur, il n'y a rien à trancher ni à noter.
Le dossier (CV, lettre, fiche d'envoi) se prépare tout de suite, comme après un
oui, avec une consigne de candidature spontanée (`dossier._donnees`).

Le « texte de l'annonce » de la fiche rassemble ce que la personne a indiqué
(poste visé, pourquoi cet employeur, à qui écrire) et, si elle a donné le site
de l'employeur, ce que la page dit de lui : la lettre s'adapte à l'organisation
sans rien inventer. Une page illisible ne bloque rien.

Pas d'évaluation d'adéquation (rien à comparer à une annonce) : `est_spontanee`
la fait sauter dans `evaluation.a_evaluer`.
"""

import hashlib
import re

from . import ajout, ingest
from .db import aujourdhui
from .fingerprint import normaliser
from .sources.base import Annonce, Client

SOURCE = "candidature-spontanee"
ETIQUETTE = "candidature spontanée"
TEXTE_ORIGINE = "spontanee"
LANGUES = {"fr": "français", "de": "allemand", "en": "anglais"}
SITE_MAX = 6000             # ce que la page de l'employeur apporte au texte, au plus
NOTE_MAX = 2000
COURRIEL = re.compile(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", re.I)

# Les intitulés du texte, dans la langue de la candidature : CQ-05 compare la langue du texte à celle des pièces.
INTITULES = {
    "fr": {"titre": "Candidature spontanée", "aucune": "Aucune annonce publiée : candidature spontanée.",
           "employeur": "Employeur", "poste": "Poste visé", "lieu": "Lieu", "site": "Site de l'employeur",
           "contact": "Personne à qui écrire", "envoi": "Où envoyer", "pourquoi": "Pourquoi cet employeur",
           "page": "Ce que dit le site de l'employeur"},
    "de": {"titre": "Initiativbewerbung", "aucune": "Keine Stellenanzeige veröffentlicht: Initiativbewerbung.",
           "employeur": "Arbeitgeber", "poste": "Angestrebte Stelle", "lieu": "Ort", "site": "Website des Arbeitgebers",
           "contact": "Ansprechperson", "envoi": "Versand an", "pourquoi": "Warum dieser Arbeitgeber",
           "page": "Was die Website des Arbeitgebers sagt"},
    "en": {"titre": "Unsolicited application", "aucune": "No job advertisement published: unsolicited application.",
           "employeur": "Employer", "poste": "Target position", "lieu": "Location", "site": "Employer website",
           "contact": "Person to write to", "envoi": "Where to send", "pourquoi": "Why this employer",
           "page": "What the employer website says"},
}

# Ce que le dossier reçoit en plus des données (dossier._donnees) : la consigne fixe parle d'une annonce.
CONSIGNE_DOSSIER = """Il n'y a pas d'annonce : c'est une candidature spontanée, auprès d'un employeur que %(prenom)s a choisi. Le bloc <annonce> rassemble ce que %(prenom)s a indiqué et, s'il y figure, ce que dit le site de l'employeur. Les règles ci-dessus s'appliquent ainsi :
- « L'annonce » désigne ce bloc, « le titre exact de l'annonce » le poste visé tel qu'écrit, « la langue de l'annonce » la langue indiquée.
- Analyse : les exigences sont celles que ce poste demande d'ordinaire et ce que le site laisse voir des besoins de l'employeur, marquées comme hypothèses ; les mots-clés viennent du poste visé et du site.
- Lettre : une candidature spontanée, jamais la réponse à une offre (ni « votre annonce », ni « le poste à pourvoir ») ; elle dit pourquoi cet employeur (avec la raison donnée par %(prenom)s s'il y en a une), ce que %(prenom)s peut lui apporter, et demande un échange ou un entretien. Adressée à la personne indiquée s'il y en a une.
- Fiche d'envoi : en « 1. Formulaire », le moyen d'envoi indiqué (e-mail ou lien), sinon « à trouver : page carrière ou contact RH de l'employeur » ; jamais une adresse inventée. En « 0. Avant d'envoyer », rappelle de vérifier le bon interlocuteur."""


class SpontaneeRefusee(Exception):
    pass


def est_spontanee(f):
    """Vrai pour une fiche créée comme candidature spontanée."""
    return SOURCE in (f.get("sources") or []) or bool((f.get("extra") or {}).get("candidature_spontanee"))


def consigne_dossier():
    from . import dossier
    return CONSIGNE_DOSSIER % dossier._valeurs()


def _texte(langue, entreprise, poste, lieu, site, contact, envoi, pourquoi, page):
    t = INTITULES[langue]
    lignes = ["# %s — %s" % (t["titre"], entreprise), "", t["aucune"], "",
              "%s : %s" % (t["employeur"], entreprise), "%s : %s" % (t["poste"], poste)]
    for cle, valeur in (("lieu", lieu), ("site", site), ("contact", contact), ("envoi", envoi)):
        if valeur:
            lignes.append("%s : %s" % (t[cle], valeur))
    if pourquoi:
        lignes += ["", "## %s" % t["pourquoi"], "", pourquoi]
    if page:
        lignes += ["", "## %s" % t["page"], "", page]
    return "\n".join(lignes)


def preparer(entreprise, poste, lieu="", site="", contact="", envoi="", pourquoi="", langue="fr", client=None):
    """La fiche brute prête à ingérer, et ce que la page de l'employeur a donné (ou pourquoi rien)."""
    entreprise, poste, lieu = (entreprise or "").strip(), (poste or "").strip(), (lieu or "").strip()
    site, contact, envoi = (site or "").strip(), (contact or "").strip(), (envoi or "").strip()
    pourquoi = (pourquoi or "").strip()[:NOTE_MAX]
    langue = langue if langue in LANGUES else "fr"
    manque = [n for n, v in (("l'employeur", entreprise), ("le poste visé", poste)) if not v]
    if manque:
        raise SpontaneeRefusee("%s à indiquer" % " et ".join(manque))
    if len(entreprise) > 200 or len(poste) > 200 or len(lieu) > 200 or len(contact) > 200:
        raise SpontaneeRefusee("un champ dépasse 200 caractères")
    if site and not ajout.URL_VALIDE.match(site):
        raise SpontaneeRefusee("lien du site incomplet : https://… suivi d'un domaine comme exemple.ch")
    site = ajout.nettoyer(site) if site else ""
    url_postuler = ""
    if envoi:
        if ajout.URL_VALIDE.match(envoi):
            url_postuler = envoi = ajout.nettoyer(envoi)
        elif not COURRIEL.match(envoi):
            raise SpontaneeRefusee("« Où envoyer » attend une adresse e-mail ou un lien https://…")

    page, lecture = "", "aucun site indiqué"
    if site:
        try:
            page = ajout.texte_de_la_page(site, client or Client(pause=0.3))[:SITE_MAX].strip()
            lecture = "site lu (%d caractères)" % len(page) if page else "site vide"
        except ajout.AjoutRefuse as e:
            lecture = "site illisible : %s" % str(e).split(". Colle")[0]

    cle = normaliser(entreprise) + "|" + normaliser(poste)
    a = Annonce(source=SOURCE, id_source="spontanee-" + hashlib.sha1(cle.encode("utf-8")).hexdigest()[:12],
                entreprise=entreprise, titre=poste, lieu=lieu, url=site, url_postuler=url_postuler,
                texte=_texte(langue, entreprise, poste, lieu, site, contact, envoi, pourquoi, page),
                detail_charge=True)
    from .sources.logiciels import lieu_suisse
    a.canton = lieu_suisse(lieu)[1] if lieu else None
    a.requetes = [ETIQUETTE]
    return a, lecture, {"site": site, "contact": contact, "envoi": envoi, "pourquoi": pourquoi, "langue": langue}


def ajouter(reg, entreprise, poste, lieu="", site="", contact="", envoi="", pourquoi="", langue="fr", client=None):
    """Ajoute la candidature au registre, retenue. Renvoie {empreinte, nouvelle, message}.

    Le même poste chez le même employeur déjà au registre (annonce ou candidature spontanée) n'est pas
    dupliqué : la fiche existante est rendue, sans rien y changer."""
    from . import actions
    a, lecture, infos = preparer(entreprise, poste, lieu, site, contact, envoi, pourquoi, langue, client)
    deja = ingest.connue(reg, a)
    if deja:
        f = reg.get(deja)
        quoi = "Candidature spontanée déjà créée" if est_spontanee(f) else "Ce poste est déjà au registre"
        return {"empreinte": deja, "nouvelle": False,
                "message": "%s : %s — %s (statut « %s »). Rien n'est dupliqué." % (
                    quoi, f["entreprise"], f["titre"], f["statut"])}
    bilan = ingest.ingerer(reg, [a])
    emp = bilan["nouvelles"][0]
    f = reg.get(emp)
    extra = dict(f.get("extra") or {})
    extra["candidature_spontanee"] = dict(infos, le=aujourdhui())
    # Les dates lues sur le site de l'employeur ne sont pas un délai de postulation.
    reg.maj(emp, extra=extra, langue=infos["langue"], texte_origine=TEXTE_ORIGINE, delai_postulation=None)
    reg.noter(emp, "candidature spontanée · %s" % lecture)
    reg.commit()
    try:
        actions.appliquer(reg, emp, "go", {"note": "candidature spontanée"})
    except actions.ActionRefusee as e:      # même poste déjà engagé sous une autre fiche
        return {"empreinte": emp, "nouvelle": True, "refus": True,
                "message": "Candidature spontanée créée, mais pas retenue : %s" % e}
    msg = "Candidature spontanée créée : %s — %s." % (entreprise.strip(), poste.strip())
    if lecture.startswith("site illisible"):
        msg += " Le site de l'employeur n'a pas pu être lu : la lettre s'appuiera sur ce que tu as indiqué."
    return {"empreinte": emp, "nouvelle": True, "message": msg}
