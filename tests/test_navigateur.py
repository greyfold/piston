"""Pré-remplissage sur un formulaire local, dans Chrome sans fenêtre : `uv run pytest -m navigateur`."""

import pytest

from jobsearch import navigateur

pytestmark = pytest.mark.navigateur

FORMULAIRE = """<!doctype html><html><body>
<form id="f" onsubmit="window.envoye = true; return false;">
  <label>Photo <input type="file" name="photo"></label>
  <label for="r">Resume/CV *</label><input type="file" id="r" name="resume" required>
  <label>Cover Letter <input type="file" name="cover_letter"></label>
  <label>First Name * <input name="first_name" required></label>
  <label>Last Name * <input name="last_name" required></label>
  <input type="email" name="mail" placeholder="Email">
  <label>Phone <input type="tel" name="phone"></label>
  <label>LinkedIn Profile <input name="urls[LinkedIn]"></label>
  <label>Country <select name="country"><option value="">--</option><option>France</option><option>Switzerland</option></select></label>
  <label>Salary expectations <input name="salary"></label>
  <label>Why do you want to join us? <textarea name="why" maxlength="80"></textarea></label>
  <label>Gender * <select name="gender" required><option value="">--</option><option>F</option><option>M</option></select></label>
  <label><input type="checkbox" name="consent" required> I agree to the privacy policy</label>
  <button type="submit">Submit application</button>
</form></body></html>"""


def test_remplit_sans_envoyer(tmp_path):
    from playwright.sync_api import sync_playwright
    cv, lettre = tmp_path / "cv.pdf", tmp_path / "lettre.docx"
    cv.write_bytes(b"%PDF-1.4")
    lettre.write_bytes(b"PK")
    valeurs = {"prenom": "Camille", "nom": "Exemple", "email": "j@example.ch", "telephone": "+41 79 000 00 00",
               "linkedin": "https://www.linkedin.com/in/x/", "salaire": "150000",
               "motivation": "Structurer un domaine neuf et faire adopter des solutions : c'est mon travail depuis des années."}
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        page = b.new_page()
        page.set_content(FORMULAIRE)
        r = navigateur._remplir_page(page, valeurs, {"cv": cv, "lettre": lettre}, set())
        lu = page.evaluate("""() => { const f = document.getElementById('f'); return {
            prenom: f.first_name.value, nom: f.last_name.value, mail: f.mail.value, tel: f.phone.value,
            linkedin: f['urls[LinkedIn]'].value, pays: f.country.value, salaire: f.salary.value, why: f.why.value,
            photo: f.photo.files.length, cv: f.resume.files.length, lettre: f.cover_letter.files.length,
            consent: f.consent.checked, envoye: !!window.envoye }; }""")
        navigateur._bandeau(page, "Pré-remplissage", ["Rempli : test"])
        bandeau = page.locator("#jobsearch-bandeau").inner_text()
        b.close()
    assert lu["prenom"] == "Camille" and lu["nom"] == "Exemple" and lu["mail"] == "j@example.ch"
    assert lu["tel"].startswith("+41") and lu["linkedin"].endswith("/x/") and lu["pays"] == "Switzerland"
    assert lu["salaire"] == "150000" and len(lu["why"]) == 80          # coupé à la longueur permise
    assert lu["cv"] == 1 and lu["lettre"] == 1 and lu["photo"] == 0       # la photo n'est pas le CV
    assert lu["consent"] is False and lu["envoye"] is False
    assert any("gender" in x for x in r["restants"])
    assert "rien n'est envoyé sans toi" in bandeau


JOBUP = """<!doctype html><html><body><form>
  <section><h2>Ajouter votre CV *</h2><p>Veuillez télécharger votre CV le plus récent.</p>
    <div class="carte">Camille-Exemple-CV-Yverdon.pdf · Depuis le profil</div></section>
  <section><h2>Écrivez votre lettre de motivation ici*</h2><textarea name="coverLetterText" maxlength="2500"></textarea></section>
  <section><h2>Autres documents <small>(optionnel)</small></h2><p>Certificats, portfolios…</p>
    <input type="file" name="file" id="upload-1"></section>
</form></body></html>"""


def test_jobup_cv_jamais_dans_autres_documents(tmp_path):
    from playwright.sync_api import sync_playwright
    cv = tmp_path / "Camille-Exemple-CV-ACG.pdf"
    cv.write_bytes(b"%PDF-1.4")
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        page = b.new_page()
        page.set_content(JOBUP)
        r = navigateur._remplir_page(page, {"lettre": "Madame, Monsieur,\n\nCorps de la lettre."},
                                     {"cv": cv, "lettre": None}, set())
        autres = page.evaluate("() => document.getElementById('upload-1').files.length")
        lettre = page.evaluate("() => document.forms[0].coverLetterText.value")
        # Camille clique « Remplacer » : un champ apparaît dans la section CV, le CV s'y joint.
        page.evaluate("""() => { const i = document.createElement('input'); i.type = 'file'; i.id = 'cv-input';
                                 document.querySelector('section').appendChild(i); }""")
        navigateur._remplir_page(page, {}, {"cv": cv}, set())
        dans_cv = page.evaluate("() => document.getElementById('cv-input').files.length")
        b.close()
    assert autres == 0 and dans_cv == 1
    assert lettre == "Madame, Monsieur,\n\nCorps de la lettre."


def test_lettre_trop_longue_raccourcie_au_champ():
    from playwright.sync_api import sync_playwright
    milieu = ["Paragraphe %d. " % i + "Une phrase de preuve. " * 40 for i in range(4)]
    texte = "\n\n".join(["Madame, Monsieur,"] + milieu + ["Je me réjouis d'un entretien.", "Salutations,", "Camille"])
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        page = b.new_page()
        page.set_content(JOBUP)
        r = navigateur._remplir_page(page, {"lettre": texte}, {}, set())
        lettre = page.evaluate("() => document.forms[0].coverLetterText.value")
        b.close()
    assert len(lettre) <= 2500 and lettre.startswith("Madame, Monsieur,\n\nParagraphe 0.")
    assert lettre.endswith("Je me réjouis d'un entretien.\n\nSalutations,\n\nCamille")
    assert "Paragraphe 3." not in lettre and any("lettre raccourcie" in x for x in r["restants"])


def test_word_d_abord_pdf_si_le_champ_l_exige():
    formats = {"docx": "cv.docx", "pdf": "cv.pdf"}
    assert navigateur.choisir_format(formats, "") == "cv.docx"
    assert navigateur.choisir_format(formats, ".pdf,.doc,.docx") == "cv.docx"
    assert navigateur.choisir_format(formats, "application/pdf") == "cv.pdf"
    assert navigateur.choisir_format({"pdf": "cv.pdf"}, "") == "cv.pdf"


def test_rien_sur_une_page_de_connexion():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        page = b.new_page()
        page.set_content('<form><input type="email" name="email"><input type="password" name="pw"></form>')
        r = navigateur._remplir_page(page, {"email": "j@example.ch"}, {}, set())
        assert page.evaluate("() => document.forms[0].email.value") == "" and r["remplis"] == [] and r["mdp"]
        b.close()


@pytest.mark.parametrize("url,connexion", [
    ("https://www.linkedin.com/checkpoint/challenge/AQEpiBrH3z53", True),
    ("https://www.linkedin.com/checkpoint/challengesV2/AQHZBKW", True),
    ("https://www.linkedin.com/checkpoint/challenge/verify", True),
    ("https://www.linkedin.com/flagship-web/login?challengeId=x", True),
    ("https://www.jobup.ch/fr/emplois/detail/17a6492a/", False),
    ("https://jobs.example.ch/apply/123", False),
])
def test_verification_de_securite_traitee_comme_connexion(url, connexion):
    assert bool(navigateur._CONNEXION.search(url)) is connexion


def test_pdf_par_chrome(tmp_path):
    from jobsearch import apercu, dossier
    docx = tmp_path / "Camille-Exemple-CV-Test.docx"
    dossier.rendre_docx("# Camille Exemple\n## Product Manager\n- Une puce\n", docx, "cv")
    pdf = apercu.en_pdf_chrome(docx)
    assert pdf and pdf.read_bytes().startswith(b"%PDF")


LISTE_JOBROOM = """<!doctype html><html><body><table>
<tr><td>18.06.2026</td><td>Association des Communes Genevoises (ACG)</td><td>Responsable du Pôle Projets et Innovation</td></tr>
<tr><td>20.10.2026</td><td>Banque Pictet &amp; Cie SA</td><td>Transformation Manager</td></tr>
</table></body></html>"""


def test_doublon_meme_employeur_autre_poste():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        page = b.new_page()
        page.set_content(LISTE_JOBROOM)
        autre_poste = navigateur.doublon(page, ["genevoises"],
                                         navigateur.jetons_poste("Directeur-trice adjoint-e, « Projets et de l'innovation »"))
        meme_poste = navigateur.doublon(page, ["pictet"], navigateur.jetons_poste("Transformation Manager"))
        b.close()
    assert autre_poste is None
    assert meme_poste and "Transformation Manager" in meme_poste


FORM_JOBROOM = """<!doctype html><html><body>
<input placeholder="Professions, catégories" id="recherche-entete">
<main><h1>Preuves de recherches personnelles d'emploi</h1>
<form onsubmit="return false">
  <h3>Quand avez-vous postulé ?</h3><input placeholder="Date" formcontrolname="date" required>
  <h3>Comment avez-vous postulé ?</h3>
  <label><input type="checkbox" id="elec"> Par voie électronique</label>
  <label><input type="checkbox" id="lettre"> Par lettre</label>
  <h3>Auprès de quelle(s) entreprise(s) avez-vous postulé ?</h3>
  <input placeholder="Entreprise" formcontrolname="name" required><input placeholder="Rue" formcontrolname="street">
  <input placeholder="N°" formcontrolname="houseNumber"><input placeholder="NPA" formcontrolname="postalCode">
  <h3>Pour quel poste ?</h3><input placeholder="Désignation du poste" formcontrolname="occupation" required>
  <input placeholder="Lien de l'annonce" formcontrolname="url">
  <h3>Le poste était-il à temps partiel ?</h3>
  <label><input type="radio" name="partiel" id="partiel-oui"> Oui</label><label><input type="radio" name="partiel" id="partiel-non"> Non</label>
  <h3>Avez-vous été assigné(e) par l'ORP ?</h3>
  <label><input type="radio" name="orp" id="orp-oui"> Oui</label><label><input type="radio" name="orp" id="orp-non"> Non</label>
  <h3>Taux d'occupation</h3><label><input type="checkbox" id="plein"> Plein temps</label>
  <h3>Résultat</h3><label><input type="radio" name="res" id="suspens"> En suspens</label>
  <button type="button" onclick="window.sauve = true">Sauvegarder</button>
</form></main></body></html>"""


def test_saisie_jobroom_dans_le_formulaire_seulement():
    from playwright.sync_api import sync_playwright
    v = {"date": "26.10.2026", "entreprise": "Association des Communes Genevoises (ACG)", "rue": "Esplanade de Pont-Rouge",
         "numero": "3", "poste": "Directeur-trice adjoint-e", "lien": "https://www.jobup.ch/x"}
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        page = b.new_page()
        page.set_content(FORM_JOBROOM)
        faits, restants = navigateur._remplir_jobroom(page, v)
        lu = page.evaluate("""() => ({entete: document.getElementById('recherche-entete').value,
            date: document.querySelector('[formcontrolname=date]').value, ent: document.querySelector('[formcontrolname=name]').value,
            no: document.querySelector('[formcontrolname=houseNumber]').value, poste: document.querySelector('[formcontrolname=occupation]').value,
            elec: document.getElementById('elec').checked, lettre: document.getElementById('lettre').checked,
            orp_non: document.getElementById('orp-non').checked, orp_oui: document.getElementById('orp-oui').checked,
            plein: document.getElementById('plein').checked, suspens: document.getElementById('suspens').checked,
            partiel_non: document.getElementById('partiel-non').checked})""")
        erreurs = navigateur.erreurs_formulaire(page)
        sauve = page.evaluate("() => !!window.sauve")
        b.close()
    assert lu["entete"] == ""                                        # jamais la recherche du site
    assert lu["date"] == "26.10.2026" and lu["ent"].startswith("Association") and lu["no"] == "3"
    assert lu["poste"] == "Directeur-trice adjoint-e"
    assert lu["elec"] and not lu["lettre"] and lu["orp_non"] and not lu["orp_oui"] and lu["plein"] and lu["suspens"]
    assert not lu["partiel_non"]                                     # le « Non » de l'ORP, pas un autre
    assert erreurs == [] and not sauve                     # remplir ne sauvegarde jamais : _saisir_une s'en charge


LISTE_PUIS_FORMULAIRE = """<!doctype html><html><body><main id="app">
<h1>Preuves de recherches personnelles d'emploi</h1>
<input placeholder="Filtrer">
<ul><li>Losinger Marazzi · Coach IA
  <label><input type="radio" name="r1" id="existant-refus" checked> Réponse négative</label>
  <label><input type="radio" name="r1" id="existant-suspens"> En suspens</label></li></ul>
</main>
<script>setTimeout(() => { document.getElementById('app').innerHTML = `__FORM__`; }, 1500);</script>
</body></html>"""


def test_ne_touche_jamais_la_liste_affichee_avant_le_formulaire():
    from playwright.sync_api import sync_playwright
    form = FORM_JOBROOM.split("<main>")[1].split("</main>")[0].replace("`", "")
    html = LISTE_PUIS_FORMULAIRE.replace("__FORM__", form)
    v = {"date": "26.10.2026", "entreprise": "ACG", "poste": "Directeur"}
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        page = b.new_page()
        page.set_content(html)
        assert page.evaluate(navigateur._JS_CHAMPS_FORM)["trouve"] is False      # la liste n'est pas le formulaire
        faits, restants = navigateur._remplir_jobroom(page, v)
        assert faits == [] and page.evaluate("() => document.getElementById('existant-refus').checked")
        page.wait_for_timeout(1800)
        assert page.evaluate(navigateur._JS_CHAMPS_FORM)["trouve"] is True
        faits, _ = navigateur._remplir_jobroom(page, v)
        b.close()
    assert {"date", "entreprise", "poste", "canal électronique", "assignation ORP non"} <= set(faits)


# --- La saisie d'un lot de preuves, de la connexion à la vérification, sur un faux Job-Room --------

def _faux_jobroom(contexte, etat):
    """Un Job-Room minimal servi par Playwright : accueil avec son bouton « Connexion », page de connexion
    (qui aboutit toute seule après `delai_connexion` ms, comme si la personne tapait son mot de passe ;
    jamais si 0), liste des recherches d'emploi et formulaire qui enregistre à chaque clic sur
    « Sauvegarder ». `etat["ouvertures_login"]` compte les ouvertures de la connexion, `etat["clics"]` les
    clics sur « Sauvegarder » ; `etat["refuse"]` : entreprises dont Job-Room refuse la preuve ;
    `etat["double"]` : chaque sauvegarde crée deux lignes."""
    import json as _json
    from urllib.parse import urlparse

    def page(corps):
        return "<!doctype html><html><body>%s</body></html>" % corps

    def servir(route):
        u = urlparse(route.request.url)
        chemin = u.path.rstrip("/") or "/"
        if chemin == "/api/save":
            ligne = _json.loads(route.request.post_data)
            etat["clics"] = etat.get("clics", 0) + 1
            if ligne["entreprise"] in etat.get("refuse", ()):
                return route.fulfill(status=422, body="{}", content_type="application/json")
            etat["lignes"].extend([ligne] * (2 if etat.get("double") else 1))
            return route.fulfill(status=200, body="{}", content_type="application/json")
        if chemin == "/login-ok":
            etat["connecte"] = True
            return route.fulfill(status=302, headers={"location": "https://www.job-room.ch/dashboard"})
        if chemin == "/login":
            etat["ouvertures_login"] = etat.get("ouvertures_login", 0) + 1
            corps = '<form><input type="password" name="mdp"><button type="button">Se connecter</button></form>' + (
                '<script>setTimeout(() => location = "/login-ok", %d)</script>' % etat["delai_connexion"]
                if etat["delai_connexion"] else "")
        elif not etat["connecte"]:
            corps = '<header><button onclick="location = \'/login\'">Connexion</button></header><h1>Job-Room</h1>'
        elif chemin == "/work-efforts/create":
            corps = FORM_JOBROOM.replace('onclick="window.sauve = true"', 'onclick="sauver()"') + """<script>
              function sauver() {
                const v = n => document.querySelector('[formcontrolname=' + n + ']').value;
                fetch('/api/save', {method: 'POST', body: JSON.stringify({date: v('date'), entreprise: v('name'), poste: v('occupation')})})
                  .then(r => {
                    if (r.ok) { location = '/work-efforts'; return; }
                    const e = document.createElement('mat-error');
                    e.textContent = 'Veuillez saisir le lien dans le format correct';
                    document.querySelector('form').appendChild(e);
                  });
              }</script>"""
        else:
            menu = '<nav><a href="/work-efforts">Recherches d\'emploi</a><button>Déconnexion</button></nav>'
            if chemin == "/work-efforts":
                lignes = "".join("<tr><td>%(date)s</td><td>%(entreprise)s</td><td>%(poste)s</td></tr>" % x for x in etat["lignes"])
                corps = menu + "<h1>Preuves de recherches personnelles d'emploi</h1><a href='/work-efforts/create'>+ Saisir</a>" \
                    "<table>%s</table>" % lignes
            else:
                corps = menu + "<h1>Tableau de bord</h1>"
        route.fulfill(status=200, body=page(corps), content_type="text/html; charset=utf-8")

    contexte.route("https://www.job-room.ch/**", servir)


def _lot(etat, preuves, monkeypatch, **attentes):
    from playwright.sync_api import sync_playwright
    monkeypatch.setattr(navigateur, "ECHELLE_ATTENTES", 0.02)
    for nom, valeur in attentes.items():
        monkeypatch.setattr(navigateur, nom, valeur)
    signaux = []
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        contexte = b.new_context()
        _faux_jobroom(contexte, etat)
        fin = navigateur.saisir_lot(navigateur.Onglets(contexte), preuves, signaux.append, journal=lambda t: None)
        b.close()
    return fin, signaux


ALPHA = {"empreinte": "alpha", "jetons": ["alpha"],
         "valeurs": {"date": "10.12.2026", "entreprise": "Alpha SA", "poste": "Chef de projet digital", "lien": "https://x.ch/1"}}


def test_lot_jobroom_connexion_ouverte_puis_saisie_en_arriere_plan(monkeypatch):
    etat = {"connecte": False, "delai_connexion": 300,
            "lignes": [{"date": "02.12.2026", "entreprise": "Beta Sàrl", "poste": "Analyste financier"}]}
    preuves = [ALPHA, {"empreinte": "beta", "jetons": ["beta"],
                       "valeurs": {"date": "12.12.2026", "entreprise": "Beta Sàrl", "poste": "Analyste financier"}}]
    (fin, message), signaux = _lot(etat, preuves, monkeypatch)
    types = [s["type"] for s in signaux]
    assert (fin, message) == ("fait", "1 preuve(s) saisie(s), à contrôler, 1 déjà présente(s) dans Job-Room")
    assert etat["ouvertures_login"] == 1                     # la page de connexion s'ouvre sans clic de la personne
    assert types.index("jobroom_connecte") < types.index("jobroom_fait")                # d'abord la connexion
    assert {"type": "etat", "etat": "connexion", "message": "Connecte-toi à Job-Room dans « Navigateur »"} in signaux
    assert [s["empreinte"] for s in signaux if s["type"] == "jobroom_fait"] == ["alpha"]
    assert [s["empreinte"] for s in signaux if s["type"] == "jobroom_doublon"] == ["beta"]
    assert not next(s for s in signaux if s["type"] == "jobroom_fait")["manuel"]      # sauvegardée par l'application
    assert any("arrière-plan" in s.get("message", "") for s in signaux if s["type"] == "etat")
    assert etat["clics"] == 1                                                  # un seul clic, pour Alpha
    alpha = [x for x in etat["lignes"] if x["entreprise"] == "Alpha SA"]
    assert alpha == [{"date": "10.12.2026", "entreprise": "Alpha SA", "poste": "Chef de projet digital"}]
    assert len(etat["lignes"]) == 2                                            # rien de plus pour Beta


def test_lot_jobroom_sans_connexion_s_arrete(monkeypatch):
    etat = {"connecte": False, "delai_connexion": 0, "lignes": []}
    (fin, message), signaux = _lot(etat, [ALPHA], monkeypatch, ATTENTE_CONNEXION_S=60)
    assert (fin, message) == ("arret", "connexion à Job-Room non faite")
    assert etat["ouvertures_login"] >= 1
    assert not any(s["type"] in ("jobroom_connecte", "jobroom_fait") for s in signaux) and etat["lignes"] == []


def test_lot_jobroom_preuve_refusee_laissee_a_la_personne_puis_suivante(monkeypatch):
    etat = {"connecte": True, "delai_connexion": 0, "lignes": [], "refuse": {"Alpha SA"}}
    gamma = {"empreinte": "gamma", "jetons": ["gamma"],
             "valeurs": {"date": "11.12.2026", "entreprise": "Gamma AG", "poste": "Responsable qualité"}}
    (fin, message), signaux = _lot(etat, [ALPHA, gamma], monkeypatch)
    assert (fin, message) == ("fait", "1 preuve(s) saisie(s), à contrôler, 1 à compléter toi-même")
    refus = [s for s in signaux if s["type"] == "jobroom_a_completer"]
    assert [s["empreinte"] for s in refus] == ["alpha"] and "format correct" in refus[0]["raison"]
    assert [s["empreinte"] for s in signaux if s["type"] == "jobroom_fait"] == ["gamma"]
    assert etat["clics"] == 2                                  # jamais un second clic sur la preuve refusée
    assert [x["entreprise"] for x in etat["lignes"]] == ["Gamma AG"]


def test_lot_jobroom_preuve_incomplete_jamais_sauvegardee(monkeypatch):
    etat = {"connecte": True, "delai_connexion": 0, "lignes": []}
    sans_poste = {"empreinte": "alpha", "jetons": ["alpha"], "valeurs": {"date": "10.12.2026", "entreprise": "Alpha SA"}}
    (fin, message), signaux = _lot(etat, [sans_poste], monkeypatch)
    assert fin == "fait" and "1 à compléter toi-même" in message
    assert not etat.get("clics") and etat["lignes"] == []
    assert next(s for s in signaux if s["type"] == "jobroom_a_completer")["empreinte"] == "alpha"


def test_lot_jobroom_deux_lignes_apres_sauvegarde_arrete_tout(monkeypatch):
    etat = {"connecte": True, "delai_connexion": 0, "lignes": [], "double": True}
    autre = {"empreinte": "gamma", "jetons": ["gamma"], "valeurs": {"date": "11.12.2026", "entreprise": "Gamma AG", "poste": "X Y"}}
    (fin, message), signaux = _lot(etat, [ALPHA, autre], monkeypatch)
    assert fin == "arret" and "2 fois" in message
    assert etat["clics"] == 1 and not any(s["type"] == "jobroom_fait" for s in signaux)   # Gamma n'est pas tentée


def test_lot_jobroom_deja_connecte_sans_preuve(monkeypatch):
    etat = {"connecte": True, "delai_connexion": 0, "lignes": []}
    (fin, message), signaux = _lot(etat, [], monkeypatch)
    assert fin == "fait" and "aucune preuve" in message
    assert signaux == [{"type": "jobroom_connecte"}]                           # jamais d'attente de connexion
    assert not etat.get("ouvertures_login")


def test_onglets_de_la_tache_fermes_ceux_d_avant_gardes():
    """Fin de tâche : ses onglets, ceux que ses pages ont ouverts et ceux apparus pendant qu'elle tenait Chrome se
    ferment ; un onglet d'avant reste. Sans onglet d'avant, un onglet vide garde Chrome ouvert."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        contexte = b.new_context()
        a_garder = contexte.new_page()
        onglets = navigateur.Onglets(contexte)
        page = onglets.new_page()
        page.set_content("<a href='about:blank' target='_blank' id='l'>x</a>")
        with contexte.expect_page():
            page.click("#l")                                    # ouvert par une page de la tâche
        contexte.new_page()                                     # ouvert par la personne pendant la tâche
        assert len(contexte.pages) == 4
        onglets.close()
        assert contexte.pages == [a_garder]

        vide = b.new_context()
        seuls = navigateur.Onglets(vide)
        seuls.new_page().goto("data:text/html,<p>formulaire</p>")
        seuls.close()
        assert len(vide.pages) == 1 and vide.pages[0].url == "about:blank" and seuls.pages == []
        b.close()


def test_preremplissage_se_termine_apres_l_envoi(monkeypatch):
    """Page de confirmation : l'envoi est signalé une fois, le bandeau dit que l'onglet se ferme, puis la tâche finit
    sans attendre que la personne ferme la fenêtre."""
    import time
    from playwright.sync_api import sync_playwright
    monkeypatch.setattr(navigateur, "FERMETURE_APRES_S", 1)
    envois = []
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        contexte = b.new_context()
        contexte.route("https://portail.example/**", lambda r: r.fulfill(
            status=200, content_type="text/html; charset=utf-8",
            body="<h1>Merci pour votre candidature</h1><p>Votre candidature a bien été envoyée.</p>"))
        onglets = navigateur.Onglets(contexte)
        debut = time.monotonic()
        navigateur._remplir_jusqu_a_la_fin(onglets, "https://portail.example/application/ok/1/2/", {}, {},
                                           lambda t: None, lambda url: envois.append(url) or "")
        assert time.monotonic() - debut < 15
        assert envois == ["https://portail.example/application/ok/1/2/"]
        assert "se ferme dans quelques secondes" in onglets.pages[0].inner_text("html")
        onglets.close()
        assert onglets.pages == []
        b.close()


def test_lot_jobroom_puis_onglets_fermes(monkeypatch):
    """Après la saisie (fait ou arrêt), les onglets de la tâche se ferment : rien ne reste de Job-Room."""
    from playwright.sync_api import sync_playwright
    monkeypatch.setattr(navigateur, "ECHELLE_ATTENTES", 0.02)
    etat = {"connecte": True, "delai_connexion": 0, "lignes": []}
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        contexte = b.new_context()
        _faux_jobroom(contexte, etat)
        onglets = navigateur.Onglets(contexte)
        fin, _ = navigateur.saisir_lot(onglets, [], lambda e: None, journal=lambda t: None)
        assert fin == "fait" and any("job-room.ch" in pg.url for pg in contexte.pages)
        onglets.close()
        assert [pg.url for pg in contexte.pages] == ["about:blank"]
        b.close()


def test_saisie_jobroom_laisse_la_liste_ouverte_seulement_s_il_y_a_a_controler(monkeypatch):
    """Des preuves sauvegardées : la liste de Job-Room reste ouverte, la personne y contrôle chaque ligne.
    Rien de sauvegardé, ou un arrêt : les onglets de la tâche se ferment, comme pour toute tâche."""
    import contextlib
    import playwright.sync_api

    class Contexte:
        pages = ["liste"]
        fermetures = 0

        def close(self):
            Contexte.fermetures += 1

    class Verrou:
        def close(self):
            pass

    monkeypatch.setattr(playwright.sync_api, "sync_playwright", lambda: contextlib.nullcontext(None))
    monkeypatch.setattr(navigateur, "_verrou", Verrou)
    monkeypatch.setattr(navigateur, "_ouvrir", lambda p: Contexte())
    monkeypatch.setattr(navigateur, "ECHELLE_ATTENTES", 0)
    for fin, attendu in ((("fait", "2 preuve(s) saisie(s), à contrôler"), 0),
                         (("fait", "0 preuve(s) saisie(s), à contrôler, 1 déjà présente(s) dans Job-Room"), 1),
                         (("fait", "aucune preuve à saisir"), 1),
                         (("arret", "connexion à Job-Room non faite"), 1)):
        Contexte.fermetures = 0
        monkeypatch.setattr(navigateur, "saisir_lot", lambda *a, _f=fin, **k: _f)
        assert navigateur.saisir_preuves_jobroom([], lambda e: None, journal=lambda t: None) == fin
        assert Contexte.fermetures == attendu, fin
