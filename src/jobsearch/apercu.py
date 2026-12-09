"""Aperçu des documents d'un dossier dans le tableau de bord.

Un PDF s'affiche une page à la fois, rendue en image (pdfium) : rien ne défile dans l'aperçu, des boutons
passent d'une page à l'autre. Un Word est converti en HTML
(mammoth) avec les styles des modèles livrés (Title, Body Text, Compact) et
présenté comme une page A4 aux couleurs sobres de l'application : c'est un aperçu
fidèle au contenu et à la structure, pas au pixel près. Le PDF est imprimé par le
Chrome de la machine virtuelle à partir de ce même HTML. Un Word fait sur un modèle personnel
(Réglages › Modèle de CV) y garde sa police, ses tailles, ses couleurs et ses marges (`css_du_modele`).
"""

import html
import re
import struct
import zlib
from functools import lru_cache
from pathlib import Path

CORRESPONDANCE_STYLES = """
p[style-name='Title'] => h1.titre:fresh
p[style-name='Subtitle'] => p.sous-titre:fresh
p[style-name='Body Text'] => p:fresh
p[style-name='First Paragraph'] => p:fresh
p[style-name='Compact'] => ul > li:fresh
"""

PAGE = """<!doctype html>
<html lang="{langue}">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{titre}</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Roboto:wght@400;500;700&display=swap" rel="stylesheet">
<style>
  :root {{ color-scheme: light; }}
  html {{ background: #e9ecea; }}
  body {{ margin: 0; padding: 24px 12px; font: 10.5pt/1.45 Roboto, -apple-system, sans-serif; color: #2b2f33; }}
  .feuille {{ box-sizing: border-box; background: #fff; max-width: 210mm; min-height: 297mm; margin: 0 auto;
             padding: 18mm 20mm; box-shadow: 0 2px 10px rgba(0,0,0,.12); overflow-wrap: anywhere; }}
  h1, h2, h3 {{ color: #2D3355; font-weight: 700; line-height: 1.25; }}
  h1.titre {{ font-size: 20pt; margin: 0 0 2mm; }}
  h1 {{ font-size: 12.5pt; margin: 6mm 0 2mm; padding-bottom: 1mm; border-bottom: 1px solid #d8dce4; }}
  h2 {{ font-size: 11pt; margin: 4mm 0 1.5mm; }}
  h3 {{ font-size: 10.5pt; margin: 3mm 0 1mm; color: #4D5B63; }}
  p {{ margin: 0 0 2mm; }}
  ul {{ margin: 0 0 2mm; padding-left: 5mm; }}
  li {{ margin: 0 0 .8mm; }}
  a {{ color: #2D3355; }}
  table {{ border-collapse: collapse; }} td {{ vertical-align: top; padding: 0 3mm 1mm 0; }}
  img {{ max-width: 35mm; height: auto; }}
  @media (max-width: 600px) {{ body {{ padding: 0; }} .feuille {{ padding: 8mm 6mm; min-height: auto; box-shadow: none; }} }}
  @page {{ size: A4; margin: 16mm 18mm; }}  /* sur chaque page : une marge sur la feuille n'en mettait qu'en haut de la 1re */
  @media print {{ html {{ background: #fff; }} body {{ padding: 0; }}
    .feuille {{ max-width: none; min-height: auto; box-shadow: none; padding: 0; }}
    h1, h2, h3 {{ break-after: avoid; }} li, p {{ break-inside: avoid; }} }}{supplement}
</style></head>
<body><main class="feuille">{contenu}</main></body></html>"""


def docx_en_html(chemin, langue="fr"):
    import mammoth
    with open(chemin, "rb") as fh:
        r = mammoth.convert_to_html(fh, style_map=CORRESPONDANCE_STYLES)
    contenu = r.value
    contenu = re.sub(r"<li>\s*[•·]\s*", "<li>", contenu)        # puces écrites en toutes lettres
    # Paragraphes « • … » sans style de liste : une vraie liste.
    contenu = re.sub(r"(?:<p>\s*[•·]\s*.*?</p>)+", lambda m: "<ul>" + re.sub(
        r"<p>\s*[•·]\s*(.*?)</p>", r"<li>\1</li>", m.group(0)) + "</ul>", contenu)
    contenu = contenu.replace("</ul><ul>", "")                       # paragraphes consécutifs
    return PAGE.format(langue=html.escape(langue or "fr"), titre=html.escape(Path(chemin).stem), contenu=contenu,
                       supplement=css_du_modele(chemin))


# --- Mise en page d'un modèle personnel ------------------------------------------------------------------
# Un Word fait sur un modèle personnel (Réglages › Modèle de CV) garde dans l'aperçu et le PDF la police, les
# tailles, les couleurs et les marges de ses styles ; le reste (puces, espacements) suit la page ci-dessus.

STYLES_CSS = (("Body Text", "body"), ("Title", "h1.titre"), ("Heading 1", "h1"), ("Heading 2", "h2"))


def _propriete(style, lire):
    """Une propriété de police du style, ou de ceux dont il hérite (style de base, puis Normal)."""
    vus = set()
    while style is not None and style.style_id not in vus:
        vus.add(style.style_id)
        valeur = lire(style.font)
        if valeur is not None:
            return valeur
        style = style.base_style
    return None


def _police_css(nom):
    nom = re.sub(r"[^\w \-]", "", nom or "").strip()[:60]           # rien qui sorte de la règle CSS
    return '"%s", Roboto, -apple-system, sans-serif' % nom if nom else None


def _couleur(font):
    """La couleur explicite (RVB) d'une police ; None pour une couleur de thème ou automatique."""
    from docx.enum.dml import MSO_COLOR_TYPE
    try:
        rgb = font.color.rgb if font.color.type == MSO_COLOR_TYPE.RGB else None
    except (ValueError, AttributeError):
        return None
    return str(rgb) if rgb is not None and re.fullmatch(r"[0-9A-Fa-f]{6}", str(rgb)) else None


def css_du_modele(chemin):
    """Les règles CSS tirées des styles d'un Word fait sur un modèle personnel ; vide pour les autres."""
    from docx import Document
    from .modeles import MARQUE_PERSONNEL
    try:
        doc = Document(str(chemin))
        if doc.core_properties.identifier != MARQUE_PERSONNEL:
            return ""
        styles = {st.name: st for st in doc.styles}
        regles = []
        for nom, selecteur in STYLES_CSS:
            st = styles.get(nom) or (styles.get("Normal") if nom == "Body Text" else None)
            if st is None:
                continue
            decl = []
            police = _police_css(_propriete(st, lambda f: f.name))
            taille = _propriete(st, lambda f: f.size)
            couleur = _propriete(st, _couleur)
            gras = _propriete(st, lambda f: f.bold)
            if police:
                decl.append("font-family: %s" % police)
            if taille:
                decl.append("font-size: %gpt" % round(taille.pt, 1))
            if couleur:
                decl.append("color: #%s" % couleur)
            if gras is not None and selecteur != "body":
                decl.append("font-weight: %d" % (700 if gras else 400))
            if decl:
                regles.append("%s { %s; }" % (selecteur, "; ".join(decl)))
        s = doc.sections[0]
        marges = (s.top_margin, s.right_margin, s.bottom_margin, s.left_margin)
        if all(m is not None for m in marges):
            mm = " ".join("%gmm" % round(m.mm, 1) for m in marges)
            regles.append("@page { margin: %s; }" % mm)
            regles.append("@media screen and (min-width: 601px) { .feuille { padding: %s; } }" % mm)
        return "".join("\n  " + r for r in regles)
    except Exception:                       # un modèle illisible garde la mise en page de l'application
        return ""


def en_pdf_chrome(docx, langue="fr"):
    """PDF A4 à partir du Word, imprimé par le Chrome de la machine virtuelle via la conversion
    HTML. Mise en page de l'aperçu : une colonne, couleurs sobres."""
    from .travailleur import client as travailleur
    docx = Path(docx)
    pdf = docx.with_suffix(".pdf")
    pdf.write_bytes(travailleur.Distant.depuis_reglages().pdf(docx_en_html(docx, langue)))
    return pdf if pdf.exists() and pdf.stat().st_size else None


def en_pdf(docx, langue="fr"):
    """PDF à côté du Word, par le Chrome de la machine virtuelle ; None si elle ne répond pas
    (le Word reste, le PDF se refait au prochain rendu)."""
    try:
        return en_pdf_chrome(docx, langue)
    except Exception:
        return None


# --- Pages d'un PDF, en images -------------------------------------------------------------------------

LARGEUR_PAGE = 1600     # en pixels : nette sur un écran Retina à la largeur du volet de détail


def pages_pdf(chemin):
    """Les pages d'un PDF, chacune par sa taille en points (largeur, hauteur)."""
    return _pages(str(chemin), Path(chemin).stat().st_mtime_ns)


def page_png(chemin, n):
    """La page `n` (à partir de 0) d'un PDF, en PNG ; None si elle n'existe pas."""
    return _page_png(str(chemin), Path(chemin).stat().st_mtime_ns, n)


@lru_cache(maxsize=32)
def _pages(chemin, _version):
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(chemin)
    try:
        return tuple(tuple(round(x) for x in pdf[i].get_size()) for i in range(len(pdf)))
    finally:
        pdf.close()


@lru_cache(maxsize=16)
def _page_png(chemin, _version, n):
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(chemin)
    try:
        if not 0 <= n < len(pdf):
            return None
        page = pdf[n]
        image = page.render(scale=LARGEUR_PAGE / page.get_size()[0], rev_byteorder=True)   # RVB, fond blanc
        return _png(image.width, image.height, image.stride, image.n_channels, bytes(image.buffer))
    finally:
        pdf.close()


def _png(largeur, hauteur, pas, canaux, pixels):
    """Encode des pixels RVB (ou RVBA) en PNG, sans bibliothèque d'images."""
    def bloc(genre, donnees):
        return (struct.pack(">I", len(donnees)) + genre + donnees
                + struct.pack(">I", zlib.crc32(genre + donnees) & 0xFFFFFFFF))
    utile = largeur * canaux
    lignes = b"".join(b"\x00" + pixels[y * pas:y * pas + utile] for y in range(hauteur))
    entete = struct.pack(">IIBBBBB", largeur, hauteur, 8, 6 if canaux == 4 else 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + bloc(b"IHDR", entete) + bloc(b"IDAT", zlib.compress(lignes, 6))
            + bloc(b"IEND", b""))
