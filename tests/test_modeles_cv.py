"""Les cinq modèles de CV : livrés, lisibles par les logiciels de tri, choisis dans « Personnalisation du CV »."""

import pytest
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from fastapi.testclient import TestClient

from jobsearch import apercu, dossier, modeles, profil

CV = """# Alex Exemple
## Product Manager
Rue de l'Exemple 1 | +41 79 000 00 00 | alex@example.com
## Profil
Chef de produit, dix ans de lancements.
## Expérience
### Chef de produit
**Exemple SA** | Ville | 01.2020 – 12.2024
- Lancé trois produits.
## Compétences
- **Produit :** roadmap, discovery
"""


@pytest.fixture
def profil_neuf(monkeypatch, tmp_path):
    monkeypatch.setenv("JOBSEARCH_PROFIL", str(tmp_path / "neuf" / "profil.yaml"))
    profil.oublier()
    yield
    profil.oublier()


def test_cinq_modeles_livres_et_refaits_a_l_identique(tmp_path):
    assert len(modeles.MODELES_CV) == 5 and modeles.DEFAUT_CV in modeles.MODELES_CV
    assert modeles.chemin("cv") == modeles.chemin("cv", "classique") == modeles.ICI / "CV.docx"
    assert modeles.chemin("cv", "inconnu") == modeles.chemin("cv")
    polices = set()
    for ident, m in modeles.MODELES_CV.items():
        assert m["nom"] and m["description"] and m["web"]["google"]
        livre = Document(str(modeles.chemin("cv", ident)))
        assert set(modeles.STYLES_ATTENDUS) <= {st.name for st in livre.styles}
        assert not livre.paragraphs and not livre.tables and not livre.core_properties.author
        assert livre.core_properties.category == "cv:" + ident
        assert round(livre.sections[0].page_width.cm, 1) == 21.0 and len(livre.sections) == 1
        assert livre.styles["Body Text"].font.name == m["police"]
        assert 9.5 <= livre.styles["Body Text"].font.size.pt <= 11          # lisible, sans tricher sur la taille
        neuf = Document(str(modeles.fabriquer(tmp_path / ("%s.docx" % ident), "cv", ident)))
        assert neuf.styles.element.xml == livre.styles.element.xml
        polices.add(m["police"])
    assert len(polices) >= 4                                               # des modèles vraiment différents


@pytest.mark.parametrize("ident", list(modeles.MODELES_CV))
def test_cv_rendu_lisible_par_les_logiciels_de_tri(tmp_path, ident):
    cible = tmp_path / "cv.docx"
    dossier.rendre_docx(CV, cible, "cv", modele=ident)
    doc = Document(str(cible))
    # Une colonne de texte : ni tableau, ni zone de texte, ni image, ni en-tête ou pied de page rempli.
    assert not doc.tables and not doc.inline_shapes
    xml = doc.element.body.xml
    assert "w:txbxContent" not in xml and "w:drawing" not in xml and "w:num=" not in xml
    assert not any(p.text for s in doc.sections for p in s.header.paragraphs + s.footer.paragraphs)
    styles = [(p.style.name, p.text) for p in doc.paragraphs]
    assert styles[:4] == [("Title", "Alex Exemple"), ("Heading 1", "Product Manager"),
                          ("Body Text", "Rue de l'Exemple 1 | +41 79 000 00 00 | alex@example.com"),
                          ("Heading 1", "Profil")]
    poste = doc.paragraphs[1]
    assert all(r.font.all_caps is False and r.font.small_caps is False for r in poste.runs)
    centre = modeles.MODELES_CV[ident]["centre"]
    assert all((p.alignment == WD_ALIGN_PARAGRAPH.CENTER) == centre for p in doc.paragraphs[:3])
    assert doc.paragraphs[3].alignment is None                              # les sections restent à gauche
    h = apercu.docx_en_html(cible, "fr")
    assert modeles.MODELES_CV[ident]["web"]["google"].split(":")[0] in h
    assert "<table" not in h and "column" not in h and "Alex Exemple" in h


def test_le_cv_suit_le_modele_choisi(profil_neuf, tmp_path):
    assert profil.modele_cv() == "classique" and dossier.modele_word("cv") == modeles.chemin("cv")
    profil.poser_modele_cv("executif")
    assert profil.modele_cv() == "executif" and profil.charger()["cv"]["modele"] == "executif"
    assert dossier.modele_word("cv") == modeles.chemin("cv", "executif")
    assert dossier.modele_word("lettre") == modeles.chemin("lettre")      # la lettre garde le sien
    dossier.rendre_docx(CV, tmp_path / "cv.docx", "cv")
    assert apercu.modele_du_docx(tmp_path / "cv.docx") == "executif"
    profil.poser_modele_cv("classique")
    assert "cv" not in profil.charger()                                    # la valeur par défaut n'est pas écrite
    with pytest.raises(profil.ProfilInvalide):
        profil.poser_modele_cv("deux-colonnes")


def test_exemple_sans_rien_de_personnel():
    texte = modeles.exemple_cv()
    assert texte.startswith("# Prénom Nom\n## ") and "Adresse | Téléphone" in texte
    assert "# Alex Exemple" in modeles.exemple_cv({"prenom": "Alex", "nom": "Exemple"})


def test_page_personnalisation_du_cv(profil_neuf, reg, monkeypatch):
    from jobsearch.web import app as appmod
    monkeypatch.setattr(appmod, "_reg", lambda: type(reg)(reg.chemin))
    web = TestClient(appmod.app)
    assert 'href="/reglages/cv"' in web.get("/reglages").text
    page = web.get("/reglages/cv").text
    for m in modeles.MODELES_CV.values():
        assert m["nom"] in page
    assert 'value="classique" data-apercu="/reglages/cv/apercu/classique" data-nom="Classique" checked' in page
    assert 'src="/reglages/cv/apercu/classique"' in page
    r = web.post("/reglages/cv", data={"modele": "moderne"}, follow_redirects=False)
    assert r.status_code == 303 and "ok=1" in r.headers["location"] and profil.modele_cv() == "moderne"
    assert 'value="moderne" data-apercu="/reglages/cv/apercu/moderne" data-nom="Moderne" checked' in web.get("/reglages/cv").text
    assert "ok=0" in web.post("/reglages/cv", data={"modele": "fantaisie"}, follow_redirects=False).headers["location"]
    assert profil.modele_cv() == "moderne"
    apercu_ = web.get("/reglages/cv/apercu/compact")
    assert apercu_.status_code == 200 and 'class="feuille"' in apercu_.text and "Arimo" in apercu_.text
    assert web.get("/reglages/cv/apercu/inconnu").status_code == 404
