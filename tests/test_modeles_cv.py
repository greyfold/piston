"""Les cinq modèles de CV : livrés, lisibles par les logiciels de tri, choisis dans « Personnalisation du CV »."""

from urllib.parse import unquote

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
        assert 7.5 <= livre.styles["Body Text"].font.size.pt <= 9           # lisible, sans tricher sur la taille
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
    # 10.12 : un autre modèle remet en page les dossiers pas encore envoyés ; le même modèle, rien.
    lances = []
    monkeypatch.setattr(dossier, "remettre_en_page_en_tache", lambda r: lances.append(1) or 3)
    r = web.post("/reglages/cv", data={"modele": "moderne"}, follow_redirects=False)
    assert not lances and "prochains" not in unquote(r.headers["location"])
    r = web.post("/reglages/cv", data={"modele": "compact"}, follow_redirects=False)
    assert lances == [1] and "tes 3 dossiers pas encore envoyés, remis en page sans toucher au texte" in unquote(
        r.headers["location"])
    monkeypatch.setattr(dossier, "remettre_en_page_en_tache", lambda r: 0)
    r = web.post("/reglages/cv", data={"modele": "moderne"}, follow_redirects=False)
    assert unquote(r.headers["location"]).endswith("il s'applique aux prochains CV.&ok=1")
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


# --- Modèle personnel : exporté vers Word, retouché, importé ----------------------------------------------


def _word(base="moderne", police="Georgia", couleur="AA3300", marge_cm=1.5, sans=(), centre=False, entete=True):
    """Un modèle comme le ferait la personne : un modèle livré retouché dans Word."""
    import io
    from docx.shared import Cm, Pt, RGBColor
    doc = Document(str(modeles.chemin("cv", base)))
    for nom in ("Normal", "Body Text"):
        doc.styles[nom].font.name = police
    titre = doc.styles["Title"]
    titre.font.size, titre.font.color.rgb = Pt(24), RGBColor.from_string(couleur)
    if centre:
        titre.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.styles["Body Text"].font.size = Pt(11)
    s = doc.sections[0]
    s.top_margin = s.bottom_margin = s.left_margin = s.right_margin = Cm(marge_cm)
    if entete:
        s.header.paragraphs[0].text = "En-tête du modèle"
    for nom in sans:
        el = doc.styles[nom].element
        el.getparent().remove(el)
    tampon = io.BytesIO()
    doc.save(tampon)
    return tampon.getvalue()


def test_modele_personnel_importe_et_suivi_par_le_word(profil_neuf, tmp_path):
    assert modeles.etat_personnel() is None and modeles.choix_cv("personnel") == "classique"
    with pytest.raises(profil.ProfilInvalide):                             # rien d'importé : pas de choix
        profil.poser_modele_cv("personnel")
    assert modeles.importer(_word()) == []
    assert modeles.fichier_personnel().parent == profil.config.chemin_profil().parent   # à côté du profil
    profil.poser_modele_cv("personnel")
    assert profil.modele_cv() == "personnel" and dossier.modele_word("cv") == modeles.fichier_personnel()
    assert dossier.modele_word("lettre") == modeles.chemin("lettre")
    cible = tmp_path / "cv.docx"
    dossier.rendre_docx(CV, cible, "cv")
    doc = Document(str(cible))
    assert doc.sections[0].header.paragraphs[0].text == "En-tête du modèle"            # mise en page gardée
    assert [p.style.name for p in doc.paragraphs][:4] == ["Title", "Heading 1", "Body Text", "Heading 1"]
    assert doc.paragraphs[0].text == "Alex Exemple"                                   # le texte du modèle est parti
    assert doc.core_properties.category == "cv:personnel" and apercu.modele_du_docx(cible) == "personnel"


def test_le_pdf_reprend_les_styles_du_modele_personnel(profil_neuf, tmp_path):
    modeles.importer(_word(police='Georgia"}</style><script>', centre=True))
    cible = tmp_path / "cv.docx"
    dossier.rendre_docx(CV, cible, "cv", modele="personnel")
    h = apercu.docx_en_html(cible, "fr")
    assert "<script" not in h and '"Georgiastylescript", Roboto' in h                # police filtrée
    assert "font: 11pt/1.45" in h and "h1.titre { font-size: 24pt; color: #AA3300; }" in h
    assert "@page { size: A4; margin: 15mm 15mm 15mm 15mm; }" in h
    assert "border-bottom: 1.3px solid #1E4D5C" in h and "text-transform: uppercase" in h         # filet et capitales de Moderne
    assert "h1.titre, h1.titre + h1" in h                                             # nom centré
    assert all(p.alignment == WD_ALIGN_PARAGRAPH.CENTER for p in Document(str(cible)).paragraphs[:3])
    modeles.importer(_word(police="Calibri"))
    dossier.rendre_docx(CV, cible, "cv", modele="personnel")
    assert "family=Carlito" in apercu.docx_en_html(cible, "fr")                       # son équivalent libre
    # Un Word fait sur un modèle personnel garde ses styles, même une fois le modèle supprimé.
    modeles.supprimer_personnel()
    assert apercu.modele_du_docx(cible) == "personnel" and "Carlito" in apercu.docx_en_html(cible, "fr")


def test_styles_absents_remplaces_par_un_voisin(profil_neuf, tmp_path):
    assert modeles.importer(_word(sans=("Compact", "Heading 2"))) == ["Heading 2", "Compact"]
    cible = tmp_path / "cv.docx"
    dossier.rendre_docx(CV, cible, "cv", modele="personnel")
    styles = {p.text: p.style.name for p in Document(str(cible)).paragraphs}
    assert styles["• Lancé trois produits."] == "Body Text" and styles["Chef de produit"] == "Heading 1"


@pytest.mark.parametrize("contenu, raison", [(b"", "vide"), (b"pas un zip", ".docx"),
                                             (b"PK\x03\x04" + b"x" * 50, ".docx"),
                                             (b"x" * (modeles.TAILLE_MAX + 1), "Mo")],
                         ids=["vide", "pas-un-zip", "zip-tronque", "trop-gros"])   # le contenu en nom : trop long pour Windows
def test_modele_refuse_sans_rien_changer(profil_neuf, contenu, raison):
    modeles.importer(_word())
    avant = modeles.fichier_personnel().read_bytes()
    with pytest.raises(modeles.ModeleInvalide, match=raison.replace(".", r"\.")):
        modeles.importer(contenu)
    assert modeles.fichier_personnel().read_bytes() == avant


def test_page_exporter_importer_supprimer(profil_neuf, reg, monkeypatch):
    import io
    from jobsearch.web import app as appmod
    monkeypatch.setattr(appmod, "_reg", lambda: type(reg)(reg.chemin))
    web = TestClient(appmod.app)
    page = web.get("/reglages/cv").text
    assert 'href="/reglages/cv/exporter/classique"' in page and 'action="/reglages/cv/importer"' in page
    assert 'value="personnel"' not in page and "confirmer-supprimer-modele" not in page
    assert web.get("/reglages/cv/exporter/personnel").status_code == 404       # rien d'importé
    assert web.get("/reglages/cv/exporter/..%2Fprofil").status_code == 404
    r = web.get("/reglages/cv/exporter/executif")
    assert r.status_code == 200 and 'filename="Modele-CV-executif.docx"' in r.headers["content-disposition"]
    exporte = Document(io.BytesIO(r.content))
    assert set(modeles.STYLES_ATTENDUS) <= {p.style.name for p in exporte.paragraphs}   # chaque style s'y voit
    assert "<pic:pic" not in exporte.element.body.xml

    r = web.post("/reglages/cv/importer", files={"fichier": ("x.docx", b"pas un word", "application/octet-stream")},
                 follow_redirects=False)
    assert "ok=0" in r.headers["location"] and profil.modele_cv() == "classique"
    r = web.post("/reglages/cv/importer", files={"fichier": ("Modele.docx", r_ := _word(sans=("Compact",)),
                 "application/octet-stream")}, follow_redirects=False)
    assert "ok=1" in r.headers["location"] and profil.modele_cv() == "personnel"
    page = web.get("/reglages/cv").text
    assert 'value="personnel" data-apercu="/reglages/cv/apercu/personnel" data-export="/reglages/cv/exporter/personnel"' in page
    assert "« Compact »" in page and "confirmer-supprimer-modele" in page
    assert "Georgia" in web.get("/reglages/cv/apercu/personnel").text
    assert web.get("/reglages/cv/exporter/personnel").status_code == 200
    # Le modèle exporté d'un modèle livré se réimporte tel quel.
    assert modeles.importer(web.get("/reglages/cv/exporter/compact").content) == []

    r = web.post("/reglages/cv/supprimer-modele", follow_redirects=False)
    assert r.status_code == 303 and modeles.etat_personnel() is None and profil.modele_cv() == "classique"
    assert "cv" not in profil.charger() and web.get("/reglages/cv/apercu/personnel").status_code == 404


def test_modele_personnel_efface_avec_les_donnees(tmp_path):
    from jobsearch import effacement
    assert "modele-cv.docx" in effacement.PERSONNELLES
