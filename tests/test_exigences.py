"""Niveau des exigences (éliminatoire, complémentaire, atout) et score de profil (`exigences.py`)."""

from conftest import annonce
from jobsearch import evaluation, exigences
from jobsearch.evaluation import Exigence
from jobsearch.moteur import FauxMoteur

from test_evaluation import _ev

ANNONCE = """## Votre profil
- Master en informatique ou titre jugé équivalent requis
- Au minimum 5 ans d'expérience en gestion de produit
- Anglais courant indispensable, allemand un atout
- Expérience des méthodes agiles

**Atouts :**
- Connaissance du secteur bancaire

## Requirements
- Fluent French is a must
- Experience with Figma is preferred

## Ihr Profil
- Sehr gute Deutschkenntnisse sind zwingend
- SAP-Kenntnisse von Vorteil
"""


def _x(texte, couverture="oui", niveau="complementaire", indice=""):
    return Exigence(exigence=texte, couverture=couverture, categorie="competences", appui="", niveau=niveau,
                    indice=indice)


def test_le_niveau_se_lit_dans_les_mots_de_l_annonce():
    """Français, anglais, allemand ; dans le membre de phrase (« anglais indispensable, allemand un
    atout »), puis la phrase, puis l'intitulé de la section (« Atouts : »)."""
    lu = lambda e: exigences.niveau_dans_l_annonce(e, ANNONCE)
    assert lu("Master en informatique ou titre jugé équivalent") == ("eliminatoire", "requis")
    assert lu("5 ans d'expérience en gestion de produit") == ("eliminatoire", "au minimum")
    assert lu("Anglais courant") == ("eliminatoire", "indispensable")
    assert lu("allemand") == ("atout", "un atout")
    assert lu("Connaissance du secteur bancaire") == ("atout", "atouts")
    assert lu("Fluent French") == ("eliminatoire", "must")
    assert lu("Experience with Figma") == ("atout", "preferred")
    assert lu("Sehr gute Deutschkenntnisse") == ("eliminatoire", "zwingend")
    assert lu("SAP-Kenntnisse") == ("atout", "von vorteil")


def test_sans_marqueur_l_annonce_ne_dit_rien():
    assert exigences.niveau_dans_l_annonce("méthodes agiles", ANNONCE) == (None, "")     # ni requis ni atout
    assert exigences.niveau_dans_l_annonce("Kubernetes", ANNONCE) == (None, "")          # absent de l'annonce
    assert exigences.niveau_dans_l_annonce("", ANNONCE) == (None, "")
    assert exigences.niveau_dans_l_annonce("Anglais", "") == (None, "")
    assert exigences.niveau_dans_l_annonce("Anglais", None) == (None, "")


def test_marqueurs_contradictoires_et_faux_amis():
    # Les deux niveaux dans la même phrase, sans membre qui les sépare : on ne tranche pas.
    assert exigences.niveau_dans_l_annonce("Python", "Python, requis ou souhaité selon le profil.") == (None, "")
    # Un membre de phrase qui porte un seul marqueur suffit.
    assert exigences.niveau_dans_l_annonce("Python", "Python requis ou Java souhaité.") == ("eliminatoire", "requis")
    # « vous souhaitez » n'est pas « souhaité », « exigences » n'est pas « exigé », « plus de » n'est pas « un plus ».
    assert exigences.marqueurs("Vous souhaitez relever des exigences élevées avec plus de 5 ans") == {}
    assert exigences.marqueurs("Nice-to-have : Docker ; c'est une condition sine qua non") == {
        "eliminatoire": ["sine qua non"], "atout": ["nice-to-have"]}


def test_classer_les_mots_de_l_annonce_l_emportent_sur_l_ia():
    xs = exigences.classer([
        _x("Experience with Figma", niveau="eliminatoire", indice="must"),     # l'annonce dit « preferred »
        _x("méthodes agiles", niveau="atout", indice="souhaité"),              # indice absent de l'annonce
        _x("Anglais courant", niveau="complementaire"),                        # l'annonce dit « indispensable »
        Exigence.model_construct(exigence="Kubernetes", couverture="oui", categorie="competences", appui="",
                                 niveau="inconnu", indice=""),                 # niveau hors liste
    ], ANNONCE)
    assert [(x.exigence, x.niveau, x.indice) for x in xs] == [
        ("Anglais courant", "eliminatoire", "indispensable"),
        ("Kubernetes", "complementaire", ""),
        ("Experience with Figma", "atout", "preferred"),
        ("méthodes agiles", "atout", ""),
    ]
    assert exigences.classer([], ANNONCE) == [] and exigences.classer(None, ANNONCE) == []


def test_score_pondere_et_plafond_eliminatoire():
    assert exigences.score([]) is None and exigences.score(None, defaut=62) == 62
    tout = [_x("a", "oui", "eliminatoire"), _x("b", "oui"), _x("c", "oui", "atout")]
    assert exigences.score(tout) == 100
    # Un atout manquant pèse peu, un complémentaire partiel un peu plus : 3 + 1 + 0 sur 6.
    assert exigences.score([_x("a", "oui", "eliminatoire"), _x("b", "partiel"), _x("c", "non", "atout")]) == 67
    # Une éliminatoire non couverte plafonne, même si tout le reste l'est.
    beaucoup = [_x("a", "non", "eliminatoire")] + [_x(str(i), "oui") for i in range(10)]
    assert exigences.score(beaucoup) == exigences.PLAFOND_ELIMINATOIRE
    assert exigences.PLAFOND_ELIMINATOIRE < evaluation.CHIFFRE_BAS          # jamais « oui » d'office
    # En partie couverte : pas de plafond.
    assert exigences.score([_x("a", "partiel", "eliminatoire"), _x("b", "oui")]) == 70
    # Une évaluation enregistrée (dictionnaires), d'avant les niveaux : tout compte comme complémentaire.
    assert exigences.score([{"couverture": "oui"}, {"couverture": "non"}]) == 50
    assert exigences.score([{"couverture": "bizarre", "niveau": "eliminatoire"}]) == 0


def test_bilan_par_niveau():
    xs = [_x("a", "oui", "eliminatoire"), _x("b", "non", "eliminatoire"), _x("c", "partiel", "atout")]
    assert exigences.bilan(xs) == [
        {"niveau": "eliminatoire", "libelle": "Éliminatoire", "total": 2, "couvertes": 1, "partielles": 0,
         "manquantes": 1},
        {"niveau": "atout", "libelle": "Atout", "total": 1, "couvertes": 0, "partielles": 1, "manquantes": 0}]
    assert exigences.bilan([]) == [] and exigences.bilan(None) == []
    assert exigences.bilan([{"couverture": "oui"}]) == []                # évaluation d'avant les niveaux
    assert [e.exigence for e in exigences.eliminatoires_manquantes(xs)] == ["b"]


def test_evaluation_calcule_le_score_de_profil_depuis_les_exigences(reg):
    """L'IA dit 70 ; l'anglais est exigé (« indispensable ») et le profil ne l'a pas : le score est
    plafonné, l'avis ne peut pas être oui, et le motif de l'écart le dit."""
    e = annonce(reg, statut="nouvelle", texte=ANNONCE, texte_origine="plateforme")
    ev = _ev(note=45, exigences=[_x("Anglais courant", "non"), _x("Expérience des méthodes agiles", "oui"),
                                 _x("Connaissance du secteur bancaire", "non", "complementaire")])
    evaluation.evaluer_lot(reg, evaluation.a_evaluer(reg, texte_profil="P"), c=FauxMoteur([ev]), texte_profil="P")
    r = evaluation.lire(reg, e)
    assert r["adequation_profil"] == 33                    # 2 sur 3 + 2 + 1 ; sous le plafond de toute façon
    assert [(x["niveau"], x["indice"]) for x in r["resultat"]["exigences"]] == [
        ("eliminatoire", "indispensable"), ("complementaire", ""), ("atout", "atouts")]
    assert r["avis"]["cle"] == "non"
    assert "éliminatoire non couvert : Anglais courant" in reg.get(e)["motif"]


def test_regle_de_la_consigne_et_neutralite():
    consigne = evaluation.consigne()
    assert exigences.REGLE in consigne and "%(" not in consigne
    assert "3 à 6 exigences" not in consigne
