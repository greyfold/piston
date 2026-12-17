"""Le suivi d'une candidature : où elle en est, et tout ce qui s'est passé, dans l'ordre.

L'onglet « Suivi » d'une annonce (dès le oui) montre en haut les grandes étapes (trouvée, oui,
envoyée, entretien, réponse), puis les entretiens avec leurs notes (`entretiens.py`), puis la
chronologie : chaque étape datée, écrite pour la personne, tirée des champs de l'annonce, de
son journal et de ses entretiens. Rien n'est écrit ici : tout se lit.
"""

import datetime as dt
import re

from .db import ENVOYEES, PIPELINE

# Le suivi a un sens dès que la personne a dit oui.
STATUTS_SUIVI = PIPELINE + ["refus"]

# Les clics du tableau de bord qui font une étape (libellé de `actions.TYPES` → ce que la chronologie dit).
# L'envoi, l'accusé et les entretiens se datent par leurs champs, pas par le clic : ils n'y sont pas.
_ETAPES_JOURNAL = {
    "Oui": "Tu as dit oui",
    "Oui annulé": "Oui annulé",
    "Offre": "Offre reçue",
    "Refus": "Refus",
    "Refus annulé": "Refus annulé",
    "Classée sans suite": "Classée sans suite",
    "Réponse reçue": "Réponse de l'employeur",
    "Entretien": "Invitation à un entretien",
    "Preuve Job-Room saisie": "Preuve Job-Room saisie",
    "Refus reporté sur Job-Room": "Refus reporté sur Job-Room",
}
_FINALES = {"Offre", "Refus", "Classée sans suite"}
_TABLEAU = re.compile(r"^tableau de bord · ([^·]+?)(?: · .*)?$")
_RELANCE = re.compile(r"^relance n°(\d+)")


def _jour(v):
    try:
        return dt.date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def trouvee_le(f):
    """Quand l'annonce a été trouvée : son entrée au registre, ou sa publication si elle est plus ancienne. None quand
    cette date vient après le oui ou l'envoi (une annonce reprise d'une ancienne recherche entre au registre bien
    après) : mieux vaut pas de date qu'une date fausse."""
    jours = [j for j in (_jour(f.get("cree_le")), _jour(f.get("publiee_le"))) if j]
    if not jours:
        return None
    t = min(jours)
    apres = [j for j in (_jour(f.get("decision_le")), _jour(f.get("postulee_le"))) if j]
    return None if apres and t > min(apres) else t


def etapes(f, liste_entretiens, aujourdhui=None):
    """Les grandes étapes, pour le Stepper : [{libelle, date, etat}] où `etat` vaut « faite », « en_cours » (là où
    en est la candidature) ou « » (à venir, ou sautée : un refus sans entretien)."""
    auj = aujourdhui or dt.date.today()
    st = f["statut"]
    # Un entretien proposé par mail dont la date n'est pas confirmée n'est pas encore tenu : il est à venir.
    confirmes = [e for e in liste_entretiens if not e.get("a_confirmer")]
    passes = [e for e in confirmes if e["jour"] and e["jour"] <= auj]
    futurs = [e for e in confirmes if e["jour"] and e["jour"] > auj] + \
        [e for e in liste_entretiens if e.get("a_confirmer")]
    envoyee = bool(f.get("postulee_le")) or st in ENVOYEES

    ent = {"libelle": "Entretien" if len(liste_entretiens) < 2 else "%d entretiens" % len(liste_entretiens),
           "date": None, "etat": ""}
    if futurs and st not in ("refus", "offre"):
        ent.update(etat="en_cours", date=futurs[0]["jour"] if futurs[0]["jour"] and futurs[0]["jour"] > auj else None)
    elif passes or st in ("entretien", "offre"):
        ent.update(etat="faite", date=passes[-1]["jour"] if passes else None)
    elif st == "candidature":
        ent["etat"] = "en_cours"

    rep = {"libelle": {"offre": "Offre", "refus": "Refus"}.get(st, "Réponse"), "date": None, "etat": ""}
    if st in ("offre", "refus"):
        rep.update(etat="faite", date=_jour(f.get("reponse_le")))
    elif st == "entretien" and ent["etat"] == "faite":
        rep["etat"] = "en_cours"

    return [
        {"libelle": "Trouvée", "date": trouvee_le(f), "etat": "faite"},
        {"libelle": "Oui", "date": _jour(f.get("decision_le")), "etat": "faite"},
        {"libelle": "Envoyée", "date": _jour(f.get("postulee_le")),
         "etat": "faite" if envoyee else "en_cours" if st == "retenue" else ""},
        ent, rep,
    ]


def chronologie(f, journal, liste_entretiens, aujourdhui=None):
    """Toutes les étapes datées, de la plus ancienne à la plus récente : [{quand, texte, a_venir}]. `quand` est une
    date ISO, suivie de l'heure quand on la connaît (« 2026-12-15 14:00 »). Les entretiens à venir viennent en fin,
    marqués `a_venir`."""
    auj = (aujourdhui or dt.date.today()).isoformat()
    out = []

    def ajouter(quand, texte, rang=3):
        # `rang` ordonne les étapes d'un même jour quand l'heure manque ou trompe (une reprise) : trouvée, oui,
        # envoyée, puis le reste à son heure, la réponse finale en dernier.
        if quand:
            out.append({"quand": str(quand)[:16], "texte": texte, "a_venir": str(quand)[:10] > auj, "_rang": rang})

    trouvee = trouvee_le(f)
    if trouvee:                                    # l'heure d'entrée au registre, quand c'est ce jour-là
        quand = f["cree_le"] if str(f.get("cree_le") or "")[:10] == trouvee.isoformat() else trouvee.isoformat()
        ajouter(quand, "Annonce trouvée" + (" sur %s" % ", ".join(f["sources"]) if f.get("sources") else ""), 0)
    oui_au_journal = False
    # Les invitations reçues par mail : le mail lui-même dit l'étape, le clic qu'il a déclenché ne la répète pas.
    mails = {str(e["courrier"]["recu_le"])[:10]: e["courrier"] for e in liste_entretiens if e.get("courrier")}
    for jour, c in mails.items():
        ajouter(jour, "Invitation à un entretien par mail" + (" : « %s »" % c["objet"] if c.get("objet") else ""))
    for j in journal:
        t = j["texte"]
        m = _TABLEAU.match(t)
        if m and m.group(1).strip() in _ETAPES_JOURNAL:
            cle = m.group(1).strip()
            if cle == "Entretien" and j["quand"][:10] in mails:
                continue
            oui_au_journal |= cle == "Oui"
            texte = _ETAPES_JOURNAL[cle]
            if cle == "Refus" and f.get("motif_refus") and f["statut"] == "refus":
                texte += " · %s" % f["motif_refus"]
            ajouter(j["quand"], texte, 1 if cle == "Oui" else 4 if cle in _FINALES else 3)
        elif _RELANCE.match(t):
            ajouter(j["quand"], "Relance n°%s" % _RELANCE.match(t).group(1))
        elif t.startswith("note · "):
            ajouter(j["quand"], "Note : %s" % t[len("note · "):])
    if not oui_au_journal and f.get("decision_le"):
        ajouter(f["decision_le"], "Tu as dit oui", 1)
    if f.get("postulee_le"):
        ajouter(f["postulee_le"], "Candidature envoyée" + (" · %s" % f["canal_envoi"] if f.get("canal_envoi") else ""), 2)
    if f.get("accuse_le"):
        ajouter(f["accuse_le"], "Accusé de réception")
    for e in liste_entretiens:
        if e.get("a_confirmer") and e.get("courrier") and e["date"] == str(e["courrier"]["recu_le"])[:10]:
            continue                               # date encore inconnue : l'invitation suffit
        ajouter("%s %s" % (e["date"], e["heure"]) if e.get("heure") else e["date"],
                e["titre"] + (" avec %s" % e["avec"] if e.get("avec") else "")
                + (" · date à confirmer" if e.get("a_confirmer") else ""))
    out.sort(key=lambda x: (x["quand"][:10], x.pop("_rang"), x["quand"]))
    return out
