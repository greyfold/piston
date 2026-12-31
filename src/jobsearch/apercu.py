"""Aperçu des documents d'un dossier dans le tableau de bord.

Un PDF s'affiche une page à la fois, rendue en image (pdfium) : rien ne défile dans l'aperçu, des boutons
passent d'une page à l'autre. Un Word est converti en HTML
(mammoth) avec les styles des modèles livrés (Title, Body Text, Compact) et
présenté comme une page A4 à la typographie du modèle de CV choisi (`modeles.MODELES_CV`, ou les styles
d'un modèle personnel importé : `feuille_personnelle`) :
c'est un aperçu fidèle au contenu et à la structure, pas au pixel près. Le PDF est
imprimé par le Chrome de la machine virtuelle à partir de ce même HTML.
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
<link href="https://fonts.googleapis.com/css2?family={google}&display=swap" rel="stylesheet">
<style>
  :root {{ color-scheme: light; }}
  html {{ background: #e9ecea; }}
  body {{ margin: 0; padding: 24px 12px; }}
  .feuille {{ box-sizing: border-box; background: #fff; max-width: 210mm; min-height: 297mm; margin: 0 auto;
             padding: 18mm 20mm; box-shadow: 0 2px 10px rgba(0,0,0,.12); overflow-wrap: anywhere; }}
  h1, h2, h3 {{ font-weight: 700; line-height: 1.25; }}
  h1.titre {{ margin: 0 0 2mm; padding: 0; border: 0; text-transform: none; font-variant: normal; letter-spacing: 0; }}
  h1.titre + h1 {{ font-size: 1.05em; margin: 0 0 1.5mm; padding: 0; border: 0; text-transform: none; font-variant: normal; letter-spacing: 0; }}
  h2 {{ font-size: 1.05em; margin: 4mm 0 1.5mm; }}
  h3 {{ margin: 3mm 0 1mm; color: #4D5B63; }}
  p {{ margin: 0 0 2mm; }}
  ul {{ margin: 0 0 2mm; padding-left: 5mm; }}
  li {{ margin: 0 0 .8mm; }}
  table {{ border-collapse: collapse; }} td {{ vertical-align: top; padding: 0 3mm 1mm 0; }}
  img {{ max-width: 35mm; height: auto; }}
  h1.titre img {{ float: right; width: 30mm; max-width: none; margin: 0 0 3mm 6mm; }}   /* la photo, si elle y est */
  h1.titre ~ h1:not(h1.titre + h1) {{ clear: both; }}
{modele}
  @media (max-width: 600px) {{ body {{ padding: 0; }} .feuille {{ padding: 8mm 6mm; min-height: auto; box-shadow: none; }} }}
  @media print {{ html {{ background: #fff; }} body {{ padding: 0; }}
    .feuille {{ max-width: none; min-height: auto; box-shadow: none; padding: 0; }}
    h1, h2, h3 {{ break-after: avoid; }} li, p {{ break-inside: avoid; }} }}
</style></head>
<body><main class="feuille">{contenu}</main></body></html>"""


def feuille_modele(ident):
    """Les règles propres au modèle de CV `ident` (police, couleurs, titres de section, marges de page) ;
    toujours une seule colonne de texte, lisible par les logiciels de tri."""
    from . import modeles
    m = modeles.MODELES_CV[modeles.modele_cv(ident)]
    w = m["web"]
    r = ["  body {{ font: {corps} {pile}; color: {encre}; }}".format(**w),
         "  h1, h2, h3, a {{ color: {titres}; }}".format(**w),
         "  h1.titre {{ font-size: {titre}; }}".format(**w),
         "  h1 {{ font-size: {h1}; margin: 6mm 0 2mm; padding-bottom: 1mm; border-bottom: {filet}; }}".format(**w),
         "  h2 {{ color: {poste}; }}".format(**w),
         "  @page {{ size: A4; margin: {page}; }}  /* sur chaque page : une marge sur la feuille n'en mettait qu'en haut de la 1re */".format(**w)]
    if m["majuscules"]:
        r.append("  h1 { text-transform: uppercase; letter-spacing: .04em; }")
    if m["petites_capitales"]:
        r.append("  h1 { font-variant: small-caps; letter-spacing: .03em; }")
    if m["centre"]:
        r.append("  h1.titre, h1.titre + h1, h1.titre + h1 + p { text-align: center; }")
        r.append("  h1.titre img { float: none; display: block; margin: 0 auto 3mm; } h1.titre img + br { display: none; }")
    if m.get("serre"):                                           # compact : espacements resserrés
        r.append("  h1 { margin: 4mm 0 1.5mm; } h2 { margin: 2.5mm 0 1mm; } p { margin: 0 0 1.2mm; } li { margin: 0 0 .4mm; }")
    return "\n".join(r)


def modele_du_docx(chemin):
    """Le modèle de CV d'un Word rendu par l'application (propriété « catégorie » du modèle livré) ;
    le modèle par défaut pour une lettre ou un Word plus ancien."""
    from docx import Document
    from . import modeles
    categorie = Document(str(chemin)).core_properties.category or ""
    if categorie == "cv:" + modeles.PERSONNEL:          # ses styles sont dans le Word lui-même
        return modeles.PERSONNEL
    return modeles.modele_cv(categorie.partition(":")[2] if categorie.startswith("cv:") else None)


def docx_en_html(chemin, langue="fr", modele=None):
    import mammoth
    from . import modeles
    with open(chemin, "rb") as fh:
        r = mammoth.convert_to_html(fh, style_map=CORRESPONDANCE_STYLES)
    contenu = r.value
    contenu = re.sub(r"<li>\s*[•·]\s*", "<li>", contenu)        # puces écrites en toutes lettres
    # Paragraphes « • … » sans style de liste : une vraie liste.
    contenu = re.sub(r"(?:<p>\s*[•·]\s*.*?</p>)+", lambda m: "<ul>" + re.sub(
        r"<p>\s*[•·]\s*(.*?)</p>", r"<li>\1</li>", m.group(0)) + "</ul>", contenu)
    contenu = contenu.replace("</ul><ul>", "")                       # paragraphes consécutifs
    m = modele_du_docx(chemin) if modele in (None, modeles.PERSONNEL) else modeles.modele_cv(modele)
    if m == modeles.PERSONNEL:
        google, feuille = feuille_personnelle(chemin)
    else:
        google, feuille = modeles.MODELES_CV[m]["web"]["google"], feuille_modele(m)
    return PAGE.format(langue=html.escape(langue or "fr"), titre=html.escape(Path(chemin).stem), contenu=contenu,
                       google=google, modele=feuille)


# --- Éditeur : la pièce à modifier à la main, sur la même page que l'aperçu du Word -----------------------

# Ce que l'éditeur ajoute à la page : la feuille entière s'écrit, comme dans un traitement de texte, sans cadre de
# focus (le curseur suffit) ; comme dans le Word, une ligne qui continue le paragraphe d'avant (en-tête du CV, bloc
# d'adresse de la lettre) le suit sans espace.
STYLE_EDITION = """
  main[contenteditable] { outline: none; caret-color: #2f4a3a; cursor: text; }
  p:has(+ p[data-suite]) { margin-bottom: 0; }"""

# Le Markdown de la pièce (retouches.blocs) en balises de l'aperçu du Word (CORRESPONDANCE_STYLES) : le nom en
# titre, les sections en h1 (la première, juste sous le nom, est le poste), les postes en h2.
BALISES_EDITION = {"h1": ("h1", ' class="titre"'), "h2": ("h1", ""), "h3": ("h2", ""), "p": ("p", ""), "li": ("li", "")}


def page_edition(blocs, chemin_docx=None, langue="fr", titre=""):
    """La page de l'éditeur : la feuille entière est éditable ; chaque paragraphe garde sa ligne d'origine
    (`data-source`), pour que l'éditeur rende telles quelles celles qu'on n'a pas touchées. Typographie du modèle
    du Word."""
    from . import modeles
    morceaux, dans_liste = [], False
    for b in blocs:
        if b["type"] == "li" and not dans_liste:
            morceaux.append("<ul>")
        elif b["type"] != "li" and dans_liste:
            morceaux.append("</ul>")
        dans_liste = b["type"] == "li"
        balise, classe = BALISES_EDITION[b["type"]]
        texte = "".join("<strong>%s</strong>" % html.escape(t) if gras else html.escape(t) for t, gras in b["morceaux"])
        morceaux.append('<%s%s data-type="%s" data-source="%s"%s%s>%s</%s>'
                        % (balise, classe, b["type"], html.escape(b["source"]), ' data-espace="1"' if b["espace"] else "",
                           ' data-suite="1"' if b.get("suite") else "", texte, balise))
    if dans_liste:
        morceaux.append("</ul>")
    m = modele_du_docx(chemin_docx) if chemin_docx and Path(chemin_docx).exists() else modeles.modele_cv(None)
    if m == modeles.PERSONNEL:
        google, feuille = feuille_personnelle(chemin_docx)
    else:
        google, feuille = modeles.MODELES_CV[m]["web"]["google"], feuille_modele(m)
    page = PAGE.format(langue=html.escape(langue or "fr"), titre=html.escape(titre), contenu="\n".join(morceaux),
                       google=google, modele=feuille + STYLE_EDITION)
    return page.replace('<main class="feuille">', '<main class="feuille" contenteditable="true" spellcheck="true" '
                        'role="textbox" aria-multiline="true" aria-label="%s">' % html.escape(titre), 1)


# --- Modèle personnel : la page imprimée reprend les styles du Word ---------------------------------------

# L'équivalent métrique libre d'une police courante (Chrome de la VM ne les a pas) ; une autre police garde
# Roboto en repli.
EQUIVALENTS = {"calibri": "Carlito", "cambria": "Caladea", "georgia": "Gelasio", "arial": "Arimo",
               "helvetica": "Arimo", "times new roman": "Tinos", "courier new": "Cousine"}
GOOGLE_DEFAUT = "Roboto:wght@400;500;700"


def _herite(style, lire):
    """Une propriété du style, ou de ceux dont il hérite (style de base, puis Normal)."""
    vus = set()
    while style is not None and style.style_id not in vus:
        vus.add(style.style_id)
        valeur = lire(style)
        if valeur is not None:
            return valeur
        style = style.base_style
    return None


def _couleur(style):
    """La couleur explicite (RVB) de la police du style ; None pour une couleur de thème ou automatique."""
    from docx.enum.dml import MSO_COLOR_TYPE
    try:
        rgb = style.font.color.rgb if style.font.color.type == MSO_COLOR_TYPE.RGB else None
    except (ValueError, AttributeError):
        return None
    rgb = str(rgb) if rgb is not None else ""          # RGBColor est un tuple : le formater tel quel échoue
    return "#" + rgb if re.fullmatch(r"[0-9A-Fa-f]{6}", rgb) else None


def _filet(style):
    """Le filet sous un titre de section (bordure basse du paragraphe), en CSS ; None s'il n'y en a pas."""
    from docx.oxml.ns import qn
    bas = style.element.find("%s/%s/%s" % (qn("w:pPr"), qn("w:pBdr"), qn("w:bottom")))
    if bas is None or bas.get(qn("w:val")) in (None, "nil", "none"):
        return None
    couleur = bas.get(qn("w:color")) or ""
    epaisseur = max(0.5, int(bas.get(qn("w:sz")) or 4) / 8 * 1.333)   # huitièmes de point, en pixels
    return "%.1fpx solid %s" % (epaisseur, "#" + couleur if re.fullmatch(r"[0-9A-Fa-f]{6}", couleur) else "currentColor")


def feuille_personnelle(chemin):
    """(famille Google Fonts, règles CSS) d'un Word fait sur un modèle personnel : police, tailles, couleurs,
    capitales, filet des sections, nom centré, marges. Rien n'y entre tel quel du fichier : la police est filtrée,
    les couleurs et les tailles sont relues comme nombres."""
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    doc = Document(str(chemin))
    styles = {st.name: st for st in doc.styles}
    corps = styles.get("Body Text") or styles.get("Normal")
    nom = re.sub(r"[^\w \-]", "", _herite(corps, lambda st: st.font.name) or "").strip()[:60] if corps else ""
    equivalent = EQUIVALENTS.get(nom.lower())
    google = "%s:wght@400;700" % equivalent.replace(" ", "+") if equivalent else GOOGLE_DEFAUT
    pile = ", ".join(['"%s"' % x for x in (nom, equivalent) if x] + ["Roboto", "sans-serif"])
    taille = _herite(corps, lambda st: st.font.size) if corps else None
    r = ["  body { font: %gpt/1.45 %s; color: %s; }" % (round(taille.pt, 1) if taille else 10.5, pile,
                                                        (_herite(corps, _couleur) if corps else None) or "#2b2f33")]
    for nom_style, selecteur in (("Title", "h1.titre"), ("Heading 1", "h1"), ("Heading 2", "h2")):
        st = styles.get(nom_style)
        if st is None:
            continue
        decl = []
        t, c = _herite(st, lambda x: x.font.size), _herite(st, _couleur)
        if t:
            decl.append("font-size: %gpt" % round(t.pt, 1))
        if c:
            decl.append("color: %s" % c)
        if selecteur == "h1":
            decl.append("margin: 6mm 0 2mm; padding-bottom: 1mm; border-bottom: %s" % (_filet(st) or "none"))
            if _herite(st, lambda x: x.font.all_caps):
                decl.append("text-transform: uppercase; letter-spacing: .04em")
            if _herite(st, lambda x: x.font.small_caps):
                decl.append("font-variant: small-caps; letter-spacing: .03em")
        if decl:
            r.append("  %s { %s; }" % (selecteur, "; ".join(decl)))
    titre = styles.get("Title")
    if titre is not None and titre.paragraph_format.alignment == WD_ALIGN_PARAGRAPH.CENTER:
        r.append("  h1.titre, h1.titre + h1, h1.titre + h1 + p { text-align: center; }")
        r.append("  h1.titre img { float: none; display: block; margin: 0 auto 3mm; } h1.titre img + br { display: none; }")
    s = doc.sections[0]
    marges = (s.top_margin, s.right_margin, s.bottom_margin, s.left_margin)
    page = " ".join("%gmm" % round(m.mm, 1) for m in marges) if all(m is not None for m in marges) else "16mm 18mm"
    r.append("  @page { size: A4; margin: %s; }" % page)
    return google, "\n".join(r)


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


def texte_pdf(chemin):
    """Le texte de chaque page d'un PDF, ligne par ligne, avec sa place en fractions de la page : [[(gauche, haut,
    largeur, hauteur, texte)]]. Sert de calque sélectionnable sur l'image de la page (_dossier.html), pour
    commenter un passage ; vide pour une page sans texte."""
    return _texte_pdf(str(chemin), Path(chemin).stat().st_mtime_ns)


@lru_cache(maxsize=16)
def _texte_pdf(chemin, _version):
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(chemin)
    try:
        return tuple(_lignes_page(pdf[i]) for i in range(len(pdf)))
    finally:
        pdf.close()


def _lignes_page(page):
    """Les caractères de la page regroupés en lignes : même hauteur (ils se recouvrent verticalement) et à la
    suite l'un de l'autre (une ligature recule un peu, une colonne voisine est loin)."""
    largeur, hauteur = page.get_size()
    tp = page.get_textpage()
    try:
        n = tp.count_chars()
        texte = tp.get_text_range(0, n) if n else ""
        lignes, cur = [], None
        for i in range(min(n, len(texte))):
            ch = texte[i]
            if ch in "\r\n":
                cur = None
                continue
            if ch in "\x02\ufffe":                  # trait d'union de fin de ligne
                ch = "-"
            g, b, d, h = tp.get_charbox(i, loose=True)
            haut = h - b
            if d <= g or haut <= 0:
                if cur and ch == " ":
                    cur[4] += " "
                continue
            recouvre = min(cur[3], h) - max(cur[1], b) if cur else 0
            if cur and recouvre > .5 * min(haut, cur[3] - cur[1]) and g > cur[0] and -haut <= g - cur[2] < .9 * haut:
                cur[1], cur[2], cur[3] = min(cur[1], b), max(cur[2], d), max(cur[3], h)
                cur[4] += ch
            else:
                cur = [g, b, d, h, ch]
                lignes.append(cur)
        return tuple((round(g / largeur, 4), round(1 - h / hauteur, 4), round((d - g) / largeur, 4),
                      round((h - b) / hauteur, 4), t.rstrip())
                     for g, b, d, h, t in lignes if t.strip())
    finally:
        tp.close()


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
