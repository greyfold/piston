"""Dossier de candidature, produit dès le clic sur Go.

Suit la méthode « Candidature ciblée » livrée avec l'application : analyse (angle
proposé en tête, exigences, écarts), CV adapté (titre exact de l'annonce,
puces du CV maître), lettre (langue de l'annonce, quatre paragraphes, au plus
une anecdote, prête à envoyer), fiche d'envoi. Rien d'inventé : un chiffre
vient de Preuves.md ou n'existe pas.

Quatre tâches du moteur IA (Claude Code, abonnement de l'utilisateur), profil
et méthode en contexte fixe, donc en cache. Le dossier est écrit
dans `data/dossiers/`, mesuré (couverture des
mots-clés, `motscles.py`), contrôlé (CQ), puis rendu en Word. Un contrôle qui
échoue ne bloque rien : le dossier passe « à revoir » avec la liste des points.

La méthode, les modèles Word et la mesure sont ceux livrés avec l'application
(`modeles/`, `ats.py`) ; le profil vient de la base Parcours (`parcours.py`).
"""

import datetime as dt
import json
import re
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from . import adresses, evaluation, hote, moteur, profil
from .config import DATA
from .db import Registre, maintenant
from .prefilter import langue

SCHEMA = """
CREATE TABLE IF NOT EXISTS dossiers (
  empreinte TEXT PRIMARY KEY, etat TEXT NOT NULL, debut TEXT, fin TEXT, chemin TEXT,
  couverture INTEGER, controles TEXT, erreur TEXT, etape TEXT
);
"""
MOTS_PAR_PAGE = 430      # constat du 27.10 : CV JTI, 365 et 511 mots sur ses deux premières pages A4
RACCOURCIS_MAX = 2       # demandes de raccourci au plus, après quoi le contrôle CQ-13 signale le dépassement
INTERROMPU_MIN = 30      # un dossier « en cours » plus vieux : sa tâche est morte (tableau de bord redémarré)
ATTENTE_IA_MIN = 15       # le temps laissé à la VM et à l'IA pour répondre avant de dire l'échec (< INTERROMPU_MIN)
REPRISE_PAUSE_S = 15
ETAPE_REVISION = "révision du CV"   # l'étape d'un dossier « en cours » dont seul le CV se révise

FICHIERS = (("analyse", "Analyse.md"), ("cv", "CV.md"), ("lettre", "Lettre.md"), ("envoi", "Envoi.md"))
ETAPES = {"analyse": "analyse de l'annonce", "cv": "CV adapté", "lettre": "lettre", "envoi": "fiche d'envoi",
          "finition": "Word, PDF et contrôles"}
# Langues dans lesquelles un dossier s'écrit : celles que la date de la lettre et la détection de langue connaissent.
LANGUES_DOSSIER = {"fr": "français", "de": "allemand", "en": "anglais"}


def langue_dossier(f):
    """La langue du CV, de la lettre et de la fiche d'envoi : celle que la personne a choisie pour ce dossier
    (`extra.langue_dossier`), sinon celle de l'annonce."""
    choisie = ((f or {}).get("extra") or {}).get("langue_dossier")
    return choisie if choisie in LANGUES_DOSSIER else (f or {}).get("langue")


def langue_choisie(f):
    """La langue choisie pour ce dossier quand elle n'est pas celle de l'annonce, sinon None."""
    l = langue_dossier(f)
    return l if l and l != (f or {}).get("langue") else None


def choisir_langue(reg, emp, langue):
    """Retient la langue du dossier de cette annonce ; celle de l'annonce (ou une valeur vide) efface le choix.
    Lève ValueError pour une langue inconnue ou une annonce introuvable. Rend la langue du dossier."""
    f = reg.get(emp)
    if not f:
        raise ValueError("annonce introuvable")
    langue = (langue or "").strip().lower()
    if langue and langue not in LANGUES_DOSSIER:
        raise ValueError("langue inconnue : %s" % langue[:20])
    extra = dict(f.get("extra") or {})
    if not langue or langue == f.get("langue"):
        extra.pop("langue_dossier", None)
    else:
        extra["langue_dossier"] = langue
    reg.maj(emp, extra=extra)
    choisie = extra.get("langue_dossier")
    reg.noter(emp, "dossier · langue : %s" % (LANGUES_DOSSIER[choisie] if choisie else "celle de l'annonce"))
    reg.commit()
    return langue_dossier(dict(f, extra=extra))


LANGUE_CHOISIE = """%(prenom)s a choisi d'écrire ce dossier en %(langue)s, et non dans la langue de l'annonce. Partout où les règles et la méthode disent « la langue de l'annonce », lis « %(langue)s » : CV (intitulés de sections compris), lettre, fiche d'envoi et réponses aux questions standard sont rédigés directement en %(langue)s, jamais traduits mot à mot. Le titre du CV reste le titre exact de l'annonce. Les mots-clés de l'annonce se reprennent par leur équivalent usuel en %(langue)s. Si une version précédente d'une pièce est fournie dans une autre langue, réécris-la en %(langue)s en gardant ses choix et son contenu."""

NOM_METHODE = "Candidature ciblée.md"      # nom du document de la méthode, dans le contexte de Claude

REGLES = """Tu prépares le dossier de candidature de %(nom)s pour une annonce à laquelle %(prenom)s a dit Go. Tu suis la méthode « Candidature ciblée » fournie, et ces règles absolues :
- Rien d'inventé : ni chiffre, ni nom, ni date, ni anecdote. Un chiffre vient des preuves ou du parcours (Preuves.md, base Parcours) ou n'existe pas. Un mot-clé absent ne se comble que s'il correspond à quelque chose de vrai ; sinon c'est un écart, traité honnêtement dans la lettre.
- Le titre du CV reprend le titre exact de l'annonce%(accord_titre)s.
- Le CV et la lettre sont dans la langue de l'annonce, rédigés directement dans cette langue (jamais une traduction mot à mot). Les mots-clés viennent du texte original de l'annonce.
- Aucun tiret cadratin (—). Une puce par ligne. Aucun lien [[...]], aucune référence P-xx ou E-n, aucun tag d'angle dans le CV ou la lettre.
- Lettre : une page, au style de « Style d'écriture », jamais « ravi de », au plus une anecdote tirée des preuves ou du parcours et portée par une force de « Forces VIA » qui répond à un signal de l'annonce, sans jamais nommer le test. Prête à envoyer : aucun champ à compléter, salutation neutre si le destinataire est inconnu.%(accord)s"""
CONSIGNE = REGLES + """
Réponds uniquement par le contenu Markdown demandé, sans préambule."""

# L'accord des intitulés de poste et de la lettre, d'après la civilité du profil (`profil.accord`). Sans civilité,
# rien n'est dit : l'intitulé garde la forme de l'annonce, comme avant.
ACCORDS = {
    "feminin": """
- Accord au féminin : chaque intitulé de poste du CV (le titre repris de l'annonce comme les postes occupés) prend sa forme féminine usuelle dans la langue du document (« Cheffe de projet », « Directrice », « Projektleiterin », « Direttrice »), sans écriture inclusive ni double forme ; un intitulé sans forme féminine (« Responsable », « Product Owner », « Manager » en anglais) reste tel quel. Dans la lettre, les accords qui portent sur %(prenom)s se font au féminin.""",
    "masculin": """
- Accord au masculin : chaque intitulé de poste du CV (le titre repris de l'annonce comme les postes occupés) prend sa forme masculine usuelle dans la langue du document (« Chef de projet », « Directeur », « Projektleiter », « Direttore »), sans écriture inclusive ni double forme. Dans la lettre, les accords qui portent sur %(prenom)s se font au masculin.""",
    "neutre": """
- Accord neutre, demandé par %(prenom)s : chaque intitulé de poste du CV prend sa forme épicène s'il en a une (« Responsable », « Spécialiste »), sinon la forme inclusive que l'annonce emploie (« Chef·fe de projet », « Projektleiter:in »), sinon il reste tel quel ; jamais un autre intitulé. Dans la lettre, des tournures sans accord genré.""",
}

# Guides de Harvard (Mignone Center for Career Success), retenus le 27.10 et résumés ici :
# careerservices.fas.harvard.edu/resources/create-a-strong-resume/ (CV et lettre) et
# careerservices.fas.harvard.edu/ai-resumes-and-cover-letters/ (l'IA relit et adapte, elle n'invente pas).
# HARVARD s'applique à chaque écriture du CV : première version, raccourci ou révision.
HARVARD = """Règles du guide de CV de Harvard, à appliquer à chaque puce et chaque section :
- Taillé pour ce poste : tout ne doit pas s'y rapporter directement, mais le CV montre les compétences que cet employeur valorise ; ce qui ne les sert pas se résume ou disparaît.
- Langue précise plutôt que générale, active plutôt que passive, sobre plutôt qu'ampoulée : écrire pour dire, pas pour impressionner.
- Chaque puce commence par un verbe d'action précis (diriger, lancer, concevoir, négocier, optimiser…), au passé pour un poste terminé, au présent pour le poste actuel, sans répéter le même verbe d'une puce à l'autre ; jamais « responsable de », « chargé de », « participé à ».
- Une puce = action + objet + résultat. Le résultat est chiffré si le chiffre vient des preuves, sinon qualifié par son effet concret ; montrer des résultats, pas des tâches.
- Aucun pronom (ni je, ni nous), aucun style narratif, aucune familiarité, aucune abréviation de mot courant. Les termes techniques, outils et verbes de l'annonce s'écrivent exactement sous sa forme, pour les logiciels de tri : sigle si elle écrit le sigle (UX, HTML, API…), toutes lettres suivies du sigle si elle l'écrit en toutes lettres (« Hypertext Markup Language (HTML) ») ; un sigle absent de l'annonce, interne ou rare, s'explique une fois.
- Lisible en quelques secondes, par une personne comme par un logiciel de tri : puces courtes, mots-clés visibles.
- Mots-clés en gras : dans le profil et dans chaque puce d'expérience, mettre en gras (« **…** ») ce qui répond le plus directement à une exigence de l'annonce (compétence, outil, méthode, domaine ou résultat clé), sous la forme exacte de l'annonce. Un à quatre mots par passage, jamais une phrase entière ni un verbe d'action seul ; au plus deux passages par puce et trois dans le profil ; une puce sans lien direct avec l'annonce reste sans gras. Le recruteur qui ne lit que le gras voit pourquoi ce profil répond au poste.
- Dans chaque section, ordre chronologique inversé. Aucun trou inexpliqué dans le parcours.
- Profil en deux ou trois lignes au plus, sans « je » ni aucun pronom, au style des puces : ce que la personne apporte à ce poste.
- Pas de photo, d'âge, de mention du genre (accorder un intitulé n'en est pas une), d'état civil, de nationalité ni de références : l'en-tête garde l'adresse, le téléphone, l'e-mail, le site et LinkedIn.
- L'IA adapte, elle n'est pas l'auteur : partir des puces du CV maître, des preuves et des réalisations du parcours, les reformuler pour ce poste ; aucune formule générique qui pourrait figurer dans n'importe quel CV.
- Chaque ligne doit pouvoir être défendue en entretien, exemple à l'appui ; ce qui ne le peut pas disparaît.
- Pour les logiciels de tri : compétences listées explicitement, mots-clés de l'annonce placés dans la puce qui les prouve, pas seulement empilés.
- Avant de répondre, relis le CV comme le recruteur de cette annonce : il voit en quelques secondes les points forts pour le poste, sans répétition, sans écart passé sous silence ni affirmation inexacte ; corrige ce qui manque.
- Mise en page et style figés : exactement le format ci-dessous, ligne par ligne ; seul le contenu s'adapte. Trois écarts voulus au CV maître (décidés le 27.10) : l'expérience passe avant les compétences, le profil s'écrit sans « je », la nationalité sort de l'en-tête.

Format du CV.md (le Word et le PDF en dépendent ; ne rien y changer) :
# <Prénom Nom>
## <titre exact de l'annonce, sans mention de genre comme (m/f/d) ou (h/f), accordé selon la règle d'accord s'il y en a une>
<adresse> | <téléphone> | <e-mail> | <site> | <LinkedIn>
## <Profil>
<deux ou trois lignes, les termes clés pour ce poste en **gras**>
## <Expérience>
### <intitulé du poste>
**<employeur>** | <lieu> | MM.AAAA – MM.AAAA
- <puce, ses termes clés pour l'annonce en **gras**>
(un poste ancien sans puces garde ses deux lignes ### et **employeur**)
## <Compétences>
- **<bloc> :** <terme>, <terme>, <terme>
## <Formation>
- <diplôme> | <école> | <dates>
## <Certifications>
- <nom> | <organisme> | MM.AAAA
## <Langues>
- <langue> : <niveau>
Intitulés de sections dans la langue de l'annonce ; le gras seulement sur l'employeur, le nom des blocs de compétences et les termes clés de l'annonce dans le profil et les puces d'expérience (jamais dans l'en-tête, les intitulés, la liste des compétences, la formation, les certifications ni les langues) ; le séparateur est toujours « | »."""

HARVARD_LETTRE = """Règles des guides de Harvard pour la lettre : adressée à une personne nommée si l'annonce en donne une ; adaptée à cette organisation, avec ce que l'annonce et les données disent d'elle ; concise et factuelle, sans langue ampoulée ; chaque compétence avancée est appuyée par un exemple précis et exact du parcours ou des preuves, relié à une exigence de l'annonce ; « je » sans excès. Avant de répondre, relis-la comme le recruteur : montre-t-elle ce que la personne apporte à l'entreprise ? Est-ce sa voix ? Se lit-elle d'une traite à voix haute ? Corrige ce qui manque."""

PIECES = {
    "analyse": """Écris Analyse.md. Commence exactement par « ## Angle proposé » (%(angles)s, et pourquoi en trois phrases). Puis : « ## Exigences » (explicites, implicites, signaux culturels ; classées éliminatoires, complémentaires et atouts comme dans l'évaluation, avec le mot de l'annonce qui en décide : « requis », « un atout »…), « ## Correspondance » (chaque exigence majeure → preuve P-xx, élément E-n du parcours ou poste), « ## Écarts assumés » (et comment la lettre les traite), « ## Mots-clés de l'annonce » (15 à 25 termes, dans la langue de l'annonce, ceux des exigences éliminatoires d'abord, marqués présent / à aligner / écart), « ## Questions en attente » (hypothèses prises faute d'information ; vide si aucune). Tu peux citer P-xx et E-n ici : c'est une note de travail.""",
    "cv": """Écris CV.md, le CV adapté. Première ligne : « # %(nom)s », deuxième : « ## <titre exact de l'annonce, accordé selon la règle d'accord s'il y en a une> ». Puis les sections usuelles dans la langue de l'annonce, dans cet ordre : profil, expérience, compétences, formation, certifications, langues ; une seule colonne, dates au format MM.AAAA. Puces choisies et réordonnées depuis le CV maître (ou les réalisations de la base Parcours) pour l'angle retenu ; mots-clés de l'annonce repris seulement s'ils sont vrais. Aucune référence P-xx ni E-n, aucun lien, aucun tiret cadratin. Chaque poste récent, et tout poste qui sert l'annonce, porte trois à quatre puces : les réalisations du parcours qui la servent le mieux (toutes s'il en a moins de trois) ; jamais une ou deux puces sur un tel poste quand le parcours en fournit davantage. Le CV tient sur %(pages_cv)s pages A4 au plus, soit %(mots_cv)s mots environ, et les remplit : la place se gagne d'abord sur les postes anciens, éloignés de l'annonce ou menés en parallèle d'un autre (ligne d'en-tête seule, ou retirés s'ils ne laissent aucun trou dans le parcours), sur des puces tenues en une ligne et des compétences resserrées sur l'annonce, jamais en vidant les postes récents. Section formation : %(formations)s
Section certifications : %(certifications)s
Section langues : %(langues)s

""" + HARVARD.replace("%", "%%"),
    "lettre": """Écris Lettre.md. Avant la lettre, une note de travail de deux lignes au plus (anecdote choisie et pourquoi), puis une ligne « --- », puis la lettre elle-même dans la langue de l'annonce : la ligne de lieu et date avec la date du jour fournie (« %(ville)s, le 26 octobre 2026 », ou son équivalent dans la langue de l'annonce ; aucune adresse au-dessus, ni celle de %(prenom)s ni celle de l'employeur : l'application les pose), objet, salutation, quatre paragraphes (accroche sur le problème de l'entreprise, preuve principale, %(differenciateur)s, clôture avec demande d'entretien), formule finale, « %(nom)s ». Aucun tiret cadratin, aucun champ à compléter.

""" + HARVARD_LETTRE.replace("%", "%%"),
    "envoi": """Écris Envoi.md, la fiche d'envoi, avec exactement ces rubriques : « ## 0. Avant d'envoyer » (alertes : délai, poste peut-être pourvu, signaux relevés), « ## 1. Formulaire » (lien officiel de postulation tel qu'il figure dans les données ; ne jamais en inventer un), « ## 2. Pièces » (CV, lettre, certificats de travail, CFC), « ## 3. Réponses aux questions standard » (dans la langue de l'annonce : disponibilité, taux, langues, formation la plus élevée, motivation en 200 caractères), « ## 4. Prétentions salariales » (fourchette réaliste pour ce poste, appuyée sur l'estimation fournie et son raisonnement ; jamais un plancher). Rien après la rubrique 4. Dans « 0. Avant d'envoyer », signale aussi toute consigne de l'annonce ou de l'employeur sur l'usage de l'IA pour préparer une candidature ; s'il n'y en a pas, n'en dis rien.""",
}


def _valeurs():
    """Ce que les consignes tirent du profil (page Profil)."""
    p = profil.charger()
    angles = profil.lire(p, "evaluation.angles") or []
    diff = profil.lire(p, "dossier.differenciateur")
    accord = profil.accord(p)
    return {
        "nom": profil.nom_complet(), "prenom": profil.prenom(),
        "accord": ACCORDS[accord] % {"prenom": profil.prenom()} if accord in ACCORDS else "",
        "accord_titre": ", accordé selon la règle d'accord ci-dessous" if accord in ACCORDS else "",
        "ville": profil.identite().get("ville") or "Localité",
        "angles": "un des %s angles" % profil.nombre_fr(len(angles)) if angles else "un des angles de la méthode",
        "differenciateur": "différenciateur " + diff if diff else "différenciateur",
        "pages_cv": PAGES_CV, "mots_cv": MOTS_PAR_PAGE * PAGES_CV,
        "formations": _formations(profil.lire(p, "dossier.formations") or []),
        "certifications": _certifications(profil.lire(p, "dossier.certifications") or []),
        "langues": _langues(profil.lire(p, "dossier.langues") or []),
    }


def _formations(liste):
    if not liste:
        return "celle du CV maître, chaque diplôme une seule fois."
    return ("les diplômes de la liste ci-dessous, qui fait foi (diplôme | établissement | année d'obtention) et "
            "remplace la formation du CV maître : chacun une seule fois ; ordre chronologique inversé ; un diplôme "
            "sans année est en cours, dis-le sans inventer de date ; titre traduit dans la langue de l'annonce "
            "seulement s'il n'a pas de nom officiel dans cette langue.\n"
            + "".join("- %s\n" % x for x in liste))


def _certifications(liste):
    if not liste:
        return "celles du CV maître, chacune une seule fois."
    return ("celles de la liste ci-dessous, qui fait foi (noms, organismes, dates) et remplace celle du CV maître : "
            "chacune une seule fois, même si le CV maître ou les preuves la citent sous un autre nom ou une autre date ; "
            "les cours d'une même série chez le même organisme tiennent sur une ligne ; ordre chronologique inversé ; "
            "nom traduit dans la langue de l'annonce seulement s'il n'a pas de nom officiel dans cette langue.\n"
            + "".join("- %s\n" % c for c in liste))


def _langues(liste):
    if not liste:
        return "celles du CV maître, chacune une seule fois."
    return ("celles de la liste ci-dessous, qui fait foi (langue | niveau | attestation éventuelle) et remplace celle "
            "du CV maître : chacune une seule fois ; nom de la langue et niveau traduits dans la langue de l'annonce. "
            "Le niveau est une auto-évaluation sur l'échelle européenne : jamais « certifié », « attesté », « diplôme » "
            "ni nom de test ou de certificat qui ne figure pas sur sa ligne ; une attestation donnée se cite telle quelle, "
            "entre parenthèses après le niveau.\n"
            + "".join("- %s\n" % x for x in liste))


PAGES_CV = 2                 # pages A4 au plus : un CV plus long est raccourci par Claude


def lignes_par_page(pdf):
    """Lignes de texte de chaque page du PDF (pypdf), None si le PDF est absent ou illisible."""
    if not pdf or not Path(pdf).exists():
        return None
    try:
        from pypdf import PdfReader
        pages = PdfReader(str(pdf)).pages
        return [sum(1 for l in (p.extract_text(extraction_mode="layout") or "").splitlines() if l.strip())
                for p in pages]
    except Exception:
        return None


def nombre_pages(pdf):
    """Pages d'un PDF (Chrome et LibreOffice écrivent un objet /Type /Page par page), None sans PDF."""
    if not pdf or not Path(pdf).exists():
        return None
    return len(re.findall(rb"/Type\s*/Page\b", Path(pdf).read_bytes())) or None


def consigne():
    return CONSIGNE % _valeurs()


def regles_absolues():
    """Les règles absolues du dossier, sans la consigne de réponse en Markdown (une retouche répond en JSON)."""
    return REGLES % _valeurs()


def pieces_a_ecrire():
    v = _valeurs()
    return {k: gabarit % v for k, gabarit in PIECES.items()}


def prefixe_fichier():
    """« Prenom-Nom » sans accents : début des noms de fichiers Word et PDF."""
    i = profil.identite()
    nom = "-".join(x for x in (i.get("prenom"), i.get("nom")) if x) or "Candidature"
    return re.sub(r"[^A-Za-z0-9]+", "-", evaluation_plier(nom)).strip("-")


def _schema(reg):
    reg.cx.executescript(SCHEMA)
    if "etape" not in {r[1] for r in reg.cx.execute("PRAGMA table_info(dossiers)")}:
        reg.cx.execute("ALTER TABLE dossiers ADD COLUMN etape TEXT")      # 27.10 : avancement affiché


def _etape(reg, emp, cle):
    n = list(ETAPES).index(cle) + 1
    reg.cx.execute("UPDATE dossiers SET etape=? WHERE empreinte=?", ("%d/%d · %s" % (n, len(ETAPES), ETAPES[cle]), emp))
    reg.commit()


def contexte_fixe():
    """Méthode (style et forces par défaut compris) + profil (base Parcours) : identique pour
    tous les dossiers (mis en cache)."""
    return methode_de_base() + "\n\n" + evaluation.profil()


def methode_de_base():
    """La méthode « Candidature ciblée » livrée avec l'application (style et forces par défaut
    compris)."""
    from . import modeles
    return "<document nom=\"%s\">\n%s\n</document>" % (NOM_METHODE, modeles.methode())


def nom_dossier(f):
    propre = lambda t, n: re.sub(r"\s+", " ", re.sub(r"[\\/:*?\"<>|]", "-", t or "")).strip()[:n]
    return "%s - %s - %s" % (dt.date.today().isoformat(), propre(f["entreprise"], 40), propre(f["titre"], 60))


def nom_fichier(f, piece):
    court = lambda t: re.sub(r"[^A-Za-z0-9]+", "-", re.sub(r"\b(SA|AG|Sàrl|SARL|GmbH|Ltd)\b", "", evaluation_plier(t))).strip("-")[:40]
    base = prefixe_fichier() + {"cv": "-CV", "lettre": "-Cover-Letter"}[piece]
    return "%s-%s-%s.docx" % (base, court(f["entreprise"]), court(f["titre"]))


def evaluation_plier(t):
    import unicodedata
    t = unicodedata.normalize("NFKD", t or "")
    return "".join(ch for ch in t if not unicodedata.combining(ch))


# --- Fiche d'envoi : ce qui ne regarde pas l'IA ---------------------------------------

# La réponse à « assignation par l'ORP » et la rubrique Job-Room s'écrivent ici, sans Claude :
# elles diraient à l'IA que la personne est inscrite au chômage, une donnée sensible (nLPD,
# art. 5 : mesures d'aide sociale). Elles ne dépendent que de l'annonce et du registre.
ORP = "- Assignation par l'ORP : non"


def completer_envoi(texte, f):
    """Envoi.md tel que Claude l'a écrit (rubriques 0 à 4), complété de la ligne ORP en
    rubrique 3 et de la rubrique « 5. Job-Room » (raison sociale, adresse, poste exact)."""
    texte = re.split(r"(?m)^## 5\.", texte, maxsplit=1)[0].rstrip()
    if "ORP" not in texte:
        m = re.search(r"(?m)^## 4\.", texte)
        if m:
            texte = texte[:m.start()].rstrip() + "\n" + ORP + "\n\n" + texte[m.start():]
        else:
            texte += "\n" + ORP
    adresse = (f.get("extra") or {}).get("adresse_employeur")
    cellule = lambda t: re.sub(r"\s*\|\s*", " / ", t or "?").strip()
    lignes = ["## 5. Job-Room", "", "À saisir après l'envoi seulement.", "", "| Champ | Valeur |", "|---|---|",
              "| Raison sociale | %s |" % cellule(f.get("entreprise")),
              "| Lieu | %s |" % (cellule(adresses.en_ligne(adresse)) if adresse else
                                 "adresse à compléter" + (" (lieu de l'annonce : %s)" % cellule(f["lieu"]) if f.get("lieu") else "")),
              "| Désignation exacte du poste | %s |" % cellule(f.get("titre"))]
    if adresse and adresse.get("origine"):
        lignes += ["", "Adresse : %s." % adresse["origine"]]
    return texte + "\n\n" + "\n".join(lignes) + "\n"


# --- Production ---------------------------------------------------------------------


def _appel(c, systeme_fixe, consigne_piece, donnees):
    """Une pièce par le moteur `c` : consigne et contexte fixes, texte libre, aucun outil."""
    t = moteur.Tache("dossier", consigne(), contexte=systeme_fixe, modele=evaluation.MODELE,
                     effort="high", delai_s=900)
    r = c.executer(t, donnees + "\n\n<tache>\n" + consigne_piece + "\n</tache>")
    return r.texte.strip() + "\n"


def _donnees(f, ev, pieces):
    blocs = ["Date du jour : %s\n\n<annonce>\nEntreprise : %s\nIntitulé exact : %s\nLieu : %s\nLien de postulation : %s\nLien de l'annonce : %s\n"
             "Langue du texte : %s\n\n%s\n</annonce>" % (
                 dt.date.today().isoformat(), f["entreprise"], f["titre"], f.get("lieu") or "?", f.get("url_postuler") or "(aucun connu)",
                 f.get("url") or "(aucun)", f.get("langue") or "?", f.get("texte") or "")]
    from .spontanee import consigne_dossier, est_spontanee
    if est_spontanee(f):                # pas d'annonce : la consigne fixe se lit pour un employeur choisi
        blocs.append("<candidature_spontanee>\n%s\n</candidature_spontanee>" % consigne_dossier())
    choisie = langue_choisie(f)
    if choisie:                         # la langue du dossier n'est pas celle de l'annonce
        blocs.append("<langue_dossier>\n%s\n</langue_dossier>" % LANGUE_CHOISIE % {
            "prenom": profil.prenom(), "langue": LANGUES_DOSSIER[choisie]})
    adresse = (f.get("extra") or {}).get("adresse_employeur")
    if adresse:
        blocs.append("<adresse_employeur>\n%s\n</adresse_employeur>" % adresses.en_ligne(adresse))
    if ev:
        blocs.append("<evaluation>\n%s\n</evaluation>" % json.dumps(ev["resultat"], ensure_ascii=False))
    for nom, contenu in pieces.items():
        blocs.append("<%s>\n%s\n</%s>" % (nom, contenu, nom))
    return "\n\n".join(blocs)


TEXTE_ABSENT = ("texte de l'annonce absent, un CV ne se construit pas sur un titre : colle-le sur la page de "
                "l'annonce (onglet Sources, « Coller le texte »)")


class DossierOccupe(evaluation.EvaluationImpossible):
    """Un autre processus (un passage, un autre tableau de bord) prépare déjà ce dossier."""


@contextmanager
def _en_production(emp):
    """Tenu pendant toute la préparation d'un dossier, dans le processus qui la fait : le système le
    libère si ce processus meurt (application quittée). Rend faux s'il est tenu ailleurs."""
    with hote.verrou(DATA / "verrous" / ("dossier-%s.lock" % emp)) as pris:
        yield pris


def en_production_ailleurs(emp):
    return hote.tenu(DATA / "verrous" / ("dossier-%s.lock" % emp))


def demarrer(reg, emp):
    """Marque le dossier « en cours ». Lève EvaluationImpossible s'il ne peut pas se faire."""
    _schema(reg)
    f = reg.get(emp)
    if not f:
        raise evaluation.EvaluationImpossible("annonce introuvable")
    if not f.get("texte"):
        raise evaluation.EvaluationImpossible(TEXTE_ABSENT)
    dossier = DATA / "dossiers" / nom_dossier(f)
    dossier.mkdir(parents=True, exist_ok=True)
    avant = reg.cx.execute("SELECT etat, chemin FROM dossiers WHERE empreinte=?", (emp,)).fetchone()
    if avant and avant["etat"] != "en_cours" and avant["chemin"]:     # refait : pas une reprise ni un second appel
        _garder_precedente(Path(avant["chemin"]), dossier)
    reg.cx.execute("INSERT INTO dossiers (empreinte, etat, debut, chemin, etape) VALUES (?,?,?,?,?) ON CONFLICT(empreinte) "
                   "DO UPDATE SET etat=excluded.etat, debut=excluded.debut, chemin=excluded.chemin, "
                   "etape=excluded.etape, fin=NULL, erreur=NULL",
                   (emp, "en_cours", maintenant(), str(dossier), "démarrage"))
    reg.commit()
    return f, dossier


PRECEDENTE = "%s.avant-refaire.md"      # la version d'une pièce avant « Refaire », dans le dossier refait

MISE_A_JOUR = """Ce dossier a déjà une version de cette pièce (<%(piece)s_precedent>) : %(prenom)s la refait pour appliquer les règles actuelles ou un nouveau modèle de mise en page, pas pour en changer le contenu. Pars de cette version : garde ses choix, ses formulations, ses puces et leur ordre. Ne change que ce que les règles ci-dessus exigent et qu'elle ne respecte pas (format, longueur, nombre de puces par poste : un poste qui en a trop peu se complète avec les réalisations du parcours), ce que demandent les retouches du dossier, et ce que l'annonce ou le profil ont changé depuis."""


def _garder_precedente(ancien, dossier):
    """Le dossier est refait : chaque pièce de la version d'avant est copiée dans le dossier refait (le même s'il
    est refait le jour même), pour que la nouvelle version en parte et qu'elle reste à portée de main."""
    for _, fichier in FICHIERS:
        source, copie = ancien / fichier, dossier / (PRECEDENTE % Path(fichier).stem)
        texte = source.read_text(encoding="utf-8") if source.is_file() else ""
        if texte.strip():
            copie.write_text(texte, encoding="utf-8")
        elif copie.exists():
            copie.unlink()                      # celle d'un « Refaire » plus ancien ne vaut plus


def _precedentes(dossier):
    """Les pièces de la version d'avant « Refaire » ; vide pour un premier dossier."""
    pieces = {}
    for piece, fichier in FICHIERS:
        copie = dossier / (PRECEDENTE % Path(fichier).stem)
        if copie.is_file():
            pieces[piece] = copie.read_text(encoding="utf-8")
    return pieces


def produire(reg, emp, c=None, reprise=False):
    """Produit le dossier complet. Renvoie l'état final ('pret' ou 'a_revoir').
    `reprise` : les pièces déjà écrites par la préparation interrompue sont gardées, la suite repart de là."""
    with _en_production(emp) as pris:
        if not pris:
            raise DossierOccupe("ce dossier est déjà en préparation")
        return _produire(reg, emp, c, _deja_ecrites(reg, emp) if reprise else {})


def _deja_ecrites(reg, emp):
    """Les pièces qu'une préparation interrompue avait déjà écrites, dans l'ordre (chacune s'appuie sur
    les précédentes) : celles du dossier modifiées depuis son début, jusqu'à la première qui manque."""
    _schema(reg)
    r = reg.cx.execute("SELECT debut, chemin FROM dossiers WHERE empreinte=? AND etat='en_cours'", (emp,)).fetchone()
    if not r or not r["debut"] or not r["chemin"]:
        return {}
    try:
        debut = dt.datetime.fromisoformat(r["debut"]).timestamp()
    except ValueError:
        return {}
    pieces = {}
    for piece, fichier in FICHIERS:
        chemin = Path(r["chemin"]) / fichier
        texte = chemin.read_text(encoding="utf-8").strip() if chemin.is_file() and chemin.stat().st_mtime >= debut else ""
        if not texte:
            break
        pieces[piece] = chemin.read_text(encoding="utf-8")
    return pieces


def _produire(reg, emp, c, deja):
    f, dossier = demarrer(reg, emp)
    if adresses.renseigner(reg, emp):           # pour la preuve Job-Room (NPA / Lieu obligatoires)
        f = reg.get(emp)
    if deja:
        reg.noter(emp, "dossier repris après l'arrêt de l'application · %d pièce(s) déjà écrite(s)" % len(deja))
    reg.commit()                                # aucune écriture ouverte pendant les appels au moteur
    try:
        c = c or moteur.ouvrir()
        fixe = contexte_fixe()
        ev = evaluation.lire(reg, emp)
        (dossier / "Annonce.md").write_text("# %s — %s\n\n%s\n\n%s\n" % (
            f["entreprise"], f["titre"], f.get("url") or "", f.get("texte") or ""), encoding="utf-8")
        from . import retouches
        retouches.integrer_au_dossier_refait(reg, emp)       # les retouches à valider sont reprises ci-dessous
        # ce que les retouches ont appris : celles de ce dossier (un dossier refait les garde), puis les préférences
        prefs = {p: retouches.consignes_apprises(reg, p, emp) for p in retouches.PIECES}
        reg.commit()
        pieces, precedentes = {}, _precedentes(dossier)
        for piece, fichier in FICHIERS:
            if piece in deja:
                pieces[piece] = deja[piece]
                continue
            _etape(reg, emp, piece)
            consigne_piece, autour = pieces_a_ecrire()[piece], dict(pieces)
            if piece in precedentes:            # refait : mise à jour de la version d'avant, pas réécriture
                consigne_piece += "\n\n" + MISE_A_JOUR % dict(_valeurs(), piece=piece)
                autour[piece + "_precedent"] = precedentes[piece]
            pieces[piece] = _appel(c, fixe, consigne_piece, _avec(_donnees(f, ev, autour), prefs.get(piece)))
            if piece == "envoi":
                pieces[piece] = completer_envoi(pieces[piece], f)
            (dossier / fichier).write_text(pieces[piece], encoding="utf-8")
        return _finaliser(reg, f, dossier, pieces, fixe, c)
    except Exception as e:
        reg.cx.rollback()
        reg.cx.execute("UPDATE dossiers SET etat='echec', fin=?, erreur=? WHERE empreinte=?",
                       (maintenant(), str(e)[:500], emp))
        reg.noter(emp, "dossier en échec · %s" % str(e)[:200])
        reg.commit()
        raise


def finir(reg, emp, c=None, note="dossier produit"):
    """Termine un dossier dont les quatre pièces sont déjà écrites (mesure, Word, contrôles).
    Sans moteur, Claude n'est pas rappelé : un CV trop long est seulement signalé (CQ-13)."""
    _schema(reg)
    f, d = reg.get(emp), etat(reg, emp)
    if not f or not d:
        raise evaluation.EvaluationImpossible("dossier introuvable")
    dossier = Path(d["chemin"])
    pieces = {piece: (dossier / fichier).read_text(encoding="utf-8") for piece, fichier in FICHIERS}
    return _finaliser(reg, f, dossier, pieces, contexte_fixe(), c, note)


# --- Remise en page : un autre modèle de CV pour les dossiers déjà écrits -------------------


def a_remettre_en_page(reg):
    """Les dossiers dont le Word et le PDF prennent le modèle de CV choisi quand il change : ceux qui sont
    écrits (prêts ou à revoir) et dont la candidature n'est pas partie. Un CV envoyé reste celui qui est parti ;
    un dossier repris de l'ancienne recherche reste tel qu'il est venu."""
    from .db import ENVOYEES
    _schema(reg)
    return [r["empreinte"] for r in reg.cx.execute(
        "SELECT d.empreinte FROM dossiers d JOIN annonces a ON a.empreinte = d.empreinte "
        "WHERE d.etat IN ('pret', 'a_revoir') AND a.statut NOT IN (%s) ORDER BY d.fin DESC"
        % ",".join("?" * len(ENVOYEES)), ENVOYEES)]


def remettre_en_page(reg, emp):
    """Le Word et le PDF du dossier refaits avec le modèle de CV choisi, depuis les pièces telles qu'elles
    sont : aucun appel à l'IA, le texte ne change pas. Mesure et contrôles sont refaits (un modèle plus aéré
    peut faire passer le CV à trois pages : CQ-13 le signale). Rend l'état du dossier, None s'il est en
    préparation ou n'est plus à remettre en page."""
    with _en_production(emp) as pris:
        if not pris or emp not in a_remettre_en_page(reg):
            return None
        from . import modeles
        nom = modeles.MODELES_CV.get(profil.modele_cv(), {}).get("nom") or "personnel"
        return finir(reg, emp, note="CV remis en page · modèle %s" % nom)


def remettre_en_page_en_tache(reg=None):
    """Remet en page, en arrière-plan, tous les dossiers concernés (le PDF de chacun passe par la machine
    virtuelle) ; une notification dit quand c'est fait. Rend le nombre de dossiers concernés."""
    r = reg or Registre()
    try:
        emps = a_remettre_en_page(r)
    finally:
        if reg is None:
            r.fermer()
    if not emps:
        return 0

    def tache():
        reg = Registre()
        faits, a_revoir = 0, 0
        try:
            for emp in emps:
                try:
                    fin = remettre_en_page(reg, emp)
                except Exception:
                    reg.cx.rollback()
                    continue                    # pièce manquante, Word illisible : le dossier reste comme il était
                faits += fin is not None
                a_revoir += fin == "a_revoir"
            if faits:
                from . import notify
                notify.notifier("CV remis en page", "%d dossier%s avec le nouveau modèle%s" % (
                    faits, "s" if faits > 1 else "",
                    " · %d à revoir (contrôles)" % a_revoir if a_revoir else ""), lien="/")
        except Exception:
            pass
        finally:
            reg.fermer()
    threading.Thread(target=tache, name="remise-en-page", daemon=True).start()
    return len(emps)


RACCOURCIR = """Le CV ci-dessous, rendu en Word puis en PDF A4, fait %(pages)s pages ; il en faut %(pages_cv)s au plus. %(debord)sIl compte %(mots)s mots : ramène-le à %(cible)s mots environ, pas beaucoup moins : le CV raccourci doit encore remplir ses %(pages_cv)s pages, couper trop est une faute autant que couper trop peu. Garde le titre exact, l'en-tête, le profil et les expériences récentes ou pertinentes pour l'annonce avec trois à quatre puces chacune (toutes si elles en ont moins) : un tel poste ne descend jamais sous trois puces pour gagner de la place. Coupe dans cet ordre, et seulement ce qu'il faut : postes anciens, éloignés de l'annonce ou menés en parallèle d'un autre réduits à leur ligne d'en-tête (ou retirés s'ils ne laissent aucun trou dans le parcours), puces qui passent sur deux lignes ramenées à une, détails redondants, compétences resserrées sur l'annonce ; en dernier seulement, la quatrième puce d'un poste récent. Ne rien inventer, ne rien ajouter ; les mots-clés de l'annonce déjà présents restent, les sections certifications et langues restent complètes, ce que demandent les retouches du dossier reste. Même format : sections, dates MM.AAAA, une puce par ligne, aucun tiret cadratin, aucune référence P-xx.

""" + HARVARD.replace("%", "%%") + """

Réponds uniquement par le nouveau CV.md complet."""


def _avec(donnees, preferences):
    """Les données d'une demande, suivies des préférences apprises de la pièce s'il y en a."""
    return donnees + "\n\n" + preferences if preferences else donnees


def _raccourcir(c, f, cv, pages, fixe, tour, par_page=None, preferences=""):
    """Une demande de raccourci. Les lignes des pages en trop, si elles se lisent, donnent la coupe :
    une ligne qui déborde se règle en supprimant des lignes entières, pas en raccourcissant des
    phrases (constat JTI, 27.10 : deux raccourcis de mots, la ligne débordait toujours)."""
    mots = len(cv.split())
    if par_page and len(par_page) > PAGES_CV:
        debord = sum(par_page[PAGES_CV:])
        # Le second tour coupe un peu plus, pas le double : multiplier faisait fondre le CV (constat du
        # 10.12 : 20 lignes en trop, 46 lignes demandées, un CV de deux pages rendu sur une et demie).
        lignes = debord + 3 * tour
        texte = ("Les pages en trop portent %d ligne(s) : supprime %d lignes entières du rendu, pas beaucoup plus "
                 "(la ligne d'en-tête d'un poste ancien mené en parallèle d'un autre, une puce d'un poste ancien, "
                 "une ligne de compétences, une puce qui passe sur deux lignes ramenée à une) ; raccourcir des mots "
                 "à l'intérieur d'une ligne ne libère aucune place. " % (debord, lignes))
        coupe = 8 * lignes                                            # une ligne du rendu : 8 mots environ
    else:
        coupe = mots - int(MOTS_PAR_PAGE * PAGES_CV * (0.95 if tour == 1 else 0.85))
        texte = ""
    cible = max(mots - max(coupe, 40), int(mots * 0.75))             # jamais plus d'un quart du CV d'un coup
    return _appel(c, fixe, RACCOURCIR % dict(_valeurs(), pages=pages, mots=mots, cible=cible, debord=texte),
                  _avec(_donnees(f, None, {"cv_actuel": cv}), preferences))


def _finaliser(reg, f, dossier, pieces, fixe, c=None, note="dossier produit"):
    emp = f["empreinte"]
    _etape(reg, emp, "finition")
    from .lettre import date_cible, dater_markdown, poser_entetes
    pieces["lettre"] = dater_markdown(pieces["lettre"], date_cible(f), langue_dossier(f) or "fr")
    pieces["lettre"] = poser_entetes(pieces["lettre"], f, profil.identite())   # l'adresse de chacun, sur la date
    (dossier / "Lettre.md").write_text(pieces["lettre"], encoding="utf-8")
    from .apercu import en_pdf

    def rendre(piece):
        docx = dossier / nom_fichier(f, piece)
        rendre_docx(pieces[piece], docx, piece)
        return en_pdf(docx, langue_dossier(f) or "fr")   # PDF à côté du Word (Chrome de la machine virtuelle)

    rendre("lettre")
    pdf = rendre("cv")
    pages = nombre_pages(pdf)
    tour = 0
    while c and pages and pages > PAGES_CV and tour < RACCOURCIS_MAX:
        tour += 1
        (dossier / ("CV.%d-pages.md" % pages)).write_text(pieces["cv"], encoding="utf-8")   # version trop longue gardée
        avant = pages
        from . import retouches
        pieces["cv"] = _raccourcir(c, f, pieces["cv"], pages, fixe, tour, lignes_par_page(pdf),
                                   retouches.consignes_apprises(reg, "cv", emp))
        (dossier / "CV.md").write_text(pieces["cv"], encoding="utf-8")
        pdf = rendre("cv")
        pages = nombre_pages(pdf)
        reg.noter(emp, "CV raccourci · %s → %s pages" % (avant, pages or "?"))
        reg.commit()        # sinon la base reste verrouillée pendant le raccourci suivant (un autre dossier échouait)
    couverture = mesurer(dossier, f.get("entreprise"), f.get("lieu"), langue_choisie(f))
    certifications = "\n".join((profil.lire(profil.charger(), "dossier.formations") or [])
                               + (profil.lire(profil.charger(), "dossier.certifications") or [])
                               + (profil.lire(profil.charger(), "dossier.langues") or []))
    resultats = controler(f, dossier, pieces, couverture, fixe + "\n" + certifications, pages)
    etat = "pret" if all(r["ok"] for r in resultats) else "a_revoir"
    reg.cx.execute("UPDATE dossiers SET etat=?, fin=?, couverture=?, controles=? WHERE empreinte=?",
                   (etat, maintenant(), couverture, json.dumps(resultats, ensure_ascii=False), emp))
    reg.maj(emp, dossier=dossier.name, cv_genere=True,
            prochaine_action="Relire le dossier et envoyer" if etat == "pret" else "Dossier à revoir avant envoi")
    reg.noter(emp, "%s · %s · couverture %s %%" % (note, "prêt" if etat == "pret" else "à revoir",
                                                 couverture if couverture is not None else "?"))
    reg.commit()
    return etat


REVISION = """%(prenom)s a relu la couverture des mots-clés de son CV et confirme que les termes ci-dessous de l'annonce correspondent à quelque chose de vrai dans son parcours. Révise CV.md pour les intégrer, dans la langue de l'annonce, là où ils sont justes (profil, compétences, ou la puce d'expérience qui le prouve), sans rien inventer d'autre : pas de nouveau chiffre, pas de nouvel employeur, pas de nouvelle responsabilité. Si un terme ne peut s'intégrer sans mentir sur le profil, laisse-le de côté. Garde tout le reste à l'identique : titre exact, structure, puces, format MM.AAAA, aucun tiret cadratin, aucune référence P-xx.

""" + HARVARD.replace("%", "%%") + """

Réponds uniquement par le nouveau CV.md complet."""


def reviser_cv(reg, emp, termes, precision="", c=None):
    """Intègre au CV les mots-clés cochés, puis remesure et rend à nouveau.
    L'ancienne version est gardée (CV.avant-AAAAMMJJ-HHMM.md)."""
    with _en_production(emp) as pris:
        if not pris:
            raise DossierOccupe("ce dossier est déjà en préparation")
        return _reviser_cv(reg, emp, termes, precision, c)


def _reviser_cv(reg, emp, termes, precision, c):
    _schema(reg)
    f, d = reg.get(emp), etat(reg, emp)
    if not f or not d:
        raise evaluation.EvaluationImpossible("dossier introuvable")
    termes = [t.strip() for t in termes if t and t.strip()]
    if not termes:
        raise evaluation.EvaluationImpossible("aucun mot-clé choisi")
    dossier = Path(d["chemin"])
    cv = (dossier / "CV.md").read_text(encoding="utf-8")
    reg.cx.execute("UPDATE dossiers SET etat='en_cours', debut=?, erreur=NULL, etape=? WHERE empreinte=?",
                   (maintenant(), ETAPE_REVISION, emp))
    reg.commit()
    try:
        c = c or _attendre_moteur()                 # la machine virtuelle peut encore démarrer
        from . import retouches
        donnees = _donnees(f, None, {"cv_actuel": cv}) + "\n\n<termes_confirmes>\n%s\n</termes_confirmes>" % "\n".join(
            "- " + t for t in termes)
        donnees = _avec(donnees, retouches.consignes_apprises(reg, "cv", emp))
        if precision.strip():
            donnees += "\n\n<precision>\n%s\n</precision>" % precision.strip()
        nouveau = _appel(c, contexte_fixe(), REVISION % _valeurs(), donnees)
        horodatage = dt.datetime.now().strftime("%Y%m%d-%H%M")
        (dossier / ("CV.avant-%s.md" % horodatage)).write_text(cv, encoding="utf-8")
        (dossier / "CV.md").write_text(nouveau, encoding="utf-8")
        reg.noter(emp, "CV révisé · mots-clés ajoutés : %s" % ", ".join(termes)[:300])
        reg.commit()
        return finir(reg, emp, c)
    except Exception as e:
        reg.cx.rollback()
        reg.cx.execute("UPDATE dossiers SET etat='a_revoir', fin=?, erreur=? WHERE empreinte=?",
                       (maintenant(), "révision du CV : %s" % str(e)[:400], emp))
        reg.commit()
        raise


def reviser_en_tache(emp, termes, precision=""):
    def tache():
        reg = Registre()
        try:
            reviser_cv(reg, emp, termes, precision)
        except Exception:
            pass                         # l'erreur est notée sur le dossier
        try:
            prevenir(reg, emp, " · CV révisé")
        finally:
            reg.fermer()
    threading.Thread(target=tache, name="revision-%s" % emp[:8], daemon=True).start()


def rendre_si_besoin(reg, emp):
    """Le Word, le PDF et les contrôles refaits si le CV ou la lettre écrits sont plus récents que leur Word (une
    modification à la main s'enregistre sans attendre le rendu). Sans IA. Rend vrai si le dossier a été rendu."""
    f, d = reg.get(emp), etat(reg, emp)
    if not f or not d or d["etat"] in EN_PREPARATION + ("importe",):
        return False
    chemin = Path(d["chemin"])
    besoin = False
    for piece, md in (("cv", "CV.md"), ("lettre", "Lettre.md")):
        source, docx = chemin / md, chemin / nom_fichier(f, piece)
        if source.exists() and (not docx.exists() or source.stat().st_mtime > docx.stat().st_mtime):
            besoin = True
    if not besoin:
        return False
    with _en_production(emp) as pris:
        if not pris:
            return False
        finir(reg, emp, note="modifié à la main")
    return True


_RENDUS = {}
_VERROU_RENDUS = threading.Lock()
DELAI_RENDU_S = 4.0


def rendre_plus_tard(emp, delai=None):
    """Rend le dossier quelques secondes après la dernière modification à la main (chacune repousse l'échéance) :
    pendant qu'on écrit, le Word et le PDF ne sont pas refaits à chaque mot."""
    def tache():
        with _VERROU_RENDUS:
            if _RENDUS.get(emp) is not minuteur:
                return
            del _RENDUS[emp]
        reg = Registre()
        try:
            rendre_si_besoin(reg, emp)
        except Exception:
            reg.cx.rollback()                   # rendu impossible : il se refera au prochain téléchargement
        finally:
            reg.fermer()
    with _VERROU_RENDUS:
        ancien = _RENDUS.get(emp)
        if ancien:
            ancien.cancel()
        minuteur = threading.Timer(DELAI_RENDU_S if delai is None else delai, tache)
        minuteur.daemon = True
        _RENDUS[emp] = minuteur
        minuteur.start()
    return minuteur


def mettre_a_date(reg, emp):
    """Date de la lettre : aujourd'hui tant que la candidature n'est pas partie, la date
    d'envoi ensuite. Réécrit Lettre.md et le Word si la date a changé (sans appel à Claude).
    Renvoie la date de la lettre, ou None si le dossier n'a pas de lettre."""
    from .apercu import en_pdf
    from .db import ENVOYEES
    from .lettre import date_cible, dater_markdown, poser_entetes
    f, d = reg.get(emp), etat(reg, emp)
    if not f or not d or d["etat"] in EN_PREPARATION + ("importe",):    # un dossier repris reste tel qu'il est venu
        return None
    dossier = Path(d["chemin"])
    md = dossier / "Lettre.md"
    if not md.exists():
        return None
    cible = date_cible(f)
    avant = md.read_text(encoding="utf-8")
    apres = dater_markdown(avant, cible, langue_dossier(f) or "fr")
    if f.get("statut") not in ENVOYEES:         # une lettre partie reste telle qu'elle est partie
        apres = poser_entetes(apres, f, profil.identite())
    docx = dossier / nom_fichier(f, "lettre")
    if apres != avant or not docx.exists():
        md.write_text(apres, encoding="utf-8")
        rendre_docx(apres, docx, "lettre")
    if pdf_en_retard(docx):                       # aussi un PDF raté la fois d'avant (VM éteinte)
        en_pdf(docx, langue_dossier(f) or "fr")
    return cible


def pdf_en_retard(docx):
    """Le PDF de ce Word manque ou date d'avant lui."""
    pdf = Path(docx).with_suffix(".pdf")
    return Path(docx).exists() and (not pdf.exists() or pdf.stat().st_mtime < Path(docx).stat().st_mtime)


def dater_lettres(reg):
    """Chaque lettre à la date du jour (ou d'envoi), Word et PDF compris : l'échéance du matin le fait
    pour que l'onglet Dossier n'ait pas à attendre le PDF de la machine virtuelle à l'ouverture.
    Rend {"lettres": n, "pdf_en_retard": m} ; m > 0 : la VM ne répondait pas, à refaire plus tard."""
    _schema(reg)
    n = retard = erreurs = 0
    for (emp,) in reg.cx.execute("SELECT empreinte FROM dossiers WHERE etat NOT IN (?, ?)", EN_PREPARATION).fetchall():
        try:
            if mettre_a_date(reg, emp) is None:
                continue
            n += 1
            retard += pdf_en_retard(Path(etat(reg, emp)["chemin"]) / nom_fichier(reg.get(emp), "lettre"))
        except Exception:                         # un dossier abîmé n'arrête pas les autres (ni ne bloque la journée)
            erreurs += 1
    return {"lettres": n, "pdf_en_retard": retard, "erreurs": erreurs}


def prevenir(reg, emp, suite="", fin=None):
    """Notification de fin de dossier : prêt, à revoir (quels contrôles) ou en échec (pourquoi).
    Un clic ouvre la page du dossier. Ne lève jamais : une notification ratée ne casse rien.
    `fin` : l'état rendu par la production, si la table ne l'a pas (encore) noté."""
    try:
        from . import notify
        f, d = reg.get(emp) or {}, etat(reg, emp) or {}
        fin = d.get("etat") if d.get("etat") not in (None,) + EN_PREPARATION else fin
        titre = {"pret": "Dossier prêt", "a_revoir": "Dossier à revoir avant envoi", "echec": "Dossier en échec",
                 "interrompu": "Dossier interrompu"}.get(fin)
        if not titre:
            return []
        lignes = ["%s · %s" % (f.get("entreprise"), f.get("titre"))]
        if fin == "a_revoir":
            rates = [c["cq"] for c in d.get("controles") or [] if not c.get("ok")]
            if d.get("erreur"):
                lignes.append(d["erreur"][:200])
            if rates:
                lignes.append("À revoir : " + " ; ".join(rates[:3]) + (" …" if len(rates) > 3 else ""))
        elif fin in ("echec", "interrompu"):
            lignes.append((d.get("erreur") or "tâche arrêtée")[:200])
            lignes.append("Relance-le depuis la page du dossier.")
        return notify.notifier(titre + suite, "\n".join(lignes), urgent=fin in ("echec", "interrompu"),
                               lien="/dossier/%s" % emp)
    except Exception:
        return []


def produire_en_tache(emp, reg=None):
    """Lancé au clic sur Go, sur « Refaire » ou par une candidature spontanée : le dossier entre dans la
    file avant la réponse (un dossier impossible se dit au clic, EvaluationImpossible). La file les prépare
    l'un après l'autre dès que l'IA répond, et une notification dit quand chacun est prêt."""
    r = reg or Registre()
    try:
        mettre_en_file(r, emp)
    finally:
        if reg is None:
            r.fermer()
    lancer_file()


# --- La file des dossiers -------------------------------------------------------------
# Un Go pendant le démarrage de la machine virtuelle ne finit plus en échec : le dossier attend son tour
# (état « en_file »), et un seul ouvrier les prépare dans l'ordre, chacun quand l'IA répond. Une IA qui ne
# répond pas en ATTENTE_IA_MIN : les dossiers de la file passent en échec, avec la raison.

EN_FILE = "en_file"
EN_PREPARATION = (EN_FILE, "en_cours")
ETAPE_FILE = "en file d'attente"
ETAPE_ATTENTE_IA = "en attente de l'IA"
_OUVRIER = {"fil": None}
_OUVRIER_VERROU = threading.Lock()


def mettre_en_file(reg, emp):
    """Le dossier attend son tour. Lève EvaluationImpossible s'il ne peut pas se faire ; rend faux s'il est
    déjà dans la file ou en préparation. Un dossier refait garde son chemin (et ses pièces) jusqu'à son tour."""
    _schema(reg)
    f = reg.get(emp)
    if not f:
        raise evaluation.EvaluationImpossible("annonce introuvable")
    if not f.get("texte"):
        raise evaluation.EvaluationImpossible(TEXTE_ABSENT)
    d = etat(reg, emp)
    if d and d["etat"] in EN_PREPARATION:
        return False
    reg.cx.execute("INSERT INTO dossiers (empreinte, etat, debut, chemin, etape) VALUES (?,?,?,?,?) "
                   "ON CONFLICT(empreinte) DO UPDATE SET etat=excluded.etat, debut=excluded.debut, "
                   "etape=excluded.etape, chemin=COALESCE(dossiers.chemin, excluded.chemin), fin=NULL, erreur=NULL",
                   (emp, EN_FILE, maintenant(), str(DATA / "dossiers" / nom_dossier(f)), ETAPE_FILE))
    reg.noter(emp, "dossier mis en file d'attente")
    reg.commit()
    return True


def a_faire(reg):
    """Les retenues qui n'ont encore aucun dossier (« dossier à faire »)."""
    _schema(reg)
    avec = {r[0] for r in reg.cx.execute("SELECT empreinte FROM dossiers")}
    return [f for f in reg.liste(["retenue"]) if f["empreinte"] not in avec and not f.get("cv_genere")]


def file_attente(reg):
    """Les empreintes de la file, dans l'ordre où elles seront préparées."""
    _schema(reg)
    return [r[0] for r in reg.cx.execute("SELECT empreinte FROM dossiers WHERE etat=? ORDER BY debut, rowid",
                                         (EN_FILE,))]


def remplir_file(reg):
    """Au démarrage de l'application : chaque « dossier à faire » entre dans la file, et la file (celle
    laissée par l'application quittée comprise) se remet en marche. Rend le nombre de dossiers ajoutés."""
    n = 0
    for f in a_faire(reg):
        try:
            n += bool(mettre_en_file(reg, f["empreinte"]))
        except evaluation.EvaluationImpossible:
            pass                                    # sans texte d'annonce : il reste « à faire »
    if file_attente(reg):
        lancer_file()
    return n


def lancer_file(attente_s=None, pause_s=None):
    """Met l'ouvrier de la file en marche, s'il ne tourne pas déjà dans ce processus."""
    with _OUVRIER_VERROU:
        fil = _OUVRIER["fil"]
        if fil is not None and fil.is_alive():
            return fil
        fil = threading.Thread(target=_ouvrier, args=(attente_s, pause_s), name="dossier-file", daemon=True)
        _OUVRIER["fil"] = fil
        fil.start()
        return fil


def _prochain(reg, vus):
    """Le premier de la file qui n'est préparé nulle part ailleurs et pas déjà traité par cet ouvrier."""
    reg.commit()                                    # relire ce que les autres fils ont écrit
    for r in reg.cx.execute("SELECT empreinte, debut FROM dossiers WHERE etat=? ORDER BY debut, rowid",
                            (EN_FILE,)).fetchall():
        if (r[0], r[1]) not in vus and not en_production_ailleurs(r[0]):
            return r[0], r[1]
    return None


def _ouvrier(attente_s=None, pause_s=None):
    """Prépare la file, un dossier à la fois, jusqu'à ce qu'elle soit vide. Un seul ouvrier à la fois,
    tous processus confondus : un second attend que le premier ait fini."""
    with hote.verrou(DATA / "verrous" / "file-dossiers.lock", attendre=True):
        reg = Registre()
        vus = set()
        try:
            while True:
                suivant = _prochain(reg, vus)
                if suivant is None:
                    with _OUVRIER_VERROU:               # une mise en file arrivée entre-temps n'est pas oubliée
                        suivant = _prochain(reg, vus)
                        if suivant is None:
                            if _OUVRIER["fil"] is threading.current_thread():
                                _OUVRIER["fil"] = None
                            return
                vus.add(suivant)
                if not _preparer(reg, suivant[0], attente_s, pause_s):
                    return
        finally:
            reg.fermer()


def _preparer(reg, emp, attente_s=None, pause_s=None):
    """Attend l'IA (machine virtuelle qui démarre…), puis prépare le dossier et prévient. Rend faux si l'IA
    n'a pas répondu à temps : toute la file passe alors en échec."""
    reg.cx.execute("UPDATE dossiers SET etape=? WHERE empreinte=? AND etat=?", (ETAPE_ATTENTE_IA, emp, EN_FILE))
    reg.commit()
    try:
        c = _attendre_moteur(attente_s, pause_s)
    except Exception as e:
        _abandonner_file(reg, e, attente_s)
        return False
    try:
        fin = produire(reg, emp, c)
    except DossierOccupe:                           # préparé ailleurs entre-temps : l'autre préviendra
        return True
    except Exception:
        fin = "echec"                               # l'échec est noté dans la table dossiers et le journal
    prevenir(reg, emp, fin=fin)
    return True


def _abandonner_file(reg, e, attente_s=None):
    """L'IA n'a pas répondu à temps : chaque dossier de la file passe en échec, avec la raison ; « Refaire »
    le remet dans la file."""
    attente = "%d min" % ATTENTE_IA_MIN if attente_s is None else "%g s" % attente_s
    erreur = "l'IA n'a pas répondu en %s : %s" % (attente, str(e)[:400])
    reg.cx.rollback()
    emps = file_attente(reg)
    for emp in emps:
        reg.cx.execute("UPDATE dossiers SET etat='echec', fin=?, erreur=? WHERE empreinte=? AND etat=?",
                       (maintenant(), erreur, emp, EN_FILE))
        reg.noter(emp, "dossier en échec · %s" % erreur[:200])
    reg.commit()
    for emp in emps:
        prevenir(reg, emp, fin="echec")


def _attendre_moteur(attente_s=None, pause_s=None):
    """À la réouverture, la machine virtuelle démarre encore : on attend que l'IA réponde, sans laisser le
    dossier passer « interrompu ». Lève la dernière erreur si elle ne répond pas à temps."""
    fin = time.monotonic() + (ATTENTE_IA_MIN * 60 if attente_s is None else attente_s)
    while True:
        try:
            return moteur.ouvrir()
        except moteur.MoteurImpossible:
            if time.monotonic() >= fin:
                raise
            time.sleep(REPRISE_PAUSE_S if pause_s is None else pause_s)


def _reprendre_un(emp, deja, attente_s=None, pause_s=None):
    reg = Registre()
    fin = None
    try:
        with _en_production(emp) as pris:
            if not pris:
                return None              # un passage le prépare : il le finira
            d = etat(reg, emp) or {}
            revision = d.get("etape") == ETAPE_REVISION
            try:
                c = _attendre_moteur(attente_s, pause_s)
                if revision:             # les mots-clés demandés sont perdus : le CV tel qu'il est, rendu et contrôlé
                    reg.noter(emp, "révision du CV interrompue par l'arrêt de l'application · dossier refini")
                    fin = finir(reg, emp, c)
                else:
                    fin = _produire(reg, emp, c, deja)
            except Exception as e:
                fin = "echec"
                if (etat(reg, emp) or {}).get("etat") in ("en_cours", "interrompu"):    # moteur jamais venu
                    reg.cx.rollback()
                    reg.cx.execute("UPDATE dossiers SET etat=?, fin=?, erreur=? WHERE empreinte=?",
                                   ("a_revoir" if revision else "echec", maintenant(),
                                    "reprise impossible : %s" % str(e)[:400], emp))
                    reg.noter(emp, "reprise du dossier impossible · %s" % str(e)[:200])
                    reg.commit()
        prevenir(reg, emp, " · repris" if fin != "echec" else "", fin=fin)
        return fin
    finally:
        reg.fermer()


def reprendre(reg, attente_s=None, pause_s=None):
    """Au démarrage du tableau de bord : chaque dossier resté « en cours » (l'application a été quittée
    pendant sa préparation) reprend là où il s'était arrêté, sauf si un autre processus le prépare.
    Rend les empreintes relancées."""
    _schema(reg)
    emps = [r[0] for r in reg.cx.execute("SELECT empreinte FROM dossiers WHERE etat='en_cours' ORDER BY debut")
            if not en_production_ailleurs(r[0])]
    deja = {emp: _deja_ecrites(reg, emp) for emp in emps}      # avant que `debut` ne change
    for emp in emps:
        reg.cx.execute("UPDATE dossiers SET debut=?, etape=CASE WHEN etape=? THEN etape ELSE ? END WHERE empreinte=?",
                       (maintenant(), ETAPE_REVISION, "reprise · en attente de l'IA", emp))
    reg.commit()
    for emp in emps:
        threading.Thread(target=_reprendre_un, args=(emp, deja[emp], attente_s, pause_s),
                         name="dossier-%s" % emp[:8], daemon=True).start()
    return emps


# --- Mesure, contrôle, rendu ----------------------------------------------------------


def mesurer(dossier, entreprise="", lieu="", autre_langue=None):
    """Couverture des mots-clés (mesure de l'application, `ats.py`). Le détail
    (présents, absents, format) est gardé dans motscles.json pour la page du dossier. Un CV écrit dans une autre
    langue que l'annonce (`autre_langue`) ne se mesure pas mot à mot contre elle : None, sans détail."""
    from .motscles import analyser
    cv, annonce = dossier / "CV.md", dossier / "Annonce.md"
    if autre_langue:
        (dossier / "motscles.json").unlink(missing_ok=True)
        return None
    if not cv.exists() or not annonce.exists():
        return None
    r = analyser(cv.read_text(encoding="utf-8"), annonce.read_text(encoding="utf-8"), entreprise,
                 lieu=lieu)
    if r is None:
        return None
    (dossier / "motscles.json").write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    return r["taux"]


_NOMBRE = re.compile(r"(?<![\w.])\d{1,3}(?:[’' ]\d{3})+(?![\w])|(?<![\w.])\d+(?:[.,]\d+)?\s?%|(?<![\w.])\d{2,}(?![\w./-])")


_LIGNE_NPA = re.compile(r"^\s*(?:[A-Z]{1,2}-)?\d{4,5}\s+\w[^\n]*$", re.M)


def _chiffres_sans_preuve(texte, fixe):
    """Nombres du CV ou de la lettre absents du profil (hors années, dates et ligne « NPA Lieu »
    d'une adresse : « 1400 Yverdon-les-Bains » est un code postal, pas un chiffre à prouver)."""
    ref = re.sub(r"[’' ]", "", fixe)
    texte = _LIGNE_NPA.sub("", texte)
    douteux = []
    for m in _NOMBRE.finditer(texte):
        n = m.group(0)
        brut = re.sub(r"[’' %]", "", n)
        pourcentage = "%" in n
        if not pourcentage and (re.fullmatch(r"(19|20)\d\d", brut) or re.fullmatch(r"\d{1,2}", brut)):
            continue                     # années et petits nombres (« 2 semaines ») : pas des preuves
        if brut not in ref:
            douteux.append(n)
    return sorted(set(douteux))


_GENRE = re.compile(r"\(\s*(?:[a-z]{1,2}\s*/\s*){1,3}[a-z]{1,2}\s*\)", re.I)


def _titre_comparable(t):
    """Titre sans mention de genre ((m/f/d), (h/f)…), sans accents ni casse : le CV n'en porte pas."""
    return re.sub(r"\s+", " ", _GENRE.sub(" ", evaluation_plier(t))).strip().lower()


# Formes inclusives d'un intitulé : « Chef·fe », « Leiter/in », « Leiter:in », « Berater*in », « directeur(trice) ».
_INCLUSIF = re.compile(r"(?<=\w)\s*(?:[·•.:*_/]-?|\(|/-)(?:e|fe|ne|le|se|euse|rice|trice|ere|iere|in|innen)\)?(?=[\s,;)]|$)")


def _forme_commune(mot):
    """Un mot d'intitulé ramené à ce que ses formes masculine et féminine partagent."""
    return mot.replace("frau", "mann")          # Kauffrau / Kaufmann


def _meme_titre(a, b):
    """Vrai si deux intitulés ne diffèrent que par l'accord en genre : « Cheffe de projet » et « Chef de projet
    (h/f) », « Projektleiterin » et « Projektleiter/in (m/w/d) », « Directrice » et « Directeur·rice »."""
    a, b = (_INCLUSIF.sub("", _titre_comparable(x)).split() for x in (a, b))
    if len(a) != len(b) or not a:
        return False
    for x, y in zip(map(_forme_commune, a), map(_forme_commune, b)):
        if x == y:
            continue
        commun = len(next((x[:i] for i in range(min(len(x), len(y)), 0, -1) if x[:i] == y[:i]), ""))
        if commun < max(4, min(len(x), len(y)) - 3):
            return False
    return True


def controler(f, dossier, pieces, couverture, fixe, pages=None):
    from .lettre import sans_entetes
    cv, lettre_complete = pieces["cv"], pieces["lettre"]
    lettre = sans_entetes(lettre_complete.split("\n---", 1)[-1])      # les adresses n'ont rien à prouver
    rendu = cv + "\n" + lettre
    r = []
    ajouter = lambda cq, ok, detail="": r.append({"cq": cq, "ok": bool(ok), "detail": detail})
    marques = re.findall(r"\[\[.*?\]\]|\bP-\d\d\b|\bE-\d+\b|\bTODO\b|\[(?:[A-ZÉ][^\]]{1,30})\]|\{[A-Z][A-Z_]{2,}(?:_\d+)?\}", rendu)
    ajouter("CQ-01 aucun crochet, lien, P-xx, TODO ni balise", not marques, ", ".join(sorted(set(marques)))[:200])
    ajouter("CQ-02 aucun tiret cadratin", "—" not in rendu)
    noms = [p.name for p in dossier.glob("*.docx")]
    ajouter("CQ-03 noms de fichiers conformes, sans « ATS »", noms and not any("ATS" in n for n in noms), ", ".join(noms))
    titre_cv = next((l[3:].strip() for l in cv.splitlines() if l.startswith("## ")), "")
    ajouter("CQ-04 titre du CV = titre de l'annonce", _meme_titre(titre_cv, f["titre"]), titre_cv)
    l_annonce, l_lettre, l_cv = langue_dossier(f), langue(lettre), langue(cv)
    ajouter("CQ-05 lettre et CV dans la langue du dossier" if langue_choisie(f) else
            "CQ-05 lettre et CV dans la langue de l'annonce",
            not l_annonce or (l_lettre in (None, l_annonce) and l_cv in (None, l_annonce)),
            "%s %s, lettre %s, CV %s" % ("dossier" if langue_choisie(f) else "annonce", l_annonce, l_lettre, l_cv))
    ajouter("CQ-06 couverture ≥ 80 % ou écarts listés",
            langue_choisie(f) or (couverture or 0) >= 80 or "## Écarts assumés" in pieces["analyse"],
            "%s %%" % couverture if couverture is not None else
            "non mesurée : le CV n'est pas dans la langue de l'annonce" if langue_choisie(f) else "non mesurée")
    # Un chiffre de l'employeur repris de l'annonce (« plus de 300 collaborateurs ») n'est pas inventé.
    sans_preuve = _chiffres_sans_preuve(rendu, fixe + "\n" + (f.get("texte") or ""))
    ajouter("CQ-07 chiffres rattachés au profil ou à l'annonce", not sans_preuve, ", ".join(sans_preuve)[:200])
    ajouter("CQ-09 pas de nom du test de caractère", not re.search(r"\bVIA\b", rendu))
    ajouter("CQ-11 fiche d'envoi complète (6 rubriques)",
            len(re.findall(r"^## [0-5]\.", pieces["envoi"], re.M)) >= 6)
    ajouter("CQ-12 l'analyse commence par « Angle proposé »", pieces["analyse"].lstrip().startswith("## Angle proposé"))
    if pages is not None:                                             # sans PDF, rien à compter
        ajouter("CQ-13 CV sur %d pages au plus" % PAGES_CV, pages <= PAGES_CV, "%d pages" % pages)
    return r


def modele_word(piece, modele=None):
    """Le modèle Word de la pièce, livré avec l'application ; pour le CV, celui que la personne a choisi
    (page « Personnalisation du CV »), sauf `modele` donné."""
    from . import modeles
    if piece == "cv" and modele is None:
        modele = profil.modele_cv()
    return modeles.chemin(piece, modele)


def _titre_du_poste(p):
    """Le titre du poste sous le nom : un « Heading 1 » (CQ-04, aperçu), mais sans le filet, les capitales ni
    les petites capitales des titres de section du modèle."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    bord, bas = OxmlElement("w:pBdr"), OxmlElement("w:bottom")
    bas.set(qn("w:val"), "nil")
    bord.append(bas)
    ppr = p._p.get_or_add_pPr()
    ppr.insert_element_before(bord, "w:shd", "w:tabs", "w:spacing", "w:ind", "w:jc", "w:rPr", "w:sectPr")
    for r in p.runs:
        r.font.all_caps = r.font.small_caps = False


LARGEUR_PHOTO_CM = 3.0


def _photo(p, fichier, centre):
    """La photo en tête du CV, dans le paragraphe du nom : flottante à droite, le nom, le poste et les
    coordonnées à sa gauche ; au-dessus du nom pour un en-tête centré. Le texte reste du texte, dans l'ordre."""
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls
    from docx.shared import Cm
    run = p.add_run()
    run.add_picture(str(fichier), width=Cm(LARGEUR_PHOTO_CM))
    if centre:
        run.add_break()
        return
    inline = run._r.xpath(".//wp:inline")[0]
    extent, docpr, cadre, graphique = (inline.xpath("./" + nom)[0] for nom in
                                       ("wp:extent", "wp:docPr", "wp:cNvGraphicFramePr", "a:graphic"))
    ancre = parse_xml(
        '<wp:anchor %s distT="0" distB="0" distL="228600" distR="0" simplePos="0" relativeHeight="251659264" '
        'behindDoc="0" locked="0" layoutInCell="1" allowOverlap="0">'
        '<wp:simplePos x="0" y="0"/>'
        '<wp:positionH relativeFrom="margin"><wp:align>right</wp:align></wp:positionH>'
        '<wp:positionV relativeFrom="paragraph"><wp:posOffset>0</wp:posOffset></wp:positionV>'
        '</wp:anchor>' % nsdecls("wp"))
    ancre.append(extent)
    ancre.append(parse_xml('<wp:effectExtent %s l="0" t="0" r="0" b="0"/>' % nsdecls("wp")))
    ancre.append(parse_xml('<wp:wrapSquare %s wrapText="left"/>' % nsdecls("wp")))
    for el in (docpr, cadre, graphique):
        ancre.append(el)
    inline.getparent().replace(inline, ancre)


# Un modèle personnel peut manquer d'un style attendu : le plus proche qu'il a prend le relais (pas « List
# Bullet » pour Compact : sa puce automatique doublerait le « • » écrit).
REPLIS_STYLES = {"Title": ("Heading 1",), "Heading 2": ("Heading 1",), "Compact": ("Body Text",)}


# Le gras d'un CV montre les termes de l'annonce (consigne HARVARD) ; au-delà, il ne montre plus rien.
GRAS_PAR_PUCE, GRAS_PROFIL, MOTS_PAR_GRAS = 2, 3, 6
_GRAS = re.compile(r"\*\*(.+?)\*\*")
_ETIQUETTE = re.compile(r"^(\s*[-*] )(\*\*[^*\n]+?\s*:\s*\*\*|\*\*[^*\n]+?\*\*\s*:)")


def doser_gras(ligne):
    """Une ligne de CV.md dont le gras reste lisible : le nom d'un bloc de compétences (« - **Outils :** ») et
    l'employeur (« **Employeur** | lieu | dates ») restent ; ailleurs, au plus deux passages par puce et trois
    par ligne de profil, de six mots au plus. Le gras en trop redevient du texte, sans perdre un mot."""
    if ligne.lstrip().startswith("#") or " | " in ligne:
        return ligne
    puce = re.match(r"^\s*[-*] ", ligne)
    etiquette = _ETIQUETTE.match(ligne) if puce else None
    debut = etiquette.group(0) if etiquette else ""
    reste = ligne[len(debut):].replace("****", "")    # un gras vide
    if reste.count("**") % 2:                        # un « ** » orphelin mettrait la fin de la ligne en gras
        return debut + reste.replace("**", "")
    plafond, gardes = GRAS_PAR_PUCE if puce else GRAS_PROFIL, [0]

    def garder(m):
        if gardes[0] < plafond and len(m.group(1).split()) <= MOTS_PAR_GRAS and m.group(1).strip():
            gardes[0] += 1
            return m.group(0)
        return m.group(1)
    return debut + _GRAS.sub(garder, reste)


# L'en-tête du CV, sous le nom et le poste, écrit sur plusieurs lignes : l'adresse d'un côté, les moyens de joindre
# la personne (téléphone, e-mail, site, profil en ligne) de l'autre. Chaque groupe est un seul paragraphe, ses
# lignes séparées par un simple retour à la ligne : un seul espace entre l'adresse et le reste, pas un par ligne.
_CONTACT = re.compile(r"@|https?://|\bwww\.|linkedin|^\s*\+?\d[\d\s().\-/]{6,}\d\s*$|^\s*[\w.-]+\.[a-z]{2,}(/\S*)?\s*$", re.I)


def genre_entete(ligne):
    """« contact » pour une ligne d'en-tête qui est un téléphone, un e-mail, un site ou un profil en ligne ;
    « adresse » sinon."""
    return "contact" if _CONTACT.search(ligne) else "adresse"


def rendre_docx(markdown, cible, piece, modele=None, photo=None):
    """Word à partir du modèle (styles conservés, contenu remplacé). Pour un CV, `photo` est le fichier de la
    photo à mettre en tête ; None : celle du profil, si la personne en veut une ; False : aucune."""
    from docx import Document
    from docx.enum.style import WD_STYLE_TYPE
    from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
    from . import modeles
    if piece != "cv" or photo is False:
        photo = None
    elif photo is None:
        photo = profil.photo_cv()
    chemin_modele = modele_word(piece, modele)
    doc = Document(str(chemin_modele))
    if piece == "cv" and chemin_modele == modeles.fichier_personnel():
        # Modèle personnel : marqué pour l'aperçu et le PDF (qui reprennent ses styles), quel que soit le modèle
        # livré dont il vient ; un nom centré dans Word reste centré.
        doc.core_properties.category = "cv:" + modeles.PERSONNEL
        m = {"centre": doc.styles["Title"].paragraph_format.alignment == WD_ALIGN_PARAGRAPH.CENTER
             if "Title" in [st.name for st in doc.styles] else False}
    else:
        m = modeles.MODELES_CV[modeles.modele_cv((doc.core_properties.category or "").partition(":")[2])]
    corps = doc.element.body
    for el in list(corps):
        if not el.tag.endswith("sectPr"):
            corps.remove(el)
    texte = markdown.split("\n---", 1)[-1] if piece == "lettre" else markdown
    # Les modèles pandoc nomment leurs styles « Heading 1 » ; python-docx traduit ce nom
    # avant de chercher. On passe donc l'objet style lui-même.
    styles = {st.name: st for st in doc.styles if st.type == WD_STYLE_TYPE.PARAGRAPH}
    # Un style absent d'un modèle personnel : le plus proche qu'il a (REPLIS_STYLES), sinon Normal.
    style = lambda nom: next((styles[n] for n in (nom,) + REPLIS_STYLES.get(nom, ()) + ("Normal",) if n in styles),
                             None)
    sections = 0                  # « ## » vus : l'en-tête du CV (nom, poste, coordonnées) précède le deuxième
    flottante = False             # une photo à droite de l'en-tête
    groupe = None                 # adresse ou contact : le groupe de la ligne d'en-tête d'avant (genre_entete)
    from .lettre import _ligne_de_date, est_ligne_date
    # L'en-tête de la lettre, au-dessus de sa date : un paragraphe par bloc (lignes sans ligne vide entre elles).
    avant_date = piece == "lettre" and _ligne_de_date(texte.splitlines()) is not None
    vide = False
    for ligne in texte.splitlines():
        l = ligne.rstrip()
        if not l.strip():
            vide = True
            continue
        if avant_date and est_ligne_date(l):
            avant_date = False
        if piece == "cv":
            l = doser_gras(l)
        poste, g = False, None
        if l.startswith("# "):
            p = doc.add_paragraph(style=style("Title"))
            l = l[2:]
            if photo:
                _photo(p, photo, m["centre"])
                flottante, photo = not m["centre"], None
        elif l.startswith("## "):
            sections += 1
            poste = sections == 1
            if sections == 2 and flottante:              # les sections commencent sous la photo
                p.add_run().add_break(WD_BREAK.LINE_CLEAR_ALL)
            p = doc.add_paragraph(style=style("Heading 1"))
            l = l[3:]
        elif l.startswith("### "):
            p = doc.add_paragraph(style=style("Heading 2"))
            l = l[4:]
        elif re.match(r"^\s*[-*] ", l):
            p = doc.add_paragraph(style=style("Compact"))
            l = "• " + re.sub(r"^\s*[-*] ", "", l)
        else:
            g = genre_entete(l) if piece == "cv" and sections == 1 else "lettre" if avant_date else None
            if g and g == groupe and not (g == "lettre" and vide):
                p.add_run().add_break()               # même groupe de l'en-tête : une ligne de plus, pas un paragraphe
            else:
                p = doc.add_paragraph(style=style("Body Text"))
        groupe, vide = g, False
        for i, morceau in enumerate(re.split(r"\*\*", l)):
            if morceau:
                p.add_run(morceau).bold = bool(i % 2)
        if piece == "cv" and sections <= 1:
            if poste:
                _titre_du_poste(p)
            if m["centre"]:
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.save(str(cible))


def _interrompu(d):
    debut = d.get("debut")
    return d["etat"] == "en_cours" and bool(debut) and dt.datetime.now() - dt.datetime.fromisoformat(debut) \
        > dt.timedelta(minutes=INTERROMPU_MIN)


def etat(reg, emp):
    """L'état du dossier ; « interrompu » pour un « en cours » dont la tâche est morte."""
    _schema(reg)
    r = reg.cx.execute("SELECT * FROM dossiers WHERE empreinte=?", (emp,)).fetchone()
    if not r:
        return None
    d = dict(r)
    d["controles"] = json.loads(d["controles"] or "[]")
    if _interrompu(d):
        d["etat"] = "interrompu"
    if d["etat"] == EN_FILE:
        d["rang"] = file_attente(reg).index(emp) + 1
    return d


def libelle(d):
    """Une ligne : où en est le dossier."""
    if d["etat"] == "en_cours":
        return "Dossier en préparation · %s · depuis %s" % (d.get("etape") or "démarrage", (d.get("debut") or "")[11:16])
    if d["etat"] == EN_FILE:
        if d.get("etape") == ETAPE_ATTENTE_IA:
            return "Dossier en attente de l'IA : il commence dès que la machine virtuelle répond"
        rang = d.get("rang") or 1
        return "Dossier en file d'attente · %s" % ("le prochain" if rang == 1 else "%d avant lui" % (rang - 1))
    return {"pret": "Dossier prêt", "a_revoir": "Dossier à revoir avant envoi",
            "echec": "Dossier en échec : %s" % (d.get("erreur") or "")[:120],
            "interrompu": "Dossier interrompu (tâche arrêtée) : à refaire",
            "importe": "Dossier repris de l'ancienne recherche"}.get(d["etat"], d["etat"])


def _sans_dossier(reg):
    """Retenues sans dossier en cours ni fait."""
    _schema(reg)
    faits = {r["empreinte"] for r in reg.cx.execute("SELECT empreinte, etat, debut FROM dossiers "
                                                    "WHERE etat IN ('en_file','en_cours','pret','a_revoir','importe')")
             if not _interrompu(dict(r))}
    return [f for f in reg.liste(["retenue"]) if f["empreinte"] not in faits and not f.get("cv_genere")]


def a_produire(reg):
    """Retenues sans dossier en cours ni fait, avec le texte de l'annonce : rattrapage au passage du matin.
    Celles sans texte attendent que la personne le colle (`en_attente_du_texte`) : un CV ne se construit
    pas sur un titre, et les essayer chaque matin ne ferait qu'une erreur de plus."""
    return [f for f in _sans_dossier(reg) if f.get("texte")]


def en_attente_du_texte(reg):
    """Retenues dont le dossier attend le texte de l'annonce, à coller sur sa page."""
    return [f for f in _sans_dossier(reg) if not f.get("texte")]
