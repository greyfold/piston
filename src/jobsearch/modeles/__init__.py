"""Modèles livrés avec l'application, pris par la production du dossier.

- Cinq modèles de CV (`MODELES_CV`), tous lisibles par les logiciels de tri (ATS) : une seule colonne,
  aucun tableau, cadre, icône ni en-tête de page, et pour seule image la photo facultative de la
  personne (`profil.photo_cv`, à côté du nom) ; intitulés de sections usuels ; polices
  courantes ; le texte reste du texte. Ils ne diffèrent que par la typographie, les couleurs sobres,
  les filets et les espacements. La personne choisit le sien (page « Personnalisation du CV »,
  clé `cv.modele` du profil) ; « classique » est celui par défaut (`CV.docx`), les autres sont
  `CV-<id>.docx`.
- `Lettre.docx` : modèle Word neutre de la lettre.
- Tous ont les styles que `dossier.rendre_docx` attend : Title, Heading 1, Heading 2, Compact,
  Body Text. Ils se refont avec `refaire()` (`uv run python -m jobsearch.modeles`).
- Le PDF n'est pas tiré du Word mais de sa conversion HTML (`apercu.py`) : chaque modèle porte donc
  aussi sa feuille pour la page imprimée (`web`), aux mêmes polices (ou leur équivalent métrique
  libre : Carlito pour Calibri, Caladea pour Cambria, Gelasio pour Georgia, Arimo pour Arial).
- Un modèle personnel (`PERSONNEL`) : un Word que la personne importe sur la même page, souvent l'un
  des cinq exporté puis retouché dans Word. Il vit à côté du profil (`modele-cv.docx`, effacé avec lui),
  jamais dans le code ; seuls comptent ses styles, sa mise en page, son en-tête et son pied de page, le
  texte étant remplacé par chaque CV. Le PDF en reprend la police, les tailles, les couleurs, les filets
  et les marges (`apercu.feuille_personnelle`).
- `methode.md` : la méthode de base « Candidature ciblée », mise dans le contexte fixe du
  dossier.
"""

import io
import os
import zipfile
from pathlib import Path

ICI = Path(__file__).resolve().parent
STYLES_ATTENDUS = ("Title", "Heading 1", "Heading 2", "Compact", "Body Text")
POLICE = "Arial"            # présente partout (macOS, Windows ; Liberation Sans dans LibreOffice)
ENCRE = "1F2933"            # texte
TITRES = "1F3A5F"           # titres : bleu nuit sobre

# Les modèles de CV. Côté Word : police, tailles (pt), couleurs, marges (cm : côtés, haut et bas),
# espacements des titres de section, capitales, filet sous les sections, en-tête centré. Côté PDF
# (`web`) : la police Google Fonts à charger, la pile de polices, les couleurs et les marges de page.
MODELES_CV = {
    "classique": {
        "nom": "Classique",
        "description": "Arial, titres bleu nuit. Sobre et lisible partout : le choix sûr pour tous les secteurs.",
        "police": "Arial", "taille": 10, "titre": 20, "h1": 12, "h2": 10.5,
        "titres": TITRES, "encre": ENCRE, "marges": (2, 1.8), "avant_h1": 10, "apres_h1": 3,
        "majuscules": False, "petites_capitales": False, "filet": None, "centre": False,
        "web": {"google": "Roboto:wght@400;500;700", "pile": "Roboto, Arial, 'Liberation Sans', sans-serif",
                "corps": "10.5pt/1.45", "encre": "#2b2f33", "titres": "#2D3355", "poste": "#2D3355",
                "titre": "20pt", "h1": "12.5pt", "filet": "1px solid #d8dce4", "page": "16mm 18mm"},
    },
    "moderne": {
        "nom": "Moderne",
        "description": "Calibri, sections en capitales soulignées d'un filet bleu pétrole. Net et actuel : tech, services, start-up.",
        "police": "Calibri", "taille": 10.5, "titre": 22, "h1": 11, "h2": 10.5,
        "titres": "1E4D5C", "encre": "222222", "marges": (2, 1.8), "avant_h1": 12, "apres_h1": 4,
        "majuscules": True, "petites_capitales": False, "filet": ("1E4D5C", 8), "centre": False,
        "web": {"google": "Carlito:wght@400;700", "pile": "Calibri, Carlito, 'Liberation Sans', sans-serif",
                "corps": "10.5pt/1.4", "encre": "#222222", "titres": "#1E4D5C", "poste": "#222222",
                "titre": "22pt", "h1": "11pt", "filet": "1.5px solid #1E4D5C", "page": "16mm 18mm"},
    },
    "executif": {
        "nom": "Exécutif",
        "description": "Cambria, en-tête centré, sections en petites capitales. Formel : direction, finance, droit, secteur public.",
        "police": "Cambria", "taille": 10.5, "titre": 20, "h1": 12, "h2": 10.5,
        "titres": "111111", "encre": "222222", "marges": (2.2, 1.8), "avant_h1": 12, "apres_h1": 4,
        "majuscules": False, "petites_capitales": True, "filet": ("555555", 4), "centre": True,
        "web": {"google": "Caladea:wght@400;700", "pile": "Cambria, Caladea, 'Liberation Serif', serif",
                "corps": "10.5pt/1.4", "encre": "#222222", "titres": "#111111", "poste": "#222222",
                "titre": "20pt", "h1": "12pt", "filet": "1px solid #555555", "page": "16mm 20mm"},
    },
    "compact": {
        "nom": "Compact",
        "description": "Arial plus petit, marges étroites, espacements serrés. Pour un long parcours qui doit tenir en deux pages.",
        "police": "Arial", "taille": 9.5, "titre": 16, "h1": 10.5, "h2": 9.5,
        "titres": "111111", "encre": "1F2933", "marges": (1.6, 1.3), "avant_h1": 7, "apres_h1": 2,
        "majuscules": True, "petites_capitales": False, "filet": ("999999", 4), "centre": False,
        "web": {"google": "Arimo:wght@400;700", "pile": "Arial, Arimo, 'Liberation Sans', sans-serif",
                "corps": "9.5pt/1.3", "encre": "#1F2933", "titres": "#111111", "poste": "#1F2933",
                "titre": "16pt", "h1": "10.5pt", "filet": "1px solid #999999", "page": "12mm 15mm"},
    },
    "epure": {
        "nom": "Épuré",
        "description": "Georgia, noir et gris seulement, beaucoup d'air, aucun filet. Élégant : création, communication, enseignement.",
        "police": "Georgia", "taille": 10.5, "titre": 22, "h1": 12, "h2": 10.5,
        "titres": "111111", "encre": "333333", "marges": (2.2, 2), "avant_h1": 14, "apres_h1": 4,
        "majuscules": False, "petites_capitales": False, "filet": None, "centre": False,
        "web": {"google": "Gelasio:wght@400;700", "pile": "Georgia, Gelasio, 'DejaVu Serif', serif",
                "corps": "10.5pt/1.5", "encre": "#333333", "titres": "#111111", "poste": "#333333",
                "titre": "22pt", "h1": "12pt", "filet": "none", "page": "18mm 20mm"},
    },
}
DEFAUT_CV = "classique"


def modele_cv(ident=None):
    """L'identifiant d'un modèle de CV connu ; le modèle par défaut pour tout autre valeur."""
    return ident if ident in MODELES_CV else DEFAUT_CV


def chemin(piece, modele=None):
    """Le modèle Word de la pièce (« cv » ou « lettre ») ; pour le CV, celui du modèle choisi (le modèle
    personnel s'il est choisi et existe encore)."""
    if piece != "cv":
        return ICI / "Lettre.docx"
    if modele == PERSONNEL and a_un_personnel():
        return fichier_personnel()
    m = modele_cv(modele)
    return ICI / ("CV.docx" if m == DEFAUT_CV else "CV-%s.docx" % m)


# --- Modèle personnel : un Word importé par la personne -------------------------------------------------

PERSONNEL = "personnel"
TAILLE_MAX = 5 * 1024 * 1024        # un logo dans l'en-tête, pas une photothèque


class ModeleInvalide(ValueError):
    """Un fichier qui ne peut pas servir de modèle : le message dit pourquoi, en une phrase."""


def fichier_personnel():
    """Où vit le modèle personnel (qu'il existe ou non) : à côté du profil, comme la photo du CV."""
    from .. import config
    return config.chemin_profil().parent / "modele-cv.docx"


def a_un_personnel():
    return fichier_personnel().is_file()


def choix_cv(ident=None):
    """Le modèle de CV choisi : l'un des cinq livrés, ou le modèle personnel s'il existe ; sinon le défaut."""
    return PERSONNEL if ident == PERSONNEL and a_un_personnel() else modele_cv(ident)


def lire(contenu):
    """Ouvre un Word reçu (octets) ; ModeleInvalide s'il ne peut pas servir de modèle."""
    from docx import Document
    if not contenu:
        raise ModeleInvalide("le fichier est vide")
    if len(contenu) > TAILLE_MAX:
        raise ModeleInvalide("le fichier dépasse %d Mo" % (TAILLE_MAX // (1024 * 1024)))
    if not zipfile.is_zipfile(io.BytesIO(contenu)):
        raise ModeleInvalide("ce n'est pas un document Word .docx (un ancien .doc s'enregistre d'abord en .docx)")
    try:
        doc = Document(io.BytesIO(contenu))
    except Exception:
        raise ModeleInvalide("ce n'est pas un document Word .docx lisible (un modèle .dotx ou un document "
                             "avec macros s'enregistre d'abord en document Word .docx)") from None
    if not len(doc.sections):
        raise ModeleInvalide("le document n'a aucune page")
    return doc


def styles_absents(doc):
    """Les styles attendus qui manquent au modèle : le texte qui les utilise prend un style voisin."""
    noms = {st.name for st in doc.styles}
    return [s for s in STYLES_ATTENDUS if s not in noms]


def importer(contenu):
    """Garde le Word reçu comme modèle personnel, à la place de l'ancien. Rend les styles absents (vide :
    complet). ModeleInvalide, et rien ne change, si le fichier ne peut pas servir."""
    doc = lire(contenu)
    cible = fichier_personnel()
    cible.parent.mkdir(parents=True, exist_ok=True)
    provisoire = cible.with_name(cible.name + ".import")
    provisoire.write_bytes(contenu)
    os.replace(provisoire, cible)                   # jamais un modèle à moitié écrit
    return styles_absents(doc)


def supprimer_personnel():
    """Efface le modèle personnel ; rend True s'il y en avait un."""
    f = fichier_personnel()
    if f.is_file():
        f.unlink()
        return True
    return False


def etat_personnel():
    """Ce que la page montre du modèle personnel : None s'il n'y en a pas, sinon sa date et ses styles absents."""
    import datetime as dt
    f = fichier_personnel()
    if not f.is_file():
        return None
    try:
        absents = styles_absents(lire(f.read_bytes()))
    except ModeleInvalide:
        absents = list(STYLES_ATTENDUS)
    return {"date": dt.date.fromtimestamp(f.stat().st_mtime), "absents": absents}


# Ajouté au CV d'exemple de l'export, pour dire quoi retoucher dans Word.
NOTE_EXPORT = (
    "## À propos de ce modèle",
    "Retouche les styles de Word (Title pour le nom, Heading 1 pour les sections, Heading 2 pour les postes, Body "
    "Text pour le texte, Compact pour les puces), les marges, l'en-tête et le pied de page, puis importe ce fichier "
    "dans Personnalisation du CV : chaque CV y remplacera ce texte. Une seule colonne, sans tableau ni zone de "
    "texte, et ton nom dans le corps du document : les logiciels de tri le liront.",
)


# Ce que les cinq modèles respectent, montré sur la page « Personnalisation du CV ».
REGLES_ATS = (
    "Une seule colonne, lue de haut en bas : aucun tableau, cadre, zone de texte ni deuxième colonne.",
    "Nom et coordonnées dans le corps du document, jamais dans l'en-tête ou le pied de page.",
    "Intitulés de sections usuels (Profil, Expérience, Compétences, Formation…), que les logiciels reconnaissent.",
    "Polices courantes, texte de 9,5 à 11 points ; ni icône ni barre de niveau. La photo, si tu en mets une, est la seule image : les logiciels l'ignorent.",
    "Puces simples et dates au même format partout (MM.AAAA) ; Word et PDF au texte sélectionnable.",
)


def exemple_cv(identite=None):
    """Le CV d'exemple de l'aperçu, au format de CV.md : le nom et les coordonnées de la personne s'ils sont
    connus, le reste en texte d'exemple, sans rien de propre à quelqu'un."""
    i = identite or {}
    nom = " ".join(x for x in (i.get("prenom"), i.get("nom")) if x) or "Prénom Nom"
    lieu = " ".join(x for x in (i.get("npa"), i.get("ville")) if x)
    contact = " | ".join(x for x in (", ".join(y for y in (i.get("adresse"), lieu) if y), i.get("telephone"),
                                     i.get("email"), i.get("site"), i.get("linkedin")) if x)
    return "\n".join((
        "# " + nom,
        "## Intitulé exact du poste visé",
        contact or "Adresse | Téléphone | E-mail | LinkedIn",
        "## Profil",
        "Deux ou trois lignes, sans pronom : ce que tu apportes à ce poste, avec les **mots-clés de l'annonce** en gras.",
        "## Expérience",
        "### Intitulé du poste actuel",
        "**Employeur actuel** | Lieu | 01.2022 – aujourd'hui",
        "- Verbe d'action, objet et **résultat chiffré** : la réalisation que le recruteur lit en premier.",
        "- Deuxième réalisation, avec le **mot-clé de l'annonce** placé là où il se prouve.",
        "- Troisième réalisation, courte et concrète.",
        "### Intitulé du poste précédent",
        "**Employeur précédent** | Lieu | 03.2018 – 12.2021",
        "- Réalisation marquante, chiffrée quand les preuves le permettent.",
        "- Autre réalisation utile pour le poste visé.",
        "### Premier poste",
        "**Employeur** | Lieu | 09.2015 – 02.2018",
        "## Compétences",
        "- **Métier :** compétence, compétence, compétence",
        "- **Outils :** logiciel, logiciel, méthode",
        "## Formation",
        "- Diplôme | École | 2012 – 2015",
        "## Certifications",
        "- Certification | Organisme | 06.2023",
        "## Langues",
        "- Français : langue maternelle",
        "- Anglais : courant (C1)",
    ))


def methode():
    return (ICI / "methode.md").read_text(encoding="utf-8").strip()


# --- Fabrication des modèles ---------------------------------------------------------


def _police(style, taille=None, gras=None, couleur=None, police=POLICE, encre=ENCRE):
    """Police explicite : les attributs de thème (asciiTheme…) du modèle de python-docx
    l'emporteraient sinon sur le nom de police."""
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor
    f = style.font
    f.name = police
    rpr = style.element.get_or_add_rPr()
    polices = rpr.find(qn("w:rFonts"))
    for attr in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
        polices.attrib.pop(qn(attr), None)
    for attr in ("w:eastAsia", "w:cs"):
        polices.set(qn(attr), police)
    if taille:
        f.size = Pt(taille)
    if gras is not None:
        f.bold = gras
    f.italic = False
    f.color.rgb = RGBColor.from_string(couleur or encre)


def _paragraphe(style, avant=0, apres=0, interligne=1.0, suivant=False):
    from docx.shared import Pt
    pf = style.paragraph_format
    pf.space_before, pf.space_after, pf.line_spacing = Pt(avant), Pt(apres), interligne
    pf.keep_with_next = suivant


def _sans_bordure(style):
    from docx.oxml.ns import qn
    ppr = style.element.get_or_add_pPr()
    for el in ppr.findall(qn("w:pBdr")):
        ppr.remove(el)


def _filet(style, couleur, epaisseur):
    """Filet sous le paragraphe (bordure de paragraphe, pas une forme : les logiciels de tri l'ignorent)."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    ppr = style.element.get_or_add_pPr()
    bord = OxmlElement("w:pBdr")
    bas = OxmlElement("w:bottom")
    for k, v in (("w:val", "single"), ("w:sz", str(epaisseur)), ("w:space", "1"), ("w:color", couleur)):
        bas.set(qn(k), v)
    bord.append(bas)
    # À sa place dans le schéma (avant shd, tabs, spacing, ind, jc…) : Word refuse sinon le fichier.
    ppr.insert_element_before(bord, "w:shd", "w:tabs", "w:suppressAutoHyphens", "w:kinsoku", "w:wordWrap",
                              "w:overflowPunct", "w:topLinePunct", "w:autoSpaceDE", "w:autoSpaceDN", "w:bidi",
                              "w:adjustRightInd", "w:snapToGrid", "w:spacing", "w:ind", "w:contextualSpacing",
                              "w:mirrorIndents", "w:suppressOverlap", "w:jc", "w:textDirection",
                              "w:textAlignment", "w:textboxTightWrap", "w:outlineLvl", "w:divId", "w:cnfStyle",
                              "w:rPr", "w:sectPr", "w:pPrChange")


def _seul(style):
    """Sans style de caractère lié (« Heading1Char »…, aux polices de thème du modèle de
    python-docx) ni espacement de lettres : certains lecteurs (Aperçu, Pages) les suivent."""
    from docx.oxml.ns import qn
    for el in style.element.findall(qn("w:link")):
        style.element.remove(el)
    rpr = style.element.get_or_add_rPr()
    for el in rpr.findall(qn("w:spacing")) + rpr.findall(qn("w:szCs")):
        rpr.remove(el)


def fabriquer(cible, piece, modele=None):
    """Écrit le modèle Word de la lettre, ou du CV pour le modèle `modele` (par défaut, « classique »)."""
    from docx import Document
    from docx.enum.style import WD_STYLE_TYPE
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Pt
    cv = piece == "cv"
    m = MODELES_CV[modele_cv(modele)] if cv else MODELES_CV[DEFAUT_CV]
    police = dict(police=m["police"], encre=m["encre"])
    doc = Document()
    s = doc.sections[0]
    s.page_width, s.page_height = Cm(21), Cm(29.7)
    cote, haut = m["marges"] if cv else (2.5, None)
    s.left_margin = s.right_margin = Cm(cote)
    s.top_margin, s.bottom_margin = (Cm(haut), Cm(haut)) if cv else (Cm(2.5), Cm(2.2))
    styles = doc.styles
    taille = m["taille"] if cv else 11
    serre = cv and m["taille"] < 10                             # modèle compact : espacements resserrés

    normal = styles["Normal"]
    _police(normal, taille, **police)
    _paragraphe(normal, 0, 0, 1.0)

    corps = styles["Body Text"]
    _police(corps, taille, **police)
    _paragraphe(corps, 0, (2 if serre else 3) if cv else 9, (1.05 if serre else 1.1) if cv else 1.2)

    if "Compact" in [st.name for st in styles]:
        compact = styles["Compact"]
    else:
        compact = styles.add_style("Compact", WD_STYLE_TYPE.PARAGRAPH)
    compact.base_style = corps
    _police(compact, taille, **police)
    _paragraphe(compact, 0, 1 if serre else 1.5, 1.05 if serre else 1.1)
    compact.paragraph_format.left_indent = Cm(0.45)            # « • texte » : la suite s'aligne sous le texte
    compact.paragraph_format.first_line_indent = Cm(-0.3)

    titre = styles["Title"]
    _police(titre, m["titre"] if cv else 16, True, m["titres"], **police)
    _paragraphe(titre, 0, 2, 1.0, suivant=True)
    _sans_bordure(titre)

    h1 = styles["Heading 1"]
    _police(h1, m["h1"] if cv else 12, True, m["titres"], **police)
    _paragraphe(h1, m["avant_h1"] if cv else 10, m["apres_h1"] if cv else 3, 1.0, suivant=True)

    h2 = styles["Heading 2"]
    _police(h2, m["h2"] if cv else 11, True, m["encre"], **police)
    _paragraphe(h2, 4 if serre else 6, 1, 1.0, suivant=True)

    for st in (titre, h1, h2):
        st.font.all_caps = False
        st.font.size = st.font.size or Pt(taille)
        _seul(st)
    if cv:
        if m["majuscules"]:
            h1.font.all_caps = True
        if m["petites_capitales"]:
            h1.font.small_caps = True
        if m["filet"]:
            _filet(h1, *m["filet"])
        if m["centre"]:
            titre.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for nom in ("Title Char", "Heading 1 Char", "Heading 2 Char"):       # plus liés à rien
        lie = next((st for st in styles if st.name == nom), None)
        if lie is not None:
            lie.element.getparent().remove(lie.element)
    corps_doc = doc.element.body
    for el in list(corps_doc):
        if not el.tag.endswith("sectPr"):
            corps_doc.remove(el)
    doc.core_properties.author = ""
    doc.core_properties.title = ""
    doc.core_properties.comments = ""
    doc.core_properties.category = ("cv:" + modele_cv(modele)) if cv else "lettre"   # lu par apercu.py
    doc.save(str(cible))
    return cible


def refaire():
    """Réécrit les modèles livrés (après un changement de mise en page ci-dessus)."""
    return [fabriquer(chemin("cv", m), "cv", m) for m in MODELES_CV] + [fabriquer(chemin("lettre"), "lettre")]
