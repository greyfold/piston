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


def _png(largeur=30, hauteur=40):
    return apercu._png(largeur, hauteur, largeur * 3, 3, bytes([180, 190, 200]) * largeur * hauteur)


@pytest.mark.parametrize("ident", list(modeles.MODELES_CV))
def test_photo_a_cote_du_nom_le_texte_reste_lisible(tmp_path, ident):
    (tmp_path / "photo.png").write_bytes(_png())
    cible = tmp_path / "cv.docx"
    dossier.rendre_docx(CV, cible, "cv", modele=ident, photo=tmp_path / "photo.png")
    doc = Document(str(cible))
    xml = doc.element.body.xml
    assert xml.count("<pic:pic") == 1 and not doc.tables and "w:txbxContent" not in xml
    centre = modeles.MODELES_CV[ident]["centre"]
    # Flottante à droite de l'en-tête, ou au-dessus du nom centré ; les sections commencent sous elle.
    assert ("<wp:anchor" in xml) != centre and ('w:clear="all"' in xml) != centre
    assert [(p.style.name, p.text.strip()) for p in doc.paragraphs[:2]] == [("Title", "Alex Exemple"),
                                                                           ("Heading 1", "Product Manager")]
    h = apercu.docx_en_html(cible, "fr")
    assert '<h1 class="titre"><img src="data:image/png;base64,' in h and "Alex Exemple" in h


def test_photo_du_profil_deposee_affichee_puis_retiree(profil_neuf, tmp_path):
    cible = tmp_path / "cv.docx"
    assert profil.fichier_photo_cv() is None and profil.photo_cv() is None
    for mauvais in (b"GIF89a....", b"\xff\xd8\xff" + b"x" * 20, b"\x89PNG\r\n\x1a\n" + b"x" * profil.PHOTO_MAX):
        with pytest.raises(profil.ProfilInvalide):
            profil.poser_photo_cv(mauvais)
    assert profil.fichier_photo_cv() is None and "cv" not in profil.charger()
    profil.poser_photo_cv(_png())
    assert profil.photo_cv() == profil.fichier_photo_cv() and profil.fichier_photo_cv().name == "photo-cv.png"
    assert profil.charger()["cv"]["photo"] is True
    dossier.rendre_docx(CV, cible, "cv")                                  # la photo du profil
    assert "<pic:pic" in Document(str(cible)).element.body.xml
    dossier.rendre_docx(CV, cible, "cv", photo=False)
    assert "<pic:pic" not in Document(str(cible)).element.body.xml
    dossier.rendre_docx("Madame, Monsieur,\n\nTexte.", cible, "lettre")  # jamais sur la lettre
    assert "<pic:pic" not in Document(str(cible)).element.body.xml
    profil.poser_photo_cv_affichee(False)
    assert profil.photo_cv() is None and profil.fichier_photo_cv() is not None and "cv" not in profil.charger()
    dossier.rendre_docx(CV, cible, "cv")
    assert "<pic:pic" not in Document(str(cible)).element.body.xml
    profil.retirer_photo_cv()
    assert profil.fichier_photo_cv() is None


def test_page_photo_du_cv(profil_neuf, reg, monkeypatch):
    from jobsearch.web import app as appmod
    monkeypatch.setattr(appmod, "_reg", lambda: type(reg)(reg.chemin))
    web = TestClient(appmod.app)
    page = web.get("/reglages/cv").text
    assert "Ajouter une photo" in page and 'action="/reglages/cv/photo"' in page and 'class="photo-cv"' not in page
    assert web.get("/reglages/cv/photo").status_code == 404
    r = web.post("/reglages/cv/photo", files={"fichier": ("photo.gif", b"GIF89a", "image/gif")}, follow_redirects=False)
    assert "ok=0" in r.headers["location"] and profil.fichier_photo_cv() is None
    r = web.post("/reglages/cv/photo", files={"fichier": ("moi.png", _png(), "image/png")}, follow_redirects=False)
    assert r.status_code == 303 and "ok=1" in r.headers["location"] and profil.photo_cv()
    page = web.get("/reglages/cv").text
    assert 'class="photo-cv"' in page and 'aria-checked="true"' in page and "confirmer-retirer-photo" in page
    assert web.get("/reglages/cv/photo").content == _png()
    assert "data:image/png;base64," in web.get("/reglages/cv/apercu/classique").text
    web.post("/reglages/cv/photo/affichee", data={"actif": "0"})
    assert profil.photo_cv() is None and 'aria-checked="false"' in web.get("/reglages/cv").text
    assert "data:image/png" not in web.get("/reglages/cv/apercu/classique").text
    web.post("/reglages/cv/photo/retirer")
    assert profil.fichier_photo_cv() is None and "Ajouter une photo" in web.get("/reglages/cv").text
    web.post("/reglages/cv/photo/affichee", data={"actif": "1"})                 # sans photo, rien à afficher
    assert not profil.photo_cv_affichee()
