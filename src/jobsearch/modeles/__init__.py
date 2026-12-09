"""Modèles livrés avec l'application, pris par la production du dossier.

- `CV.docx` et `Lettre.docx` : modèles Word neutres (A4, Arial, aucune couleur de marque),
  avec les styles que `dossier.rendre_docx` attend : Title, Heading 1, Heading 2, Compact,
  Body Text. Ils se refont avec `fabriquer()` (`uv run python -m jobsearch.modeles`).
- `methode.md` : la méthode de base « Candidature ciblée », mise dans le contexte fixe du
  dossier.

Un modèle personnel (Réglages › Modèle de CV) remplace le modèle livré : il vit dans le dossier de
données (`modeles/CV.docx`), jamais à côté du code. Il s'exporte rempli d'un CV d'exemple qui montre
chaque style ; à l'import, seuls comptent ses styles, sa mise en page, son en-tête et son pied de page.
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
NOMS = {"cv": "CV.docx", "lettre": "Lettre.docx"}
TAILLE_MAX = 5 * 1024 * 1024     # un logo dans l'en-tête, pas une photothèque
# Marque posée dans les propriétés d'un Word rendu avec un modèle personnel : l'aperçu et le PDF reprennent
# alors ses polices, couleurs et marges (`apercu.css_du_modele`) ; sans elle, la mise en page de l'application.
MARQUE_PERSONNEL = "piston:modele-personnel"

# Le CV d'exemple de l'export : chaque style du modèle y paraît une fois, sans rien de propre à une personne.
EXEMPLE_CV = """# Prénom Nom
Rue et numéro · NPA Localité · +41 00 000 00 00 · adresse@exemple.ch
## Titre du poste visé
Ce paragraphe a le style « Body Text » : le texte courant du CV, comme le profil en tête.
## Expérience professionnelle
### Intitulé du poste · Employeur · MM.AAAA – MM.AAAA
Une ligne de contexte sur le poste, au style « Body Text ».
- Une puce au style « Compact » : une réalisation par ligne.
- Une deuxième puce, plus longue, pour voir comment la ligne se replie sous le texte et non sous la puce.
### Intitulé d'un poste précédent · Employeur · MM.AAAA – MM.AAAA
- Une réalisation de ce poste.
## Formation
### Diplôme · Établissement · AAAA
## Compétences
**Domaine :** compétence, compétence, compétence
## À propos de ce modèle
Modifie les styles de Word (Title, Heading 1, Heading 2, Body Text, Compact), les marges, l'en-tête et le pied de page plutôt que ce texte : à l'import, l'application garde la mise en page et remplace ce texte par chaque CV.
"""


class ModeleInvalide(ValueError):
    """Un fichier qui ne peut pas servir de modèle : le message dit pourquoi, en une phrase."""


def livre(piece):
    """Le modèle Word livré avec l'application pour la pièce (« cv » ou « lettre »)."""
    return ICI / NOMS["cv" if piece == "cv" else "lettre"]


def personnel(piece):
    """Où vit le modèle personnel de la pièce (qu'il existe ou non) : dans le dossier de données."""
    from .. import config
    return config.DATA / "modeles" / NOMS["cv" if piece == "cv" else "lettre"]


def chemin(piece):
    """Le modèle Word de la pièce : le modèle personnel s'il y en a un, sinon celui livré."""
    p = personnel(piece)
    return p if p.is_file() else livre(piece)


def lire(contenu):
    """Ouvre un fichier Word reçu (octets) ; ModeleInvalide s'il ne peut pas servir de modèle."""
    from docx import Document
    if not contenu:
        raise ModeleInvalide("le fichier est vide")
    if len(contenu) > TAILLE_MAX:
        raise ModeleInvalide("le fichier dépasse %d Mo" % (TAILLE_MAX // (1024 * 1024)))
    if not zipfile.is_zipfile(io.BytesIO(contenu)):
        raise ModeleInvalide("ce n'est pas un document Word .docx (un ancien .doc s'enregistre d'abord en .docx)")
    try:
        return Document(io.BytesIO(contenu))
    except Exception:
        raise ModeleInvalide("ce n'est pas un document Word .docx lisible (un modèle .dotx ou un document "
                             "avec macros s'enregistre d'abord en document Word .docx)") from None


def styles_absents(doc):
    """Les styles attendus qui manquent au modèle : le texte qui les utilise prend un style voisin."""
    noms = {st.name for st in doc.styles}
    return [s for s in STYLES_ATTENDUS if s not in noms]


def importer(piece, contenu):
    """Garde le fichier reçu comme modèle personnel de la pièce. Rend les styles absents (liste vide :
    complet). ModeleInvalide, et rien ne change, si le fichier ne peut pas servir."""
    doc = lire(contenu)
    if not len(doc.sections):
        raise ModeleInvalide("le document n'a aucune page")
    cible = personnel(piece)
    cible.parent.mkdir(parents=True, exist_ok=True)
    provisoire = cible.with_suffix(".import")
    provisoire.write_bytes(contenu)
    os.replace(provisoire, cible)                # jamais un modèle à moitié écrit
    return styles_absents(doc)


def retablir(piece):
    """Revient au modèle livré : le modèle personnel est effacé. Rend True s'il y en avait un."""
    p = personnel(piece)
    if p.is_file():
        p.unlink()
        return True
    return False


def etat(piece):
    """Ce que la page de réglage montre : modèle personnel ou livré, date d'import, styles absents."""
    import datetime as dt
    p = personnel(piece)
    if not p.is_file():
        return {"personnel": False, "date": None, "absents": []}
    try:
        absents = styles_absents(lire(p.read_bytes()))
    except ModeleInvalide:
        absents = list(STYLES_ATTENDUS)
    return {"personnel": True, "date": dt.date.fromtimestamp(p.stat().st_mtime), "absents": absents}


def methode():
    return (ICI / "methode.md").read_text(encoding="utf-8").strip()


# --- Fabrication des modèles ---------------------------------------------------------


def _police(style, taille=None, gras=None, couleur=None):
    """Police explicite : les attributs de thème (asciiTheme…) du modèle de python-docx
    l'emporteraient sinon sur le nom de police."""
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor
    f = style.font
    f.name = POLICE
    rpr = style.element.get_or_add_rPr()
    polices = rpr.find(qn("w:rFonts"))
    for attr in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
        polices.attrib.pop(qn(attr), None)
    for attr in ("w:eastAsia", "w:cs"):
        polices.set(qn(attr), POLICE)
    if taille:
        f.size = Pt(taille)
    if gras is not None:
        f.bold = gras
    f.italic = False
    f.color.rgb = RGBColor.from_string(couleur or ENCRE)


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


def _seul(style):
    """Sans style de caractère lié (« Heading1Char »…, aux polices de thème du modèle de
    python-docx) ni espacement de lettres : certains lecteurs (Aperçu, Pages) les suivent."""
    from docx.oxml.ns import qn
    for el in style.element.findall(qn("w:link")):
        style.element.remove(el)
    rpr = style.element.get_or_add_rPr()
    for el in rpr.findall(qn("w:spacing")) + rpr.findall(qn("w:szCs")):
        rpr.remove(el)


def fabriquer(cible, piece):
    """Écrit un modèle Word neutre pour « cv » ou « lettre »."""
    from docx import Document
    from docx.enum.style import WD_STYLE_TYPE
    from docx.shared import Cm, Pt
    cv = piece == "cv"
    doc = Document()
    s = doc.sections[0]
    s.page_width, s.page_height = Cm(21), Cm(29.7)
    marge = Cm(2) if cv else Cm(2.5)
    s.left_margin = s.right_margin = marge
    s.top_margin, s.bottom_margin = (Cm(1.8), Cm(1.8)) if cv else (Cm(2.5), Cm(2.2))
    styles = doc.styles
    taille = 10 if cv else 11

    normal = styles["Normal"]
    _police(normal, taille)
    _paragraphe(normal, 0, 0, 1.0)

    corps = styles["Body Text"]
    _police(corps, taille)
    _paragraphe(corps, 0, 3 if cv else 9, 1.1 if cv else 1.2)

    if "Compact" in [st.name for st in styles]:
        compact = styles["Compact"]
    else:
        compact = styles.add_style("Compact", WD_STYLE_TYPE.PARAGRAPH)
    compact.base_style = corps
    _police(compact, taille)
    _paragraphe(compact, 0, 1.5, 1.1)
    compact.paragraph_format.left_indent = Cm(0.45)            # « • texte » : la suite s'aligne sous le texte
    compact.paragraph_format.first_line_indent = Cm(-0.3)

    titre = styles["Title"]
    _police(titre, 20 if cv else 16, True, TITRES)
    _paragraphe(titre, 0, 2, 1.0, suivant=True)
    _sans_bordure(titre)

    h1 = styles["Heading 1"]
    _police(h1, 12 if cv else 12, True, TITRES)
    _paragraphe(h1, 10, 3, 1.0, suivant=True)

    h2 = styles["Heading 2"]
    _police(h2, 10.5 if cv else 11, True, ENCRE)
    _paragraphe(h2, 6, 1, 1.0, suivant=True)

    for st in (titre, h1, h2):
        st.font.all_caps = False
        st.font.size = st.font.size or Pt(taille)
        _seul(st)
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
    doc.save(str(cible))
    return cible


def refaire():
    """Réécrit les deux modèles livrés (après un changement de mise en page ci-dessus)."""
    return [fabriquer(livre(p), p) for p in ("cv", "lettre")]
