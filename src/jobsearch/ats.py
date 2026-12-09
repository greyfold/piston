"""Couverture des mots-clés d'un CV face à une annonce (appelée par `motscles.py`).

Mots vides en français, en anglais et en allemand, les trois langues des annonces suisses :

1. Couverture lexicale : les termes de l'annonce (groupes de un à trois mots,
   sans mots vides) sont cherchés dans le CV, à la racine près (« facilitated »
   compte pour « facilitate »).
2. Pièges de format : sections aux noms exotiques, dates illisibles par une
   machine, sigles jamais développés, coordonnées absentes.

Ne lit et n'écrit aucun fichier : il compte et il alerte.
"""

import collections
import html
import re
import unicodedata

VIDES = set("""
a an and are as at be by for from has have in into is it its of on or that the to with will you your our
we us their they this these those which who whom across able about after all also any been being both can
could do does each more most must not other over own same should so some such than then there under until
up very what when where while would within without work role you'll we're join beyond including etc via
per new well good strong plus may might year years every them how

le la les de des du un une et en pour dans sur avec au aux par est sont ou qui que dont votre vos nous
notre nos vous leur leurs ses son sa ces cet cette tout tous toute toutes etre avoir sera seront ont
avez etes plus tres bien sans sous entre afin ainsi comme chez lors selon aussi encore autre autres
mais donc car faire fait poste postes mission missions profil
entreprise societe offre offrons recherchons cherchons rejoindre sein cadre type taux
idealement egalement notamment niveau bonne bonnes connaissance connaissances capacite
maitrisez disposez possedez souhaitez aimez savez justifiez beneficiez souhaite souhaitee souhaitees
souhaites requis requise requises apprecie appreciee atout minimum ans annee annees
directement differents differentes participer contribuer comprendre nouveau nouvelle nouveaux nouvelles

und der die das den dem des ein eine einer eines einem einen fur mit von zu zur zum auf bei als wir sie
ihr ihre ihren ihrem unsere unser unserer unseren sowie oder ist sind werden wird haben hast hat im in an
aus nach uber durch sich auch noch sehr gute guten gutes bieten suchen deine dein dich dir du ihnen
stelle aufgaben bereich
""".split())

# Compléments de nom admis à l'intérieur d'un terme : « gestion de projet », « esprit d'équipe »,
# « head of product ». Pas « et » ni « la » : « équipe et anglais » ou « piloter la roadmap »
# ne sont pas des termes. Ils ne comptent pas pour la présence dans le CV.
LIAISONS = {"de", "d", "du", "des", "of", "fur", "der"}

# Mots qui portent du sens dans une phrase mais ne sont jamais un mot-clé de CV : ils ne commencent
# ni ne terminent un terme (« excellente compréhension », « vie professionnelle », « point of contact »).
GENERIQUES = set("""
experience experiences experimente experimentee professionnel professionnelle professionnels
professionnelles vie privee equivalent equivalente equivalents equivalentes coherence consulter
contacter cliquez cliquant cliquer courriel site internet page informations renseignements
collaborateur collaborateurs collaboratrice collaboratrices trices personne personnes grand grande
grands grandes diversite possibilite possibilites opportunite opportunites candidature candidatures
candidat candidate candidats excellent excellente excellents excellentes developper assurer garantir
veiller favoriser proposer proposant permettre pourrez decouvrir invitons enjeux besoins acteurs
orientations fonctionnement objectif objectifs ameliorations conditions avantages travail travailler
quotidien plusieurs nombreux nombreuses differents differentes divers diverses varie variee varies
variees stimulant stimulants stimulante dynamique motive motivee interessant interessante fonction
entree delai convenir lien etroit etroite cours mise charge cahier atteinte complement completer
ideal ideale premier premiere fort forte solide solides capacites aptitude aptitudes comprehension
excellence important importante cle cles titre juge jugee
experienced professional professionals opportunity opportunities environment community company
companies presence needs dynamic different potential large number point contact understanding
ability abilities skills skilled knowledge related relevant required requirements preferred proven
track record apply application applications candidate candidates position benefits offer location
based office people world help make ensure provide unique key ideal successful success great
passionate passion motivated highly various multiple desire familiarity proficiency proficient
enormous vibrant stimulating friendly atmosphere equal access diverse thorough appropriate regular
wide wider way ways look looking want join joining level levels ambitious initial focus part play
lead leading leads drive driving contribute contributing build building support supporting manage
managing develop developing deliver create creating identify execute collaborate interact represent
prepare acquire resolve serve enrich maintain following proposing become helping unleash establish
establishing providing demonstrating thrive inspire shaping expanding excellent exceptional
erfahrung erfahrungen mehrjahrige unternehmen mitarbeitende mitarbeiter mitarbeiterinnen
abgeschlossene abgeschlossener bewerbung bewerbungen freuen spannende spannendes vielseitige
vielseitiges moderne modernes attraktive attraktives arbeitsplatz umfeld moglichkeit moglichkeiten
idealerweise einwandfreie ausgepragte motivierte engagierte interessante abwechslungsreiche hohe
hohes freude flexible arbeitszeiten
maitrise maitriser oeuvre eventuel eventuels eventuelle eventuelles antecedents judiciaires casier
derouleront deroulera between several working winning focuses compelling privileged talented deux trois quatre cinq six
two three four five zwei drei vier funf
suisse suisses switzerland swiss schweiz schweizer romande romandie alemanique europe european europeen
europeenne
""".split())

# Mots qui comptent dans un terme (« gestion de projet », « business development ») mais trop vagues
# pour être un mot-clé à eux seuls.
FAIBLES = set("""
gestion projet projets project projects management development developpement business team teams
equipe equipes solution solutions service services information informations systeme systemes
growth performance evolution conduite transversal transversale transversaux transversales public
senior responsable activites activities organisationnel organisationnelle organisationnels
organisationnelles financier financiere financiers financieres
""".split())

# Annonces : sections qui décrivent l'employeur, ses avantages ou la façon de postuler, pas le poste
# (intitulés pliés : minuscules, sans accents).
SECTIONS_HORS_POSTE = re.compile(
    r"^(?:qui sommes|a propos|about (?:us|the company|the employer)|who we are|uber uns|wer wir sind"
    r"|unser unternehmen|das unternehmen|notre entreprise|l.?entreprise|l.?employeur|our company"
    r"|the company|pourquoi|why |ce que nous|nous (?:vous )?(?:offrons|proposons)|notre offre"
    r"|nos avantages|vos avantages|avantages|we offer|what we offer|our offer|benefits|perks"
    r"|wir bieten|was wir bieten|unser angebot|das bieten wir|informations?\b|renseignements|infos?\b"
    r"|contact|kontakt|interess|postuler|comment postuler|votre candidature|candidature|how to apply"
    r"|bewerbung|entree en fonction|date d.entree|delai|lieu de travail|conditions|employment conditions"
    r"|additional information|weitere informationen|start(?:ing)? date)")
SECTIONS_DU_POSTE = re.compile(
    r"^(?:(?:vos|votre|your|the|ihre|ihr|deine|dein|tes|ton|main|key|principales?) )?"
    r"(?:taches|missions?|responsabilites|activites|role|profil|profile|qualifications?|competences"
    r"|exigences|requirements|skills|duties|responsibilities|aufgaben|anforderungen|description|descriptif|job)")
_INTITULES = re.compile(r"^[ \t]*#{1,6}[ \t]*(?P<md>[^\n]+?)[ \t#]*$"
                        r"|\*\*(?P<gras>[^*\n]{2,80}?)\*\*"
                        r"|^[ \t]*(?P<dp>[^\n.:*#]{2,60}?)[ \t]*:[ \t]*$", re.M)

# Phrases de prise de contact : adresse, lien, téléphone, invitation à cliquer ou à écrire.
_CONTACT = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+|https?://|www\.|(?:\+|\b0)\d[\d .]{7,}\d"
                      r"|\b(?:contactez|contacter|contact us|please contact|kontaktieren|wenden sie sich"
                      r"|cliquez|cliquant|click here|klicken|postulez|apply now|jetzt bewerben)\b"
                      r"|\b(?:19|20)\d\d\b", re.I)     # une année : calendrier du recrutement

# Mots qui annoncent le nom d'une personne (« contacter Jeanne Dupont », « Mme Dupont »).
_PERSONNE = re.compile(r"(?:\b(?i:m\.|mme|mlle|monsieur|madame|mr\.?|mrs\.?|ms\.?|herr|frau|contacter|contactez"
                       r"|contact|kontakt|ansprechperson|ansprechpartner(?:in)?)[ \t]*:?[ \t]+)"
                       r"([A-ZÀ-Ý][\w\-]+(?:[ \t]+[A-ZÀ-Ý][\w\-]+){1,2})")

# Mots qui désignent un organisme : le sigle entre parenthèses qui les suit est son nom
# (« Direction générale de l'enfance (DGEJ) »), pas une compétence.
ORGANISMES = set("""
direction unite service office departement department division institut institute center centre bureau
secretariat amt abteilung direktion faculte faculty ecole school laboratoire laboratory presidency
commission conseil council agence agency fondation foundation association administration hopital
hospital universite university
""".split())
FAIBLES |= ORGANISMES                   # « center » ou « service » seuls ne disent rien du poste

SECTIONS_STANDARD = {
    "experience", "professional experience", "work experience", "employment",
    "experience professionnelle", "experiences", "experiences professionnelles", "parcours professionnel",
    "berufserfahrung", "berufliche erfahrung", "werdegang", "beruflicher werdegang",
    "education", "formation", "formations", "ausbildung", "bildung", "aus- und weiterbildung",
    "skills", "core skills", "technical skills", "competences", "kenntnisse", "kompetenzen", "fahigkeiten",
    "certifications", "certificats", "certificates", "zertifikate", "zertifizierungen", "weiterbildung",
    "summary", "professional summary", "profile", "profil", "kurzprofil",
    "languages", "langues", "sprachen", "sprachkenntnisse",
}

FORMES_JURIDIQUES = {"LP", "SA", "AG", "SARL", "SÀRL", "GMBH", "LLC", "LTD", "INC", "PLC", "NV", "BV", "SAS"}

# Sigles qu'un recruteur suisse lit sans dictionnaire : les signaler serait du bruit.
SIGLES_CONNUS = {"CV", "AI", "IA", "KI", "UX", "UI", "IT", "HR", "RH", "CRM", "ERP", "SEO", "SAAS", "B2B",
                 "B2C", "ATS", "EPFL", "ETH", "ETHZ", "HES", "HEC", "CFC", "EFZ", "MBA", "CAS", "DAS", "MAS",
                 "CIO", "CTO", "CDO", "COO", "CEO", "CFO", "KPI", "PDF", "API", "SQL", "HTML", "CSS", "PHP",
                 "AWS", "GCP", "SAP", "PMP", "OKR", "ROI", "PME", "KMU", "NPA", "PLZ", "CH", "EU", "USA"}


# Ligatures que la décomposition Unicode laisse entières : sans elles, « œuvre » devient « uvre ».
LIGATURES = str.maketrans({"œ": "oe", "Œ": "OE", "æ": "ae", "Æ": "AE", "ß": "ss"})


def sans_accents(t):
    t = t.translate(LIGATURES)
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")


def mots(texte):
    # Un trait d'union ou une barre ne tient que entre deux caractères : « a--- » n'est pas un mot.
    return re.findall(r"[a-z0-9](?:[a-z0-9+#]|[-/](?=[a-z0-9]))*", sans_accents(texte.lower()))


def racine(m):
    """Racinisation grossière, suffisante pour comparer un CV et une annonce
    (« facilitated » et « facilitate », « gestion » et « gestions »)."""
    if len(m) > 4 and m.endswith("ies"):
        return m[:-3] + "y"
    for suf in ("ations", "ation", "ings", "ing", "ements", "ement", "ungen", "ung", "ed", "er", "es", "en", "s"):
        if len(m) > len(suf) + 3 and m.endswith(suf):
            m = m[: -len(suf)]
            break
    return m[:-1] if len(m) > 4 and m.endswith("e") else m


def _segments(texte):
    """Morceaux de texte qu'un terme ne traverse pas : phrases, membres d'énumération, lignes."""
    return re.split(r"[.!?;:,](?:\s|$)|[()\[\]\n•·|]|\s[/–—-]\s", texte)


def _porteur(m):
    return len(m) >= 3 and m not in VIDES and m not in GENERIQUES and sum(c.isalpha() for c in m) >= 2


def _terme(groupe):
    """Un groupe de mots fait un terme s'il commence et finit par un mot porteur et que ses
    mots intérieurs sont porteurs ou de simples liaisons. Seul, un mot vague n'en est pas un."""
    if len(groupe) == 1:
        return _porteur(groupe[0]) and groupe[0] not in FAIBLES
    return (_porteur(groupe[0]) and _porteur(groupe[-1])
            and all(_porteur(x) or x in LIAISONS for x in groupe[1:-1]))


def ngrammes(texte, n_max=3):
    sortie = collections.Counter()
    for segment in _segments(texte):
        ms = mots(segment)
        for n in range(1, n_max + 1):
            for i in range(len(ms) - n + 1):
                if _terme(ms[i:i + n]):
                    sortie[" ".join(ms[i:i + n])] += 1
    return sortie


def present(terme, cv_racines, cv_texte):
    """Un terme est présent si tous ses mots porteurs le sont, à la racine près."""
    return terme in cv_texte or all(racine(m) in cv_racines for m in terme.split() if m not in LIAISONS)


def texte_annonce(brut):
    """L'annonce seule, sans les notes de veille éventuelles au-dessus."""
    m = re.search(r"^##+ +Texte de l'annonce\s*$", brut, re.M | re.I)
    return brut[m.end():] if m else brut


def normaliser(texte):
    """Texte d'annonce tel qu'on le lit : entités HTML (« &nbsp; »), échappements Markdown,
    espaces insécables, puces mal décodées (« â€¢ »), apostrophes devenues traits d'union
    (« l-Unité », « qu-ils »)."""
    t = html.unescape(texte)
    t = re.sub(r"&?\bnbsp\b;?", " ", t, flags=re.I)
    t = t.replace("\\", "")
    t = re.sub(r"[\u00a0\u2007\u2009\u200a\u200b\u202f\ufeff]", " ", t)
    t = re.sub(r"â[-–—\u0080-\u00bf€™œ]+", " ", t)
    return re.sub(r"\b(qu|jusqu|lorsqu|puisqu|[cdjlmnst])-(?=[a-zà-ÿ])", r"\1'", t, flags=re.I)


def passages_du_poste(texte):
    """Le texte qui décrit le poste : sans les sections sur l'employeur, ses avantages ou la façon de
    postuler, ni les phrases de contact (adresse, lien, téléphone, nom à qui écrire)."""
    garder, morceaux, debut = True, [], 0
    for m in _INTITULES.finditer(texte):
        intitule = sans_accents((m.group("md") or m.group("gras") or m.group("dp")).lower()).strip(" *:-")
        if SECTIONS_HORS_POSTE.match(intitule):
            nouveau = False
        elif SECTIONS_DU_POSTE.match(intitule) or not m.group("gras"):
            nouveau = True
        else:                           # mot en gras dans une phrase : la section continue
            continue
        if garder:
            morceaux.append(texte[debut:m.start()])
        garder, debut = nouveau, m.end()
    if garder:
        morceaux.append(texte[debut:])
    phrases = re.split(r"(?<=[.!?;])\s+|\n+", "\n".join(morceaux))
    utile = "\n".join(p for p in phrases if not _CONTACT.search(p))
    return utile if len(mots(utile)) >= 20 else texte   # découpage trop gourmand : l'annonce entière


def personnes(texte):
    """Mots des noms de personnes cités (contact, adresse prénom.nom@…) : jamais des mots-clés."""
    noms = set()
    for local in re.findall(r"([A-Za-z][\w.\-]*)@[\w-]+\.", texte):
        if re.search(r"[._\-]", local):
            noms |= {x for x in re.split(r"[._\-\d]+", sans_accents(local.lower())) if len(x) >= 3}
    for m in _PERSONNE.finditer(texte):
        noms |= set(mots(m.group(1)))
    return noms


def organismes(texte):
    """(sigles, noms) des organismes nommés avec leur sigle : « Unité système et organisation (USO) »
    donne {« uso »} et {« unite systeme et organisation »}. Le service qui recrute n'est pas une
    compétence."""
    sigles, noms = set(), set()
    for m in re.finditer(r"\(([A-Z][A-Z0-9&]{1,7})\)", texte):
        avant = re.split(r"[()\n.;:]", texte[max(0, m.start() - 150):m.start()])[-1]
        ms = mots(avant)[-10:]
        for i, w in enumerate(ms):
            if any(x in ORGANISMES for x in w.split("-")):
                sigles |= set(mots(m.group(1)))
                noms.add(" ".join(ms[i:]))
                break
    return sigles, noms


def a_ignorer(brut):
    """Le nom de l'entreprise (titre « # Entreprise — Poste » d'Annonce.md) ne compte pas :
    il ne figure jamais sur un CV."""
    m = re.search(r"^# +(.+)$", brut, re.M)
    return {x for x in mots(m.group(1).split("—")[0]) if len(x) > 2} if m else set()


def _dans(court, long):
    return court != long and (" %s " % court) in (" %s " % long)


def couverture(cv, annonce, combien, ignores=frozenset(), noms=()):
    """(présents, absents) : listes de (terme, occurrences dans l'annonce). `ignores` : mots (ou
    termes entiers) qui ne comptent pas ; `noms` : noms d'organismes dont aucun morceau ne compte."""
    compte = ngrammes(annonce)
    # Formes d'un même terme (« client » et « clients ») : une seule, la plus fréquente, avec leur total.
    formes = {}
    for t, n in compte.most_common():
        cle = " ".join(racine(m) for m in t.split() if m not in LIAISONS)
        f, total = formes.get(cle, (t, 0))
        formes[cle] = (f, total + n)
    # Termes répétés ou de plusieurs mots : un mot vu une fois n'est pas une exigence, trois mots sans
    # liaison vus une fois sont un bout de phrase (« combine business development »).
    seuil_n = lambda t: 1 if len(t.split()) == 2 or (" " in t and set(t.split()) & LIAISONS) else 2
    candidats = [(t, n) for t, n in formes.values()
                 if n >= seuil_n(t) and t not in ignores
                 and not any(m in ignores for m in t.split())
                 and not any(t == o or (" " in t and _dans(t, o)) for o in noms)]
    # Un terme de plusieurs mots est plus précis qu'un mot seul : il passe devant à fréquence égale.
    candidats.sort(key=lambda x: (-x[1] * (1.5 if " " in x[0] else 1), -len(x[0])))
    gardes = []
    for t, n in candidats:
        # « generative » s'efface devant « generative ai » s'il n'apparaît pas ailleurs.
        if sum(ng for g, ng in gardes if _dans(t, g)) >= n:
            continue
        gardes.append((t, n))
        if len(gardes) >= combien:
            break
    cv_texte = " ".join(mots(cv))
    cv_racines = {racine(m) for m in mots(cv)}
    presents = [(t, n) for t, n in gardes if present(t, cv_racines, cv_texte)]
    absents = [(t, n) for t, n in gardes if not present(t, cv_racines, cv_texte)]
    return presents, absents


def format_cv(cv):
    """Points d'attention de format, triés."""
    alertes = []
    standard = {sans_accents(s) for s in SECTIONS_STANDARD}
    lignes_h2 = re.findall(r"^## +(.+)$", cv, re.M)
    for t in lignes_h2[1:]:            # la première ligne ## est le titre du poste, pas une section
        if sans_accents(t.strip().lower()) not in standard:
            alertes.append("Section « %s » : titre non standard, un logiciel de tri peut ne pas la reconnaître."
                           % t.strip())
    if not re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", cv):
        alertes.append("Aucune adresse e-mail trouvée.")
    if not re.search(r"\+\d[\d ]{8,}", cv):
        alertes.append("Aucun numéro de téléphone au format international.")
    if not re.search(r"\b\d{2}\.\d{4}\b", cv):
        alertes.append("Aucune date au format MM.AAAA : les dates d'emploi doivent être lisibles par une machine.")
    for sigle in re.findall(r"\b[A-Z]{2,5}\b", cv):
        if sigle in SIGLES_CONNUS or sigle in FORMES_JURIDIQUES:
            continue
        if not re.search(re.escape(sigle) + r"\s*\(", cv) and not re.search(r"\(\s*" + re.escape(sigle) + r"\s*\)", cv):
            alertes.append("Sigle « %s » jamais développé : l'écrire une fois en toutes lettres." % sigle)
    puces = len(re.findall(r"^- ", cv, re.M))
    if puces > 25:
        alertes.append("%d puces : au-delà de 25, le CV se dilue." % puces)
    return sorted(set(alertes))
