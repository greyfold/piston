"""Modèle de CV personnel : export, import, retour au modèle livré, et ce qu'en reprennent le Word et le PDF."""

import io

from docx import Document
from docx.shared import Cm, Pt, RGBColor
from fastapi.testclient import TestClient

from jobsearch import apercu, dossier, modeles


def _modele(police="Georgia", couleur="AA3300", marge=Cm(1.5), sans=()):
    """Un modèle Word comme le ferait la personne : le modèle livré, styles retouchés, un en-tête."""
    doc = Document(str(modeles.livre("cv")))
    titre = doc.styles["Title"]
    titre.font.name, titre.font.size, titre.font.color.rgb = police, Pt(24), RGBColor.from_string(couleur)
    doc.styles["Body Text"].font.size = Pt(11)
    s = doc.sections[0]
    s.top_margin = s.bottom_margin = s.left_margin = s.right_margin = marge
    s.header.paragraphs[0].text = "En-tête du modèle"
    for nom in sans:
        el = doc.styles[nom].element
        el.getparent().remove(el)
    tampon = io.BytesIO()
    doc.save(tampon)
    return tampon.getvalue()


def _web():
    from jobsearch.web import app as appmod
    return TestClient(appmod.app)


def test_sans_modele_personnel_le_modele_livre():
    assert modeles.chemin("cv") == modeles.livre("cv")
    assert not modeles.etat("cv")["personnel"]


def test_import_garde_le_modele_dans_les_donnees_et_le_cv_le_suit(tmp_path):
    from jobsearch import config
    assert modeles.importer("cv", _modele()) == []
    assert modeles.chemin("cv") == config.DATA / "modeles" / "CV.docx"
    assert modeles.chemin("lettre") == modeles.livre("lettre")            # la lettre garde le sien
    cible = tmp_path / "CV.docx"
    dossier.rendre_docx("# Prénom Nom\n## Poste\nTexte.\n- Une puce", cible, "cv")
    doc = Document(str(cible))
    assert doc.sections[0].header.paragraphs[0].text == "En-tête du modèle"
    assert [p.style.name for p in doc.paragraphs] == ["Title", "Heading 1", "Body Text", "Compact"]
    assert doc.core_properties.identifier == modeles.MARQUE_PERSONNEL


def test_le_pdf_reprend_police_couleur_et_marges_du_modele_personnel(tmp_path):
    cible = tmp_path / "CV.docx"
    dossier.rendre_docx("# Prénom Nom\nTexte.", cible, "cv")                # modèle livré : page de l'application
    assert apercu.css_du_modele(cible) == ""
    modeles.importer("cv", _modele(police='Georgia"}</style><script>'))
    dossier.rendre_docx("# Prénom Nom\nTexte.", cible, "cv")
    page = apercu.docx_en_html(cible)
    assert 'h1.titre { font-family: "Georgiastylescript", Roboto' in page   # rien ne sort de la règle CSS
    assert "color: #AA3300" in page and "font-size: 24pt" in page
    assert "body { " in page and "font-size: 11pt" in page
    assert "@page { margin: 15mm 15mm 15mm 15mm; }" in page
    assert page.count("<script") == 0


def test_styles_absents_remplaces_par_un_voisin(tmp_path):
    assert modeles.importer("cv", _modele(sans=("Compact",))) == ["Compact"]
    cible = tmp_path / "CV.docx"
    dossier.rendre_docx("- Une puce", cible, "cv")
    assert Document(str(cible)).paragraphs[0].style.name == "Body Text"


def test_fichier_refuse_sans_rien_changer():
    for contenu, raison in ((b"", "vide"), (b"pas un zip", ".docx"), (b"x" * (modeles.TAILLE_MAX + 1), "Mo")):
        try:
            modeles.importer("cv", contenu)
            raise AssertionError("accepté : %r" % contenu[:20])
        except modeles.ModeleInvalide as e:
            assert raison in str(e)
    assert modeles.chemin("cv") == modeles.livre("cv")


def test_retablir_le_modele_livre():
    modeles.importer("cv", _modele())
    assert modeles.retablir("cv") and modeles.chemin("cv") == modeles.livre("cv")
    assert not modeles.retablir("cv")


def test_export_montre_chaque_style_et_se_reimporte():
    r = _web().get("/reglages/modele-cv/exporter")
    assert r.status_code == 200 and 'filename="Modele-CV.docx"' in r.headers["content-disposition"]
    styles = {p.style.name for p in Document(io.BytesIO(r.content)).paragraphs}
    assert set(modeles.STYLES_ATTENDUS) <= styles
    assert modeles.importer("cv", r.content) == []


def test_page_import_et_retour_par_l_interface():
    web = _web()
    page = web.get("/reglages/modele-cv").text
    assert "<h1>Modèle de CV</h1>" in page and "livré" in page and "/reglages/modele-cv/retablir" not in page
    assert 'src="/reglages/modele-cv/apercu"' in page
    assert "Prénom Nom" in web.get("/reglages/modele-cv/apercu").text

    r = web.post("/reglages/modele-cv/importer", files={"fichier": ("x.docx", b"pas un word", "application/octet-stream")},
                 follow_redirects=False)
    assert r.status_code == 303 and "ok=0" in r.headers["location"]
    r = web.post("/reglages/modele-cv/importer", files={"fichier": ("Modele.docx", _modele(sans=("Compact",)),
                 "application/octet-stream")}, follow_redirects=False)
    assert "ok=1" in r.headers["location"] and modeles.etat("cv")["personnel"]
    page = web.get("/reglages/modele-cv").text
    assert "puce B" in page and "/reglages/modele-cv/retablir" in page and "« Compact »" in page

    r = web.post("/reglages/modele-cv/retablir", follow_redirects=False)
    assert r.status_code == 303 and modeles.chemin("cv") == modeles.livre("cv")
