"""Tests de comportement frontend (DOM, JS, formulaires, clavier, modales, erreurs) dans Chromium.

Exécution :
    uv run pytest -m interface tests/test_interface_comportement.py -v

Couvre tous les scripts de l'application (`champs.js`, `tri.js`, `compositeur.js`, `entretien.js`
et les comportements globaux de `base.html`) ainsi que les parcours interactifs clés et leurs cas limites.
"""

from __future__ import annotations

import json
import re

import httpx

import pytest
from playwright.sync_api import expect, sync_playwright

from interface_helpers import dossier_captures, ouvrir_contexte, serveur_piston

pytestmark = pytest.mark.interface


@pytest.fixture(scope="module")
def navigateur():
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True, args=["--disable-dev-shm-usage"])
        yield b
        b.close()


def test_authentification_connexion_et_jeton(navigateur, reg, tmp_path, monkeypatch):
    """Sans cookie, redirection vers /connexion ; mauvais jeton refusé ; bon jeton ouvre Aujourd'hui."""
    with serveur_piston(reg, tmp_path, monkeypatch, peupler=True) as srv:
        context, page, erreurs = ouvrir_contexte(navigateur, srv.url, jeton=None)
        try:
            page.goto(f"{srv.url}/", wait_until="networkidle")
            assert "/connexion" in page.url

            # Mauvais jeton -> reste sur /connexion avec message d'erreur
            page.fill('input[name="jeton_saisi"]', "mauvais-jeton")
            page.click('button[type="submit"], form button.go')
            page.wait_for_load_state("networkidle")
            assert "/connexion" in page.url

            # Bon jeton -> accès au tableau de bord et cookie posé
            page.fill('input[name="jeton_saisi"]', srv.jeton)
            page.click('button[type="submit"], form button.go')
            page.wait_for_load_state("networkidle")
            assert "/connexion" not in page.url
            assert page.locator("h1").is_visible()
            assert not erreurs["page"]
        finally:
            context.close()


def test_volet_notifications_cookie_et_focus(navigateur, reg, tmp_path, monkeypatch):
    """Le volet Notifications s'ouvre, pose `notifs_vues`, masque la pastille et rend le focus à la fermeture."""
    with serveur_piston(reg, tmp_path, monkeypatch, peupler=True) as srv:
        context, page, erreurs = ouvrir_contexte(navigateur, srv.url, srv.jeton)
        try:
            page.goto(f"{srv.url}/?ensuite=1", wait_until="networkidle")
            bouton = page.locator("[data-ouvrir-notifications]").first
            pastille = page.locator(".compte-notifs").first
            assert pastille.is_visible()

            bouton.click()
            volet = page.locator("dialog#notifications")
            expect(volet).to_be_visible()
            expect(pastille).to_be_hidden()

            cookies = {c["name"]: c["value"] for c in context.cookies()}
            assert "notifs_vues" in cookies and cookies["notifs_vues"]

            # Fermeture par Échap -> dialogue fermé et focus rendu au bouton
            page.keyboard.press("Escape")
            expect(volet).to_be_hidden()
            actif = page.evaluate("() => document.activeElement && document.activeElement.hasAttribute('data-ouvrir-notifications')")
            assert actif is True

            # Ouverture directe par ancre #notifications, puis nettoyage d'ancre à la fermeture
            page.goto(f"{srv.url}/offres#notifications", wait_until="networkidle")
            expect(volet).to_be_visible()
            volet.locator("[data-fermer-volet]").click()
            expect(volet).to_be_hidden()
            # L'événement « close » du <dialog> part en tâche asynchrone : attendre que l'ancre soit retirée.
            page.wait_for_function("() => location.hash === ''")
            assert not erreurs["console"] and not erreurs["page"] and not erreurs["reseau"]
        finally:
            context.close()


def test_info_du_salaire_sous_son_icone(navigateur, reg, tmp_path, monkeypatch):
    """Chiffres d'une évaluation sur trois colonnes ; l'icône « info » du salaire ouvre son détail sous elle,
    dans la fenêtre, et Échap le ferme. Sous 640 px, le détail monte du bas de l'écran."""
    with serveur_piston(reg, tmp_path, monkeypatch, peupler=True) as srv:
        for largeur in (1280, 390):
            context, page, erreurs = ouvrir_contexte(navigateur, srv.url, srv.jeton, viewport=(largeur, 844),
                                                     reduced_motion="reduce")      # mesure sans animation
            try:
                page.goto(f"{srv.url}/annonce/{srv.donnees['a1']}?onglet=adequation", wait_until="networkidle")
                chiffres = page.locator(".chiffres.trois").first
                colonnes = chiffres.evaluate("e => getComputedStyle(e).gridTemplateColumns.split(' ').length")
                assert colonnes == 3
                icone = chiffres.locator(".info-chiffre")
                info = page.locator(".bulle-info").first
                expect(info).to_be_hidden()
                icone.click()
                expect(info).to_be_visible()
                assert "CHF brut par an à 100 %" in info.inner_text()
                b, i = icone.bounding_box(), info.bounding_box()
                assert i["x"] >= 0 and i["x"] + i["width"] <= largeur
                if largeur > 640:
                    assert i["y"] >= b["y"] + b["height"]          # sous l'icône
                else:
                    assert abs(i["y"] + i["height"] - 844) < 2      # en bas de l'écran
                page.keyboard.press("Escape")
                expect(info).to_be_hidden()
                assert not erreurs["console"] and not erreurs["page"] and not erreurs["reseau"]
            finally:
                context.close()


def test_pile_de_tri_clavier_boutons_glisser_et_erreur(navigateur, reg, tmp_path, monkeypatch):
    """Éprouve `tri.js` : reprise après erreur serveur 500, clavier, glisser, boutons, raisons et bilan final."""
    with serveur_piston(reg, tmp_path, monkeypatch, peupler=True) as srv:
        context, page, erreurs = ouvrir_contexte(
            navigateur, srv.url, srv.jeton, reduced_motion="reduce"
        )
        try:
            page.goto(f"{srv.url}/trier", wait_until="networkidle")
            assert page.locator("[data-rang]").inner_text().strip() == "1"
            assert page.locator(".carte-tri").count() == 3

            # 1. Erreur serveur simulée sur /action -> la carte revient, message .ko affiché, rien n'est perdu
            def echouer_une_fois(route):
                route.fulfill(status=500, body="erreur test")

            page.route("**/action", echouer_une_fois)
            page.keyboard.press("ArrowRight")
            msg = page.locator("[data-message-tri]")
            expect(msg).to_be_visible()
            assert "500" in msg.inner_text()
            assert page.locator(".carte-tri").count() == 3
            page.unroute("**/action", echouer_une_fois)
            # L'erreur 500 est voulue : on n'en garde la trace ni côté réseau ni côté console.
            erreurs["reseau"].clear()
            erreurs["console"][:] = [m for m in erreurs["console"] if "status of 500" not in m]

            # 2. Glisser court (< 110 px) -> la carte revient sans trancher
            carte = page.locator(".carte-tri").first
            boite = carte.bounding_box()
            assert boite is not None
            cx, cy = boite["x"] + boite["width"] / 2, boite["y"] + 40
            page.mouse.move(cx, cy)
            page.mouse.down()
            page.mouse.move(cx + 40, cy, steps=4)
            page.mouse.up()
            page.wait_for_timeout(120)
            assert page.locator(".carte-tri").count() == 3

            # 3. Carte 1 : ouvrir les raisons facultatives, cocher une pilule, puis Non via ArrowLeft
            carte.locator("details.raisons summary").click()
            pilule_raison = carte.locator("details.raisons .tags label").first
            pilule_raison.scroll_into_view_if_needed()
            pilule_raison.click()
            assert pilule_raison.locator('input[type="checkbox"]').is_checked()
            # Le clavier ne tranche pas tant que le focus est dans un champ (case cochée) : on le rend.
            assert page.evaluate("() => !!document.activeElement.closest('input')")
            page.evaluate("() => document.activeElement.blur()")
            page.keyboard.press("ArrowLeft")
            expect(page.locator("[data-rang]")).to_have_text("2")
            assert page.locator(".carte-tri").count() == 2

            # 4. Carte 2 : Peut-être via clic bouton
            page.locator('form[data-form-tri] button[value="attendre"]').click()
            expect(page.locator("[data-rang]")).to_have_text("3")
            assert page.locator(".carte-tri").count() == 1

            # 5. Carte 3 : glisser franchement à gauche (> 110 px) -> fin du tri et redirection vers /
            derniere = page.locator(".carte-tri").first
            b3 = derniere.bounding_box()
            assert b3 is not None
            sx, sy = b3["x"] + b3["width"] / 2, b3["y"] + 40
            page.mouse.move(sx, sy)
            page.mouse.down()
            page.mouse.move(sx - 180, sy, steps=8)
            page.mouse.up()

            page.wait_for_url("**/?ensuite=1&ok=1&msg=*")
            flash = page.locator("[data-flash-message]")
            expect(flash).to_be_visible()
            assert "3 annonces tranchées" in flash.inner_text()
            assert not erreurs["console"] and not erreurs["page"] and not erreurs["reseau"]
        finally:
            context.close()


def test_telephone_masque_et_pays(navigateur, reg, tmp_path, monkeypatch):
    """Éprouve PhoneField (`champs.js`) sur /profil/identite : masque CH, collage +41, Retour arrière, changement FR."""
    with serveur_piston(reg, tmp_path, monkeypatch, peupler=True) as srv:
        context, page, erreurs = ouvrir_contexte(navigateur, srv.url, srv.jeton)
        try:
            page.goto(f"{srv.url}/profil/identite", wait_until="networkidle")
            bloc = page.locator("[data-telephone]").first
            saisie = bloc.locator("input[type=tel]")
            cache = bloc.locator("input[type=hidden]")
            select = bloc.locator("select")

            # Saisie suisse avec 0 national
            select.select_option("CH")
            saisie.fill("0791234567")
            assert saisie.input_value() == "79 123 45 67"
            assert cache.input_value() == "+41 79 123 45 67"

            # Collage d'un numéro international avec +41
            saisie.fill("+41 78 555 44 33")
            assert saisie.input_value() == "78 555 44 33"
            assert cache.input_value() == "+41 78 555 44 33"

            # Changement de pays vers France -> reformate selon masque FR (# ## ## ## ##)
            select.select_option("FR")
            assert bloc.locator(".iso").inner_text().strip() == "FR"
            assert bloc.locator(".code").inner_text().strip() == "+33"
            assert cache.input_value().startswith("+33 ")

            # Vidage complet -> champ caché vide
            saisie.fill("")
            assert cache.input_value() == ""
            assert not erreurs["console"] and not erreurs["page"] and not erreurs["reseau"]
        finally:
            context.close()


def test_date_saisie_calendrier_et_validation(navigateur, reg, tmp_path, monkeypatch):
    """Éprouve DateField (`champs.js`) : format JJ.MM.AAAA, erreurs bornes/invalide, calendrier et clavier."""
    with serveur_piston(reg, tmp_path, monkeypatch, peupler=True) as srv:
        context, page, erreurs = ouvrir_contexte(navigateur, srv.url, srv.jeton)
        try:
            page.goto(f"{srv.url}/profil/identite", wait_until="networkidle")
            bloc = page.locator("[data-date]").first
            saisie = bloc.locator("input[type=text]")
            cache = bloc.locator("input[type=hidden]")
            erreur = bloc.locator(".erreur-champ")
            bouton = bloc.locator(".ouvrir-calendrier")

            # Saisie manuelle valide -> ISO dans le champ caché
            saisie.fill("15.03.1990")
            saisie.blur()
            assert cache.input_value() == "1990-03-15"
            expect(erreur).to_be_hidden()

            # Date impossible -> erreur visible et aria-invalid="true"
            saisie.fill("31.02.1990")
            saisie.blur()
            expect(erreur).to_be_visible()
            assert saisie.get_attribute("aria-invalid") == "true"

            # Date future sur date de naissance -> refusée
            saisie.fill("01.01.2099")
            saisie.blur()
            expect(erreur).to_be_visible()
            assert "Choisis une date entre" in erreur.inner_text()

            # Ouverture du calendrier, sélection d'une année + mois + clic sur le jour 10
            saisie.fill("")
            bouton.click()
            panneau = page.locator(".panneau-date")
            expect(panneau).to_be_visible()
            panneau.locator("select.annee").select_option("1988")
            panneau.locator("select.mois").select_option("4")  # mai (0-indexé)
            panneau.locator("button.jour:not(.hors-mois)", has_text="10").first.click()
            expect(panneau).to_be_hidden()
            assert saisie.input_value() == "10.05.1988"
            assert cache.input_value() == "1988-05-10"
            assert not erreurs["console"] and not erreurs["page"] and not erreurs["reseau"]
        finally:
            context.close()


def test_liste_recherche_et_lignes_repetables(navigateur, reg, tmp_path, monkeypatch):
    """Éprouve `select[data-liste-recherche]` (combobox) et `[data-champ-lignes]` sur /profil/langues."""
    with serveur_piston(reg, tmp_path, monkeypatch, peupler=True) as srv:
        context, page, erreurs = ouvrir_contexte(navigateur, srv.url, srv.jeton)
        try:
            page.goto(f"{srv.url}/profil/langues", wait_until="networkidle")
            bloc = page.locator("[data-champ-lignes]").first
            lignes = bloc.locator("[data-ligne]")
            nb_initial = lignes.count()
            assert nb_initial >= 1

            # Choisir une valeur dans la liste avec recherche (sans accent -> trouve l'option)
            derniere = lignes.last
            combo = derniere.locator('.liste-recherche:not(.sans-recherche) input[role="combobox"]')
            if combo.count():
                combo.click()
                combo.fill("espagn")
                panneau = derniere.locator(".liste-recherche:not(.sans-recherche) .panneau-liste")
                expect(panneau).to_be_visible()
                page.keyboard.press("Enter")
                expect(panneau).to_be_hidden()
                val_choisie = derniere.locator(".liste-recherche:not(.sans-recherche) select").input_value()
                assert val_choisie

                # La colonne « Niveau » (liste sans recherche) : un clic ouvre le panneau, une lettre ne s'écrit pas
                niveau = derniere.locator(".liste-recherche.sans-recherche")
                if niveau.count():
                    combo_niveau = niveau.locator('input[role="combobox"]')
                    combo_niveau.click()
                    expect(niveau.locator("ul.panneau-liste")).to_be_visible()
                    combo_niveau.press("z")
                    assert combo_niveau.input_value() in ("", niveau.locator("option:checked").text_content())
                    niveau.locator('[role="option"]').nth(1).click()
                    assert niveau.locator("select").input_value() and combo_niveau.input_value()

                # Cliquer « Ajouter » ouvre une nouvelle ligne vide où la valeur déjà prise n'est plus proposée
                bloc.locator("[data-ajouter-ligne]").click()
                assert lignes.count() == nb_initial + 1
                nouveau_combo = lignes.last.locator('.liste-recherche:not(.sans-recherche) input[role="combobox"]')
                nouveau_combo.click()
                nouveau_combo.fill(val_choisie)
                assert lignes.last.locator('.liste-recherche:not(.sans-recherche) .panneau-liste [role="option"]').count() == 0
                page.keyboard.press("Escape")

                # Retirer la dernière ligne
                lignes.last.locator("[data-retirer-ligne]").click()
                assert lignes.count() == nb_initial

            assert not erreurs["console"] and not erreurs["page"] and not erreurs["reseau"]
        finally:
            context.close()


def test_filtres_offres_et_etats_vides(navigateur, reg, tmp_path, monkeypatch):
    """Éprouve `form[data-filtre-auto]` sur /offres : changement de statut/source immédiat et recherche vide."""
    with serveur_piston(reg, tmp_path, monkeypatch, peupler=True) as srv:
        context, page, erreurs = ouvrir_contexte(navigateur, srv.url, srv.jeton)
        try:
            page.goto(f"{srv.url}/offres", wait_until="networkidle")
            # Par défaut les annonces C sont masquées
            assert "Hors Perimetre SA" not in page.content()

            # La liste déroulante native est remplacée par la liste HTML, sans saisie libre
            statut = page.locator("form[data-filtre-auto] .liste-recherche").filter(has=page.locator('select[name="statut"]'))
            combo = statut.locator('input[role="combobox"]')
            expect(statut.locator("select")).to_be_hidden()
            assert "sans-recherche" in statut.get_attribute("class")
            combo.click()
            expect(statut.locator(".panneau-liste")).to_be_visible()
            combo.press("a")                                  # une lettre ne s'écrit pas : elle va à l'option
            assert combo.input_value() == ""
            # Le choix vide (« À suivre ») reste proposé ; le rechoisir n'envoie rien
            statut.locator('[role="option"]').first.click()
            assert "statut=" not in page.url

            # Sélection « Tous les statuts » soumet automatiquement le formulaire
            combo.click()
            with page.expect_navigation():
                statut.locator('[role="option"]', has_text="Tous les statuts").click()
            assert "statut=tous" in page.url
            assert "Hors Perimetre SA" in page.content()

            # Recherche sans résultat -> état vide avec bouton « Tout afficher »
            champ_q = page.locator('form[data-filtre-auto] input[name="q"]')
            champ_q.fill("aucune-entreprise-correspondante")
            with page.expect_navigation():
                champ_q.press("Enter")
            assert "Aucun résultat" in page.content()
            with page.expect_navigation():
                page.locator('a.bouton.go', has_text="Tout afficher").click()
            assert "Helvetia Produit SA" in page.content()
            assert not erreurs["console"] and not erreurs["page"] and not erreurs["reseau"]
        finally:
            context.close()


def test_filtres_candidatures_recherche_statut_et_ordre(navigateur, reg, tmp_path, monkeypatch):
    """Éprouve les filtres de /candidatures : l'ordre et le statut s'appliquent au choix, la recherche à Entrée."""
    with serveur_piston(reg, tmp_path, monkeypatch, peupler=True) as srv:
        context, page, erreurs = ouvrir_contexte(navigateur, srv.url, srv.jeton)
        try:
            page.goto(f"{srv.url}/candidatures", wait_until="networkidle")
            assert page.locator("h2", has_text="En cours").count() == 1

            # L'ordre : une liste HTML sans saisie, le choix recharge la page triée, les sections restent
            ordre = page.locator("form[data-filtre-auto] .liste-recherche").filter(has=page.locator('select[name="tri"]'))
            expect(ordre.locator("select")).to_be_hidden()
            ordre.locator('input[role="combobox"]').click()
            with page.expect_navigation():
                ordre.locator('[role="option"]', has_text="Par entreprise").click()
            assert "tri=entreprise" in page.url and page.locator("h2", has_text="En cours").count() == 1

            # Le statut : une seule liste, l'ordre choisi est gardé
            statut = page.locator("form[data-filtre-auto] .liste-recherche").filter(has=page.locator('select[name="statut"]'))
            statut.locator('input[role="combobox"]').click()
            with page.expect_navigation():
                statut.locator('[role="option"]', has_text="Entretien").click()
            assert "statut=entretien" in page.url and "tri=entreprise" in page.url
            assert "Romandie Services SA" in page.content() and "Vaudoise Numérique SA" not in page.content()
            assert page.locator("h2", has_text="En cours").count() == 0

            # La recherche, à Entrée ; rien trouvé : l'état vide et son retour à toute la liste
            champ_q = page.locator('form[data-filtre-auto] input[name="q"]')
            champ_q.fill("aucune-candidature-correspondante")
            with page.expect_navigation():
                champ_q.press("Enter")
            assert "Aucun résultat" in page.content()
            with page.expect_navigation():
                page.locator("a.bouton.go", has_text="Tout afficher").click()
            assert "Vaudoise Numérique SA" in page.content() and "Romandie Services SA" in page.content()
            assert not erreurs["console"] and not erreurs["page"] and not erreurs["reseau"]
        finally:
            context.close()


def test_validation_url_et_divulgation_progressive(navigateur, reg, tmp_path, monkeypatch):
    """Éprouve `form[data-vide-desactive]`, `[data-format="url"]` et `[data-afficher]`/`[data-afficher-si]`."""
    with serveur_piston(reg, tmp_path, monkeypatch, peupler=True) as srv:
        context, page, erreurs = ouvrir_contexte(navigateur, srv.url, srv.jeton)
        try:
            page.goto(f"{srv.url}/offres/ajouter", wait_until="networkidle")
            form = page.locator("form[data-vide-desactive]")
            envoi = form.locator('button:not([type="button"])').first
            url_input = form.locator('[data-format="url"]')
            url_err = page.locator(f"#{url_input.get_attribute('id')}-erreur")
            bloc_texte = page.locator("#ajout-page-bloc-texte, #ajout-annonce-bloc-texte").first

            # Au départ : bouton désactivé, bloc texte masqué
            expect(envoi).to_be_disabled()
            expect(bloc_texte).to_be_hidden()

            # URL invalide -> erreur affichée au change/blur, bouton reste désactivé
            url_input.fill("pas-un-lien")
            url_input.blur()
            expect(url_err).to_be_visible()
            assert url_input.get_attribute("aria-invalid") == "true"
            expect(envoi).to_be_disabled()

            # URL LinkedIn -> valide + divulgue automatiquement le champ texte collé
            url_input.fill("https://www.linkedin.com/jobs/view/123456")
            expect(url_err).to_be_hidden()
            expect(bloc_texte).to_be_visible()
            expect(envoi).to_be_enabled()
            assert not erreurs["console"] and not erreurs["page"] and not erreurs["reseau"]
        finally:
            context.close()


def test_modales_ajout_et_confirmation(navigateur, reg, tmp_path, monkeypatch):
    """Éprouve l'ouverture/fermeture de `modale_ajout` et la modale `confirmation()` (Annuler vs Confirmer)."""
    with serveur_piston(reg, tmp_path, monkeypatch, peupler=True) as srv:
        context, page, erreurs = ouvrir_contexte(navigateur, srv.url, srv.jeton)
        try:
            # 1. Menu « Ajouter » sur /offres : il déplie « Une annonce » et « Candidature spontanée » ; Échap et un
            #    clic à côté le referment ; chaque choix ouvre sa modale, que « Annuler » referme.
            page.goto(f"{srv.url}/offres", wait_until="networkidle")
            menu = page.locator("[data-menu-ajout]").first
            declencheur, panneau = menu.locator(".bouton-ajout"), menu.locator(".panneau-menu")
            expect(panneau).to_be_hidden()
            declencheur.click()
            expect(panneau).to_be_visible()
            expect(declencheur).to_have_attribute("aria-expanded", "true")
            page.keyboard.press("Escape")
            expect(panneau).to_be_hidden()
            expect(declencheur).to_be_focused()
            declencheur.click()
            page.locator("h1").first.click()
            expect(panneau).to_be_hidden()
            declencheur.click()
            panneau.locator('[data-ouvrir-modale="ajout-annonce"]').click()
            expect(panneau).to_be_hidden()
            modale = page.locator("dialog#ajout-annonce")
            expect(modale).to_be_visible()
            modale.locator("[data-fermer-modale]").click()
            expect(modale).to_be_hidden()
            declencheur.click()
            panneau.locator('[data-ouvrir-modale="ajout-spontanee"]').click()
            spont = page.locator("dialog#ajout-spontanee")
            expect(spont).to_be_visible()
            envoi = spont.locator("button.go")
            expect(envoi).to_be_disabled()                     # employeur et poste visé obligatoires
            spont.locator('input[name="entreprise"]').fill("Exemple SA")
            expect(envoi).to_be_disabled()
            spont.locator('input[name="poste"]').fill("Analyste")
            expect(envoi).to_be_enabled()
            spont.locator('input[name="site"]').fill("exemple")
            expect(envoi).to_be_disabled()                     # lien incomplet
            spont.locator('input[name="site"]').fill("")
            spont.locator("[data-fermer-modale]").click()
            expect(spont).to_be_hidden()

            # 2. Modale d'import puis modale de confirmation destructrice sur /reglages/parcours
            page.goto(f"{srv.url}/reglages/parcours", wait_until="networkidle")
            page.locator('[data-ouvrir-modale="importer-parcours"]').click()
            dlg_import = page.locator("dialog#importer-parcours")
            expect(dlg_import).to_be_visible()
            f_tmp = tmp_path / "export-test.json"
            f_tmp.write_text('{"format":"jobsearch-parcours","version":1,"elements":[]}', encoding="utf-8")
            dlg_import.locator("[data-fichier]").set_input_files(str(f_tmp))
            dlg_import.locator('[data-confirmer-modale="confirmer-remplacer"]').click()
            dlg_conf = page.locator("dialog#confirmer-remplacer")
            expect(dlg_conf).to_be_visible()
            # Annuler referme sans rien détruire
            dlg_conf.locator("[data-fermer-modale]").click()
            expect(dlg_conf).to_be_hidden()
            assert not erreurs["console"] and not erreurs["page"] and not erreurs["reseau"]
        finally:
            context.close()


def test_tableau_de_bord_detail_et_onglets_annonce(navigateur, reg, tmp_path, monkeypatch):
    """Éprouve la redirection `/` -> `/trier`, la vue liste-détail de `/?ensuite=1` et les onglets d'une annonce."""
    with serveur_piston(reg, tmp_path, monkeypatch, peupler=True) as srv:
        context, page, erreurs = ouvrir_contexte(navigateur, srv.url, srv.jeton)
        try:
            # Avec des annonces à trancher, `/` mène d'abord à `/trier`
            page.goto(f"{srv.url}/", wait_until="networkidle")
            assert "/trier" in page.url

            # `/?ensuite=1` affiche le tableau de bord complet
            page.goto(f"{srv.url}/?ensuite=1", wait_until="networkidle")
            for titre in ("Entretiens à venir", "À trancher", "Dossiers prêts à envoyer", "Courrier des employeurs", "Relances dues"):
                assert titre in page.content(), f"Section absente sur /?ensuite=1 : {titre}"

            # Cliquer une ligne de la liste met à jour le volet de détail
            with page.expect_navigation():
                page.locator('.liste-volet a', has_text="Responsable Plateforme").first.click()
            assert "sel=" in page.url and "Préparation" in page.content()

            # La liste garde sa position : une ligne choisie en bas de la liste ne la fait pas remonter en haut,
            # et la ligne ouverte est marquée active
            page.set_viewport_size({"width": 1280, "height": 420})
            page.goto(f"{srv.url}/?ensuite=1", wait_until="networkidle")
            liste = page.locator(".volet-liste")
            assert liste.evaluate("l => l.scrollHeight > l.clientHeight"), "La liste devrait défiler à cette hauteur"
            liste.evaluate("l => { l.scrollTop = l.scrollHeight; }")
            avant = liste.evaluate("l => l.scrollTop")
            assert avant > 0
            derniere = page.locator(".liste-volet .ligne-liste > a").last
            with page.expect_navigation():
                derniere.click()
            expect(page.locator(".ligne-liste.actif > a[aria-current='true']")).to_have_count(1)
            apres = page.locator(".volet-liste").evaluate("l => l.scrollTop")
            assert abs(apres - avant) <= 2, f"La liste est remontée : {avant} -> {apres}"
            # Une arrivée sans clic (adresse tapée, retour du menu) repart du haut
            page.goto(f"{srv.url}/?ensuite=1", wait_until="networkidle")
            assert page.locator(".volet-liste").evaluate("l => l.scrollTop") == 0
            page.set_viewport_size({"width": 1280, "height": 800})

            # Onglets de la page annonce
            emp_ret = srv.donnees["retenue"]
            page.goto(f"{srv.url}/annonce/{emp_ret}", wait_until="networkidle")
            # Le dossier existe : c'est l'onglet par défaut (adresse sans « onglet= »), marqué aria-current
            onglets = page.locator("nav.onglets-annonce a")
            expect(onglets.filter(has_text="Dossier")).to_have_attribute("aria-current", "page")
            with page.expect_navigation():
                onglets.filter(has_text="Sources").click()
            assert "onglet=sources" in page.url
            expect(page.locator("nav.onglets-annonce a", has_text="Sources")).to_have_attribute("aria-current", "page")
            # L'onglet Analyse (contrôles et pièces écrites du dossier) vient entre Adéquation et Sources
            libelles = [t.strip() for t in page.locator("nav.onglets-annonce a").all_inner_texts()]
            assert libelles.index("Adéquation") < libelles.index("Analyse") < libelles.index("Sources")
            with page.expect_navigation():
                page.locator("nav.onglets-annonce a", has_text="Analyse").click()
            assert "onglet=analyse" in page.url
            expect(page.locator("nav.onglets-annonce a", has_text="Analyse")).to_have_attribute("aria-current", "page")
            # Revenir au dossier ramène l'adresse par défaut, sans paramètre
            with page.expect_navigation():
                page.locator("nav.onglets-annonce a", has_text="Dossier").click()
            assert "onglet=" not in page.url

            # Action inline « Relancé » + fermeture du FlashMessage par sa croix
            page.goto(f"{srv.url}/?ensuite=1", wait_until="networkidle")
            with page.expect_navigation():
                page.locator("button", has_text="Relancé").first.click()
            flash = page.locator("[data-flash-message]")
            expect(flash).to_be_visible()
            flash.locator("[data-fermer-flash]").click()
            expect(flash).to_be_hidden()
            assert not erreurs["console"] and not erreurs["page"] and not erreurs["reseau"]
        finally:
            context.close()


def test_menu_actions_et_filtre_optgroup(navigateur, reg, tmp_path, monkeypatch):
    """Éprouve `details.menu-actions` (ouverture, Échap, clic extérieur) et la liste avec recherche du courrier."""
    with serveur_piston(reg, tmp_path, monkeypatch, peupler=True) as srv:
        context, page, erreurs = ouvrir_contexte(navigateur, srv.url, srv.jeton)
        try:
            # 1. Menu d'actions sur une annonce retenue
            emp_ret = srv.donnees["retenue"]
            page.goto(f"{srv.url}/annonce/{emp_ret}", wait_until="networkidle")
            menu = page.locator("details.menu-actions").first
            summary = menu.locator("summary")
            summary.click()
            assert menu.get_attribute("open") is not None
            page.keyboard.press("Escape")
            assert menu.get_attribute("open") is None

            # Réouverture puis fermeture par clic extérieur
            summary.click()
            assert menu.get_attribute("open") is not None
            page.locator("h1").first.click()
            assert menu.get_attribute("open") is None

            # 2. Choix de la candidature d'un courrier : liste déroulante avec recherche, groupes gardés
            page.goto(f"{srv.url}/?ensuite=1", wait_until="networkidle")
            with page.expect_navigation():
                page.locator('.liste-volet a', has_text="Suite à votre candidature").first.click()
            choix = page.locator(".choix-candidature .liste-recherche").first
            combo = choix.locator('input[role="combobox"]')
            select = choix.locator('select[name="empreinte"]')
            expect(select).to_be_hidden()
            assert combo.get_attribute("required") is not None and select.get_attribute("required") is None
            combo.click()
            panneau = choix.locator("ul.panneau-liste")
            expect(panneau).to_be_visible()
            assert panneau.locator("li.groupe").count() >= 1           # titres des optgroup repris
            combo.fill("vaudoise")
            expect(panneau.locator('[role="option"]')).to_have_count(1)
            page.keyboard.press("Enter")
            assert select.input_value() == srv.donnees["candidature"]
            assert "Vaudoise" in combo.input_value()
            combo.fill("introuvable-zzzz")
            expect(panneau.locator("li.vide")).to_have_text("Aucun résultat")
            page.keyboard.press("Escape")
            assert select.input_value() == srv.donnees["candidature"]  # le choix d'avant revient
            expect(panneau).to_be_hidden()
            assert not erreurs["console"] and not erreurs["page"] and not erreurs["reseau"]
        finally:
            context.close()


def test_entretien_compositeur_echec_et_dictee(navigateur, reg, tmp_path, monkeypatch):
    """Éprouve `compositeur.js` et `entretien.js` sur /parcours : auto-hauteur, erreur + Modifier ma réponse, dictée simulée."""
    with serveur_piston(reg, tmp_path, monkeypatch, peupler=True) as srv:
        context, page, erreurs = ouvrir_contexte(navigateur, srv.url, srv.jeton)
        try:
            # Simuler le pont natif de dictée avant le chargement de compositeur.js
            page.add_init_script("""
                window.__dicteeMessages = [];
                window.piston = {
                    dictee: { postMessage: (m) => window.__dicteeMessages.push(m) }
                };
            """)
            page.goto(f"{srv.url}/parcours", wait_until="networkidle")

            zone = page.locator("[data-compositeur] textarea")
            btn_dictee = page.locator("[data-dictee]")
            expect(btn_dictee).to_be_visible()

            # 1. Dictée locale simulée : démarrage, insertion partielle/finale, arrêt par Échap, erreur avec lien réglages
            zone.fill("Début :")
            zone.focus()
            btn_dictee.click()
            assert btn_dictee.get_attribute("aria-pressed") == "true"
            page.evaluate("() => window.dicteeRetour({type: 'pret'})")
            assert "J'écoute" in page.locator("[data-dictee-etat]").inner_text()
            page.evaluate("() => window.dicteeRetour({type: 'final', texte: 'hausse de 30 % des conversions'})")
            assert "hausse de 30 % des conversions" in zone.input_value()
            page.evaluate("() => window.dicteeRetour({type: 'fin'})")
            assert btn_dictee.get_attribute("aria-pressed") == "false"

            page.evaluate("() => window.dicteeRetour({type: 'erreur', message: 'micro refusé', reglages: 'micro'})")
            err_d = page.locator("[data-dictee-erreur]")
            expect(err_d).to_be_visible()
            assert "micro refusé" in err_d.inner_text()

            # 2. Envoi qui échoue côté serveur -> message ajouté au fil + erreur avec « Modifier ma réponse »
            page.route(
                "**/parcours/repondre",
                lambda r: r.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps({"ok": False, "erreur": "IA indisponible (test)"}),
                ),
            )
            texte_reponse = "Nous avons gagné 30 % sur le tunnel en 6 mois."
            zone.fill(texte_reponse)
            zone.press("Control+Enter")

            err_fil = page.locator(".erreur-fil")
            expect(err_fil).to_be_visible()
            assert "IA indisponible (test)" in err_fil.inner_text()
            # « Modifier ma réponse » remet le texte intact dans le compositeur et retire l'erreur
            err_fil.locator("button", has_text="Modifier ma réponse").click()
            expect(err_fil).to_be_hidden()
            assert zone.input_value() == texte_reponse
            assert not erreurs["console"] and not erreurs["page"]
        finally:
            context.close()


def test_volet_lateral_parcours_et_focus(navigateur, reg, tmp_path, monkeypatch):
    """Éprouve `Entretien.volet` sur /parcours : ouverture du volet Base, fermeture Échap et restitution du focus."""
    with serveur_piston(reg, tmp_path, monkeypatch, peupler=True) as srv:
        context, page, erreurs = ouvrir_contexte(navigateur, srv.url, srv.jeton)
        try:
            page.goto(f"{srv.url}/parcours", wait_until="networkidle")
            btn = page.locator('[data-ouvrir-volet="volet-base"]').first
            btn.click()
            volet = page.locator("dialog#volet-base")
            expect(volet).to_be_visible()
            assert "Product Manager — Exemple SA" in volet.inner_text()

            page.keyboard.press("Escape")
            expect(volet).to_be_hidden()
            assert page.evaluate("() => document.activeElement && document.activeElement.getAttribute('data-ouvrir-volet') === 'volet-base'")
            assert not erreurs["console"] and not erreurs["page"] and not erreurs["reseau"]
        finally:
            context.close()


def test_zone_depot_fichier_et_postes_proposes(navigateur, reg, tmp_path, monkeypatch):
    """Éprouve `.depot [data-fichier]` (nom du fichier affiché) et `proposerPostes` / `reprendrePoste`."""
    with serveur_piston(reg, tmp_path, monkeypatch, peupler=True) as srv:
        context, page, erreurs = ouvrir_contexte(navigateur, srv.url, srv.jeton)
        try:
            # 1. Zone de dépôt sur /reglages/parcours
            page.goto(f"{srv.url}/reglages/parcours", wait_until="networkidle")
            champ_fichier = page.locator(".depot [data-fichier]").first
            if champ_fichier.count():
                f_tmp = tmp_path / "mon-export.json"
                f_tmp.write_text("{}", encoding="utf-8")
                champ_fichier.set_input_files(str(f_tmp))
                nom_affiche = page.locator(".depot [data-nom-fichier]").first.inner_text()
                assert "mon-export.json" in nom_affiche

            # 2. Postes proposés par l'IA sur /profil/recherche (réponse JSON simulée)
            page.goto(f"{srv.url}/profil/recherche", wait_until="networkidle")
            btn_prop = page.locator("[data-proposer-postes]").first
            if btn_prop.count():
                html_mock = (
                    '<div data-postes-proposes>'
                    '<p class="champ-intro">Proposés</p>'
                    '<ul><li>'
                    '<button type="button" data-ajouter-poste data-intitule="Head of Product" data-variantes="VP Product">Ajouter</button>'
                    '</li></ul>'
                    '<span data-attente hidden></span><span data-erreur hidden></span>'
                    '</div>'
                )
                page.route(
                    "**/profil/postes/proposer",
                    lambda r: r.fulfill(
                        status=200,
                        content_type="application/json",
                        body=json.dumps({"ok": True, "html": html_mock}),
                    ),
                )
                btn_prop.click()
                btn_add = page.locator("[data-ajouter-poste]").first
                expect(btn_add).to_be_visible()
                btn_add.click()
                # Le poste repris apparaît dans le champ lignes juste au-dessus
                valeurs = page.eval_on_selector_all(
                    "[data-champ-lignes] [data-ligne] input",
                    "els => els.map(e => e.value)",
                )
                assert "Head of Product" in valeurs
            assert not erreurs["console"] and not erreurs["page"] and not erreurs["reseau"]
        finally:
            context.close()


SELECTIONNER_JS = """([selecteur, debut, fin]) => {
  const el = document.querySelector(selecteur);
  const doc = el.ownerDocument, r = doc.createRange(), t = el.firstChild;
  r.setStart(t, debut); r.setEnd(t, Math.min(fin, t.length));
  const sel = doc.getSelection(); sel.removeAllRanges(); sel.addRange(r);
  el.dispatchEvent(new MouseEvent("mouseup", {bubbles: true}));
}"""


# Le texte surligné comme passage d'une retouche (API des surlignages), ou None.
SURLIGNE_JS = """() => { const h = CSS.highlights.get("passage-retouche");
  return h && h.size ? [...h].map(r => r.toString()).join(" ") : null; }"""


def test_commenter_un_passage_selectionne_dans_l_apercu(navigateur, reg, tmp_path, monkeypatch):
    """Sélectionner du texte dans l'aperçu PDF (calque de texte) ou Word (cadre) fait paraître « Commenter » ;
    la modale reprend le passage, et le commentaire rejoint la file : une bulle le marque sur l'aperçu, à la
    hauteur du passage, et ouvre son fil ; un commentaire général reste en carte sous l'aperçu."""
    with serveur_piston(reg, tmp_path, monkeypatch, peupler=True) as srv:
        context, page, erreurs = ouvrir_contexte(navigateur, srv.url, srv.jeton)
        try:
            emp = srv.donnees["retenue"]
            page.goto(f"{srv.url}/annonce/{emp}?onglet=dossier&doc=CV.pdf", wait_until="networkidle")
            # Le calque de texte est posé sur l'image, ligne par ligne, à la largeur de la ligne
            ligne = page.locator(".calque-texte span", has_text="Directrice Produit")
            expect(ligne).to_have_count(1)
            boite = ligne.bounding_box()
            image = page.locator(".page-apercu img").first.bounding_box()
            assert boite and image and image["x"] < boite["x"] < image["x"] + image["width"] / 2
            assert 0.1 < boite["width"] / image["width"] < 0.3                   # étirée à la largeur de la ligne
            bouton = page.locator("[data-bouton-commenter]")
            expect(bouton).to_be_hidden()
            page.evaluate(SELECTIONNER_JS, ['.calque-texte span:nth-child(2)', 0, 18])
            expect(bouton).to_be_visible()
            captures = dossier_captures()
            if captures:
                page.screenshot(path=str(captures / "commenter_selection_pdf.png"))
            bouton.click()
            modale = page.locator("#modale-commentaire")
            expect(modale).to_be_visible()
            expect(modale.locator("[data-commentaire-citation]")).to_have_text("Directrice Produit")
            expect(modale.locator("textarea")).to_be_focused()
            modale.locator("textarea").fill("Mets plutôt l'intitulé de l'annonce")
            with page.expect_navigation():
                modale.locator("button.go").click()
            assert "#apercu" in page.url
            attente = page.locator(".carte-retouche.en-attente")
            expect(attente).to_have_count(3)
            expect(attente.last.locator(".puce")).to_have_text("en attente · 3e")
            expect(attente.last.locator(".citation-commentaire")).to_have_text("Directrice Produit")
            expect(page.locator("[data-suivi-retouches]")).to_have_count(1)        # la page suit la file

            # Une bulle par retouche sur un passage du CV (le résultat à valider, deux commentaires), à la hauteur
            # de sa ligne ; le commentaire général reste seul en carte sous l'aperçu
            nouveau = attente.last.get_attribute("id")
            bulles = page.locator(".bulle-retouche")
            expect(bulles).to_have_count(3)
            expect(page.locator(".file-retouches > .carte-retouche:visible")).to_have_count(1)
            expect(page.locator(".file-retouches > .carte-retouche:visible .texte-commentaire")).to_have_text(
                "Plus court : les recruteurs lisent vite")
            bulle = page.locator(f'.bulle-retouche[popovertarget="{nouveau}"]')
            ligne_boite, bulle_boite = ligne.bounding_box(), bulle.bounding_box()
            assert abs((bulle_boite["y"] + bulle_boite["height"] / 2) - (ligne_boite["y"] + ligne_boite["height"] / 2)) < 12
            assert bulle_boite["x"] > image["x"] + image["width"] / 2                # au bord droit de la page
            # Les deux bulles de la même ligne ne se recouvrent pas
            deux = [b.bounding_box() for b in page.locator(".bulle-retouche:not(.en-attente)").all()]
            autre = page.locator(".bulle-retouche.en-attente").all()
            boites = deux + [b.bounding_box() for b in autre]
            meme_ligne = [b for b in boites if abs(b["y"] - boites[0]["y"]) < 5]
            xs = sorted(b["x"] for b in meme_ligne)
            assert all(x2 - x1 >= meme_ligne[0]["width"] for x1, x2 in zip(xs, xs[1:]))
            # Survoler la bulle surligne son passage, au caractère près ; la quitter l'efface
            fil = page.locator(f"#{nouveau}")
            expect(fil).to_be_hidden()
            bulle.hover()
            assert page.evaluate(SURLIGNE_JS) == "Directrice Produit"
            page.mouse.move(0, 0)
            assert page.evaluate(SURLIGNE_JS) is None
            # La bulle ouvre le fil à côté d'elle et surligne le passage tant qu'il est ouvert ; Échap le ferme
            bulle.click()
            expect(fil).to_be_visible()
            expect(fil.locator(".texte-commentaire")).to_have_text("Mets plutôt l'intitulé de l'annonce")
            page.mouse.move(0, 0)
            assert page.evaluate(SURLIGNE_JS) == "Directrice Produit"
            fil_boite = fil.bounding_box()
            assert fil_boite["x"] >= 0 and fil_boite["x"] + fil_boite["width"] <= page.viewport_size["width"]
            if captures:
                page.screenshot(path=str(captures / "fil_retouche_bulle.png"))
            page.keyboard.press("Escape")
            expect(fil).to_be_hidden()
            page.wait_for_function(f"({SURLIGNE_JS})() === null")       # l'événement de fermeture suit

            # Cliquer ailleurs ou Échap cache le bouton
            page.evaluate(SELECTIONNER_JS, ['.calque-texte span:nth-child(1)', 0, 7])
            expect(bouton).to_be_visible()
            page.keyboard.press("Escape")
            expect(bouton).to_be_hidden()

            # La file avance : le premier commentaire part (indicateur), puis son résultat remonte en tête, non lu
            from jobsearch import retouches
            premier = retouches.file_affichee(retouches.du_dossier(reg, emp))["attente"][0]["id"]
            retouches.suivante(reg, emp)
            expect(page.locator(".bulle-retouche.en-cours .spinner")).to_be_visible(timeout=12000)   # sur sa bulle
            expect(page.locator(".carte-retouche.en-attente")).to_have_count(2)
            reg.cx.execute("UPDATE retouches SET etat='a_valider', fini_le=?, resume='Fait.', version_avant='x' WHERE id=?",
                           (retouches.maintenant(), premier))
            reg.cx.execute("UPDATE dossiers SET etat='pret', etape=NULL WHERE empreinte=?", (emp,))
            reg.commit()
            tete = page.locator(".file-retouches > .carte-retouche").first
            expect(tete).to_have_id(f"retouche-{premier}", timeout=12000)
            expect(tete.locator("[data-non-lu]")).to_have_count(1)            # le fil est fermé : la pilule y attend
            expect(tete).to_have_class("carte carte-retouche non-lue")
            # Le fil s'ouvre déplié depuis sa bulle, pleine tant qu'il reste à trancher : le résultat est lu
            bulle = page.locator(f'.bulle-retouche[popovertarget="retouche-{premier}"]')
            expect(bulle).to_have_class("bulle-retouche a-voir")
            bulle.click()
            expect(tete.locator("details.detail-retouche")).to_have_attribute("open", "")
            expect(tete.locator("button[name=decision][value=garder]")).to_be_visible()
            expect(tete.locator("[data-non-lu]")).to_have_count(0)
            expect(bulle).to_have_class("bulle-retouche a-voir")
            tete.locator(".fermer-fil").click()
            expect(tete).to_be_hidden()
            for _ in range(20):                                            # la lecture part en arrière-plan
                if retouches.lire(reg, premier)["lu_le"]:
                    break
                page.wait_for_timeout(100)
            assert retouches.lire(reg, premier)["lu_le"]

            # Pendant une saisie dans une modale, la page ne se recharge pas : elle attend qu'on la ferme
            page.locator('[data-ouvrir-modale="modale-commentaire-general"]').click()
            general = page.locator("#modale-commentaire-general")
            general.locator("textarea").fill("Plus sobre")
            retouches.suivante(reg, emp)
            page.wait_for_timeout(5000)
            expect(general).to_be_visible()
            expect(general.locator("textarea")).to_have_value("Plus sobre")
            general.locator("[data-fermer-modale]").click()
            expect(page.locator(".carte-retouche[aria-busy=true] .spinner")).to_be_visible(timeout=12000)

            # Le Word converti, dans son cadre : la sélection s'y mesure aussi
            page.goto(f"{srv.url}/annonce/{emp}?onglet=dossier&doc=CV.docx", wait_until="networkidle")
            cadre = page.frame_locator("iframe[data-commenter]")
            cadre.locator("main.feuille").evaluate(                 # le modèle livré est vide : un paragraphe
                "m => { const p = m.ownerDocument.createElement('p'); p.textContent = 'Directrice Produit'; m.append(p); }")
            premier = cadre.locator("main.feuille p").first
            premier.evaluate("""el => { const r = el.ownerDocument.createRange(); r.selectNodeContents(el);
              const s = el.ownerDocument.getSelection(); s.removeAllRanges(); s.addRange(r);
              el.dispatchEvent(new MouseEvent("mouseup", {bubbles: true})); }""")
            expect(bouton).to_be_visible()
            bouton.click()
            expect(page.locator("#modale-commentaire [data-commentaire-citation]")).to_have_text("Directrice Produit")
            assert page.locator("#modale-commentaire [data-commentaire-piece]").input_value() == "cv"
            assert not erreurs["console"] and not erreurs["page"] and not erreurs["reseau"], erreurs
        finally:
            context.close()


def test_modifier_le_cv_a_la_main(navigateur, reg, tmp_path, monkeypatch):
    """Un onglet par document et un seul « Télécharger » ; le CV s'affiche dans l'éditeur et s'écrit directement :
    chaque modification s'enregistre seule (les lignes non touchées telles quelles), Entrée ajoute une puce, « Gras »
    met en gras ; ce qui reste à enregistrer part quand on quitte la page ; « Retravailler avec l'IA » confie le
    paragraphe à la file des retouches."""
    import time
    from jobsearch import dossier, retouches
    from jobsearch.web import app as appmod
    monkeypatch.setattr(dossier, "rendre_plus_tard", lambda emp, delai=None: None)   # Word et PDF : hors sujet ici
    with serveur_piston(reg, tmp_path, monkeypatch, peupler=True) as srv:
        context, page, erreurs = ouvrir_contexte(navigateur, srv.url, srv.jeton)
        try:
            emp = srv.donnees["retenue"]
            cv_md = tmp_path / "dossiers" / "arc-lemanique-tech" / "CV.md"
            avant = cv_md.read_text(encoding="utf-8")

            def a_la_fin(locator):                 # le curseur en fin de paragraphe (Fin ne le fait pas sur Mac)
                locator.click()
                locator.evaluate("""el => { const r = el.ownerDocument.createRange(); r.selectNodeContents(el);
                  r.collapse(false); const s = el.ownerDocument.getSelection(); s.removeAllRanges(); s.addRange(r); }""")

            def cv_devient(attendu):
                for _ in range(50):
                    if cv_md.read_text(encoding="utf-8") == attendu:
                        return
                    time.sleep(0.1)
                assert cv_md.read_text(encoding="utf-8") == attendu

            page.goto(f"{srv.url}/annonce/{emp}?onglet=dossier", wait_until="networkidle")
            onglets = page.locator(".onglets-docs a")
            expect(onglets).to_have_text(["CV", "Lettre de motivation"])
            expect(onglets.first).to_have_attribute("aria-current", "page")
            expect(page.get_by_text("Plein écran")).to_have_count(0)
            telecharger = page.locator(".actions-documents .bouton-ajout")
            expect(telecharger).to_have_text("Télécharger")
            telecharger.click()
            expect(page.locator("#menu-telecharger .element-menu")).to_have_text(["PDF", "Word (.docx)", "Tout le dossier (.zip)"])
            page.keyboard.press("Escape")

            # Le CV s'écrit directement, sans mode à ouvrir ; chaque modification s'enregistre seule
            cadre = page.frame_locator("iframe[data-editeur]")
            puce = cadre.locator("li").first
            expect(puce).to_have_text("Piloté la stratégie produit d'une équipe de six personnes")
            hauteur = page.locator("iframe[data-editeur]").bounding_box()["height"]
            contenu = cadre.locator("body").evaluate("b => b.getBoundingClientRect().height")
            assert abs(hauteur - contenu) < 2, (hauteur, contenu)      # le cadre à la hauteur de la page, sans vide
            a_la_fin(puce)
            page.keyboard.type(" et du design")
            etat = page.locator("[data-etat-edition]")
            expect(etat).to_have_text("Enregistré", timeout=8000)
            un = avant.replace("six personnes\n", "six personnes et du design\n")
            cv_devient(un)
            page.keyboard.press("Enter")
            page.keyboard.type("Lancé deux produits")
            expect(cadre.locator("li")).to_have_count(2)
            # Gras : le mot sélectionné
            cadre.locator("li").last.evaluate("""li => { const r = li.ownerDocument.createRange(); const t = li.firstChild;
              r.setStart(t, 0); r.setEnd(t, 5); const s = li.ownerDocument.getSelection(); s.removeAllRanges(); s.addRange(r); }""")
            gras = page.locator("[data-gras]")
            gras.click()
            expect(gras).to_have_attribute("aria-pressed", "true")
            expect(etat).to_have_text("Enregistré", timeout=8000)
            deux = un.replace("et du design\n", "et du design\n- **Lancé** deux produits\n")
            cv_devient(deux)
            captures = dossier_captures()
            if captures:
                page.screenshot(path=str(captures / "editeur_cv.png"), full_page=True)
            [manuelle] = [r for r in retouches.du_dossier(reg, emp) if r["etat"] == "manuelle"]
            assert manuelle["resume"] == "2 lignes changées"                  # une séance, une entrée

            # Quitter la page juste après avoir écrit : ce qui reste part quand même
            a_la_fin(cadre.locator("li").last)
            page.keyboard.type(" en 2024")
            page.locator(".onglets-docs a", has_text="Lettre de motivation").click()
            page.wait_for_url("**doc=lettre**")
            cv_devient(deux.replace("deux produits\n", "deux produits en 2024\n"))

            # Retravailler avec l'IA le paragraphe où l'on écrit : sans consigne, il part dans la file
            page.goto(f"{srv.url}/annonce/{emp}?onglet=dossier", wait_until="networkidle")
            cadre.locator("li").last.click()
            retravailler = page.locator("[data-retravailler]")
            expect(retravailler).to_be_enabled()
            retravailler.click()
            modale = page.locator("#modale-retravailler")
            expect(modale).to_be_visible()
            expect(modale.locator("[data-retravailler-citation]")).to_have_text("Lancé deux produits en 2024")
            with page.expect_navigation():
                modale.locator("button.go").click()
            expect(page.locator("[data-flash-message]")).to_contain_text("Paragraphe confié à l'IA")
            attente = retouches.file_affichee(retouches.du_dossier(reg, emp))["attente"]
            assert attente[-1]["commentaires"] == [{"passage": "Lancé deux produits en 2024", "texte": appmod.RETRAVAILLER}]
            assert not erreurs["console"] and not erreurs["page"] and not erreurs["reseau"], erreurs
        finally:
            context.close()


def test_bulle_surligne_son_passage_dans_l_editeur(navigateur, reg, tmp_path, monkeypatch):
    """Dans l'éditeur du CV (le Word dans son cadre), survoler une bulle surligne son passage, au caractère près,
    sans toucher au document : rien ne s'enregistre ; son fil ouvert le garde surligné."""
    from jobsearch import dossier, retouches
    monkeypatch.setattr(dossier, "rendre_plus_tard", lambda emp, delai=None: None)
    with serveur_piston(reg, tmp_path, monkeypatch, peupler=True) as srv:
        emp = srv.donnees["retenue"]
        context, page, erreurs = ouvrir_contexte(navigateur, srv.url, srv.jeton)
        try:
            cv_md = tmp_path / "dossiers" / "arc-lemanique-tech" / "CV.md"
            avant = cv_md.read_text(encoding="utf-8")
            page.goto(f"{srv.url}/annonce/{emp}?onglet=dossier", wait_until="networkidle")
            cadre = page.locator("iframe[data-editeur]")
            bulles = page.locator(".apercu-edition .bulle-retouche")
            expect(bulles.first).to_be_visible()
            surligne = lambda: cadre.evaluate("f => (" + SURLIGNE_JS.replace("CSS.", "f.contentWindow.CSS.") + ")()")
            for bulle in bulles.all():
                carte = page.locator("#" + bulle.get_attribute("popovertarget"))
                passages = json.loads(carte.get_attribute("data-passages"))
                bulle.hover()
                texte = surligne()
                assert texte and any(texte in p for p in passages), (texte, passages)
                # Sur la page, à la hauteur de sa bulle
                haut = cadre.evaluate("""f => { const h = f.contentWindow.CSS.highlights.get("passage-retouche");
                  return [...h][0].getBoundingClientRect().top + f.getBoundingClientRect().top; }""")
                b = bulle.bounding_box()
                assert abs(haut - (b["y"] + b["height"] / 2)) < 40, (haut, b)
                page.mouse.move(0, 0)
                assert surligne() is None
                bulle.click()
                expect(carte).to_be_visible()
                page.mouse.move(0, 0)
                assert surligne() == texte
                captures = dossier_captures()
                if captures:
                    page.screenshot(path=str(captures / "surlignage_editeur.png"))
                page.keyboard.press("Escape")
                expect(carte).to_be_hidden()
                page.wait_for_timeout(100)                                    # l'événement de fermeture suit
                assert surligne() is None
            # La règle du surlignage est ajoutée au cadre, sans rien changer au document
            assert cadre.evaluate("f => !!f.contentDocument.getElementById('surlignage-retouche')")
            assert cadre.evaluate("f => f.contentDocument.querySelectorAll('.passage-marque').length") == 0
            page.wait_for_timeout(1500)
            assert page.locator("[data-etat-edition]").text_content() == "Enregistré automatiquement"
            assert cv_md.read_text(encoding="utf-8") == avant
            assert not [r for r in retouches.du_dossier(reg, emp) if r["etat"] == "manuelle"]
            assert not erreurs["console"] and not erreurs["page"] and not erreurs["reseau"], erreurs
        finally:
            context.close()


def test_fil_d_une_bulle_visible_quand_aucune_carte_ne_reste(navigateur, reg, tmp_path, monkeypatch):
    """Toutes les retouches ont leur bulle : la liste sous l'aperçu est vide, et le fil ouvert depuis une bulle se
    voit quand même (il y reste rangé : la masquer le masquait)."""
    with serveur_piston(reg, tmp_path, monkeypatch, peupler=True) as srv:
        emp = srv.donnees["retenue"]
        reg.cx.execute("DELETE FROM retouches WHERE empreinte=? AND COALESCE(passage, '') = '' AND etat='en_attente'", (emp,))
        reg.commit()
        context, page, erreurs = ouvrir_contexte(navigateur, srv.url, srv.jeton)
        try:
            page.goto(f"{srv.url}/annonce/{emp}?onglet=dossier&doc=CV.pdf", wait_until="networkidle")
            expect(page.locator(".bulle-retouche")).to_have_count(2)
            expect(page.locator(".file-retouches > .carte-retouche:visible")).to_have_count(0)
            for bulle in page.locator(".bulle-retouche").all():
                bulle.click()
                fil = page.locator("#" + bulle.get_attribute("popovertarget"))
                expect(fil).to_be_visible()
                expect(fil.locator(".texte-commentaire").first).to_be_visible()
                page.keyboard.press("Escape")
                expect(fil).to_be_hidden()
            assert not erreurs["console"] and not erreurs["page"] and not erreurs["reseau"], erreurs
        finally:
            context.close()


def test_signaler_accord_element_apercu_et_envoi(navigateur, reg, tmp_path, monkeypatch):
    """Le volet « Signaler » : l'accord une seule fois ; le choix, toute la page ou un élément (le volet se ferme le
    temps du clic, Échap revient au choix) ; la capture anonymisée montrée dans le formulaire ; l'aperçu de ce qui
    part ; l'envoi au relais (simulé), avec la capture, puis le lien de l'issue publiée."""
    import base64
    import json as json_mod
    from jobsearch import signalement
    recues = []

    def relais(requete):
        recues.append(json_mod.loads(requete.content))
        return httpx.Response(201, json={"numero": 42, "url": "https://github.com/exemple/projet/issues/42"})
    monkeypatch.setattr(signalement, "_client", lambda: httpx.Client(transport=httpx.MockTransport(relais)))
    with serveur_piston(reg, tmp_path, monkeypatch, peupler=True) as srv:
        context, page, erreurs = ouvrir_contexte(navigateur, srv.url, srv.jeton)
        # GitHub n'est jamais contacté : la page de l'issue, si elle s'ouvrait, est servie vide.
        context.route("https://github.com/**", lambda r: r.fulfill(status=200, content_type="text/html", body="<p>GitHub</p>"))
        anonymisations = []
        page.on("request", lambda r: anonymisations.append(r.post_data_json) if r.url.endswith("/signalement/anonymiser") else None)
        try:
            page.goto(f"{srv.url}/offres", wait_until="networkidle")
            # Une requête en échec, relevée pour le signalement (sans être une erreur de la page).
            page.evaluate("() => fetch('/api/nexiste-pas').catch(() => {})")
            page.locator(".pied-menu [data-ouvrir-signalement]").click()
            volet = page.locator("dialog#signalement")
            expect(volet).to_be_visible()
            accord = volet.locator('[data-etape="accord"]')
            expect(accord).to_be_visible()
            expect(accord).to_contain_text("Tu vas nous transmettre des informations, anonymisées.")
            accord.locator("button.go").click()

            # Le choix : un élément précis. Le volet se ferme, la consigne dit quoi faire ; Échap revient au choix.
            choix = volet.locator('[data-etape="choix"]')
            expect(choix).to_be_visible()
            expect(choix.locator("input[value=page]")).to_be_checked()
            choix.locator("label.carte-choix", has_text="Un élément précis").click()
            expect(choix.locator("button.go")).to_have_text("Choisir l'élément sur la page")
            choix.locator("button.go").click()
            expect(volet).to_be_hidden()
            expect(page.locator(".bandeaux-page .bandeau.info")).to_contain_text("le cadre vert montre l'élément")
            page.keyboard.press("Escape")
            expect(choix).to_be_visible()
            choix.locator("button.go").click()
            expect(volet).to_be_hidden()
            page.locator("main h1").first.hover()
            expect(page.locator(".reperage-signalement")).to_be_visible()
            page.locator("main h1").first.click()
            saisie = volet.locator('[data-etape="saisie"]')
            expect(saisie).to_be_visible()
            assert "/offres" in page.url
            expect(saisie.locator("[data-element-choisi]")).to_contain_text("Élément : titre « ")
            expect(page.locator(".reperage-signalement")).to_have_count(0)
            expect(saisie.locator("[data-resume-erreurs]")).to_contain_text("relevé")

            # La capture : dessinée, montrée, gardée par le serveur jusqu'à l'envoi.
            image = saisie.locator("[data-capture-image]")
            expect(image).to_be_visible()
            assert image.evaluate("i => i.complete && i.naturalWidth") >= 1280
            expect(saisie.locator("[data-capture-attente]")).to_be_hidden()
            expect(saisie.locator("[data-capture-legende]")).to_contain_text("anonymisée")
            assert anonymisations and "textes" in anonymisations[-1]
            assert not any("nexiste" in t for t in anonymisations[-1]["textes"])
            saisie.locator('input[name="titre"]').fill("Trier plus vite")
            saisie.locator('textarea[name="description"]').fill("Écrire à camille@example.ch pour en parler.")
            saisie.locator("label.puce-canton", has_text="Une amélioration").click()

            # « Voir ce qui part » : le texte anonymisé, suivi tant que le repli est ouvert.
            saisie.locator("[data-apercu] summary").click()
            corps = saisie.locator("[data-apercu-corps]")
            expect(corps).to_have_value(re.compile("Élément montré"))
            texte = corps.input_value()
            assert "camille@example.ch" not in texte and "{EMAIL}" in texte
            assert "`/offres`" in texte and "/api/nexiste-pas" not in texte and "Requêtes en échec" in texte
            assert "### Capture" in texte and "sans compte" in texte
            expect(saisie.locator("[data-apercu-titre]")).to_have_value("Amélioration : Trier plus vite")
            saisie.locator('input[name="titre"]').fill("Trier encore plus vite")
            expect(saisie.locator("[data-apercu-titre]")).to_have_value("Amélioration : Trier encore plus vite")

            # « Changer » : toute la page, une nouvelle capture ; sans capture jointe, pas de section.
            saisie.locator("[data-changer-portee]").click()
            choix.locator("label.carte-choix", has_text="Toute la page").click()
            expect(choix.locator("button.go")).to_have_text("Continuer")
            choix.locator("button.go").click()
            expect(saisie.locator("[data-element-choisi]")).to_have_text("Toute la page")
            expect(image).to_be_visible()
            saisie.locator("[data-capture-choix] label").click()
            expect(saisie.locator('input[name="capture"]')).not_to_be_checked()
            expect(corps).not_to_have_value(re.compile("### Capture"))
            expect(corps).to_have_value(re.compile("Portée : toute la page"))
            saisie.locator("[data-capture-choix] label").click()
            expect(corps).to_have_value(re.compile("### Capture"))

            # « Envoyer » : le relais reçoit le signalement anonymisé et la capture ; le lien de l'issue s'affiche.
            saisie.locator("button.go").click()
            envoye = volet.locator('[data-etape="envoye"]')
            expect(envoye).to_be_visible()
            lien = envoye.locator("[data-lien-issue]")
            expect(lien).to_have_text("voir le signalement n°\u00a042 sur GitHub")
            assert lien.get_attribute("href") == "https://github.com/exemple/projet/issues/42"
            assert lien.get_attribute("target") == "_blank"
            assert len(recues) == 1
            charge = recues[0]
            assert charge["titre"] == "Amélioration : Trier encore plus vite" and charge["etiquette"] == "enhancement"
            assert base64.b64decode(charge["capture"]).startswith(b"\x89PNG") and "camille@example.ch" not in charge["corps"]

            # Fermer puis rouvrir : plus d'accord à donner, on repart du choix, formulaire vide.
            envoye.locator("button.go").click()
            expect(volet).to_be_hidden()
            page.reload(wait_until="networkidle")
            page.locator(".pied-menu [data-ouvrir-signalement]").click()
            expect(volet.locator('[data-etape="choix"]')).to_be_visible()
            # Seule erreur de la console : le 404 provoqué plus haut.
            assert all("404" in m for m in erreurs["console"]) and not erreurs["page"]
        finally:
            context.close()


def test_signaler_probleme_systeme_note_facultative(navigateur, reg, tmp_path, monkeypatch):
    """« Signaler le problème » d'un démarrage en échec : la modale (fond assombri), après l'accord, ne demande
    qu'une note facultative ; ni choix, ni titre, ni genre, ni capture. Le titre vient de l'erreur ; envoyé sans
    note. Rouverte depuis le menu, la modale reprend le signalement libre, au choix."""
    import json as json_mod
    from jobsearch import signalement
    from jobsearch.web import app as appmod
    recues = []

    def relais(requete):
        recues.append(json_mod.loads(requete.content))
        return httpx.Response(201, json={"numero": 7, "url": "https://github.com/exemple/projet/issues/7"})
    monkeypatch.setattr(signalement, "_client", lambda: httpx.Client(transport=httpx.MockTransport(relais)))
    a = {"en_cours": False, "premiere": False, "fini": False, "erreur": "import refusé par WSL : HCS_E_SERVICE_NOT_AVAILABLE",
         "etape_echouee": "Téléchargement d'Ubuntu et création de la machine virtuelle", "pourcentage": 10,
         "reste_min": 0, "detail": None, "ecoule_min": 0, "depasse": False, "bloquee": False, "etapes": []}
    monkeypatch.setattr(appmod, "_demarrage_vm", lambda: a)
    with serveur_piston(reg, tmp_path, monkeypatch, peupler=True) as srv:
        context, page, erreurs = ouvrir_contexte(navigateur, srv.url, srv.jeton)
        try:
            page.goto(f"{srv.url}/demarrage", wait_until="networkidle")
            page.locator("main button", has_text="Signaler le problème").click()
            modale = page.locator("dialog#signalement")
            expect(modale).to_be_visible()
            assert "modale" in modale.get_attribute("class") and "volet" not in modale.get_attribute("class")
            expect(modale.locator("#signalement-titre")).to_have_text("Signaler le problème", use_inner_text=True)
            modale.locator('[data-etape="accord"] button.go').click()

            saisie = modale.locator('[data-etape="saisie"]')
            expect(saisie).to_be_visible()
            expect(modale.locator('[data-etape="choix"]')).to_be_hidden()
            for cache in ('input[name="titre"]', 'input[name="genre"]', "[data-capture-image]", "[data-capture-attente]",
                          'input[name="capture"]', "[data-changer-portee]"):
                expect(saisie.locator(cache).first).to_be_hidden()
            note = saisie.locator('textarea[name="description"]')
            expect(note).to_be_focused()
            expect(saisie.locator('label[for="signalement-champ-description"]')).to_have_text("Une note (facultatif)", use_inner_text=True)

            saisie.locator("[data-apercu] summary").click()
            titre = "Erreur : La machine virtuelle n'a pas démarré (téléchargement d'Ubuntu et création de la machine virtuelle)"
            expect(saisie.locator("[data-apercu-titre]")).to_have_value(titre)
            expect(saisie.locator("[data-apercu-corps]")).not_to_have_value(re.compile("### Capture"))

            saisie.locator("button.go").click()                       # sans note
            expect(modale.locator('[data-etape="envoye"]')).to_be_visible()
            assert len(recues) == 1 and recues[0]["titre"] == titre and recues[0]["etiquette"] == "bug"
            assert recues[0]["capture"] is None and "_(aucune)_" in recues[0]["corps"]

            # Le menu rouvre le signalement libre : le choix, le titre de la modale d'origine.
            modale.locator('[data-etape="envoye"] button.go').click()
            expect(modale).to_be_hidden()
            page.goto(f"{srv.url}/offres", wait_until="networkidle")
            page.locator(".pied-menu [data-ouvrir-signalement]").click()
            expect(modale.locator('[data-etape="choix"]')).to_be_visible()
            expect(modale.locator("#signalement-titre")).to_have_text("Signaler", use_inner_text=True)
            assert not erreurs["page"]
        finally:
            context.close()


def test_connexion_ia_grisee_tant_que_la_vm_ne_tourne_pas(navigateur, reg, tmp_path, monkeypatch):
    """La VM en échec : le bandeau du haut, sans croix, propose « Relancer » ; les boutons de connexion à l'IA sont
    grisés, et un clic ouvre la modale qui dit pourquoi, sans « Réessayer » ni connexion lancée."""
    from jobsearch.web import app as appmod
    a = {"en_cours": False, "premiere": False, "fini": False, "erreur": "le démarrage s'est interrompu",
         "etape_echouee": "Téléchargement d'Ubuntu et création de la machine virtuelle", "pourcentage": 10,
         "reste_min": 0, "detail": None, "ecoule_min": 0, "depasse": False, "bloquee": False, "etapes": []}
    monkeypatch.setattr(appmod, "_demarrage_vm", lambda: a)
    monkeypatch.setattr(appmod, "etats_fournisseurs",                   # aucune IA connectée
                        lambda: [dict(f, etat={"installe": True}) for f in appmod.moteur_mod.FOURNISSEURS])
    with serveur_piston(reg, tmp_path, monkeypatch, peupler=True) as srv:
        context, page, erreurs = ouvrir_contexte(navigateur, srv.url, srv.jeton)
        try:
            demandes = []
            page.on("request", lambda r: demandes.append(r.url) if "/ia/connexion/" in r.url else None)
            page.goto(f"{srv.url}/ia", wait_until="networkidle")
            bandeau = page.locator("main > .bandeau-vm")
            expect(bandeau).to_be_visible()
            expect(bandeau).to_contain_text("La machine virtuelle n'a pas démarré")
            expect(bandeau.locator("[data-fermer-bandeau]")).to_have_count(0)
            expect(bandeau.locator("button", has_text="Relancer")).to_be_visible()
            bouton = page.locator("main [data-connexion-ia]").first
            expect(bouton).to_have_attribute("aria-disabled", "true")
            bouton.click(force=True)                                    # grisé, mais le clic reste possible
            modale = page.locator("#modale-ia")
            expect(modale).to_be_visible()
            expect(modale.locator("[data-titre-echec]")).to_have_text("Pas encore possible")
            expect(modale.locator("[data-message-echec]")).to_contain_text("relance-la depuis le bandeau")
            expect(modale.locator("[data-reessayer]")).to_be_hidden()
            modale.locator("[data-annuler]").click()
            expect(modale).to_be_hidden()
            assert not any("/demarrer" in u for u in demandes)
            assert not erreurs["page"]
        finally:
            context.close()


def test_connexion_ia_tentatives_annulation_et_reessayer(navigateur, reg, tmp_path, monkeypatch):
    """Modale de connexion (`_connexion_ia.html`) : une relance juste après « Annuler » attend la fin de
    l'annulation, une réponse tardive de l'essai annulé n'écrase pas le nouveau lien, le code part avec
    sa tentative, et « Réessayer » demande une nouvelle tentative avec un lien et un champ vides."""
    lien_a, lien_b = "https://exemple.invalid/essai-a", "https://exemple.invalid/essai-b"
    vus, retenues, etat = [], {"etat": [], "annuler": []}, {"v": {}, "retenir": False}
    reponses = iter([{"etat": "attente_code", "tentative": "t1", "url": lien_a},
                     {"etat": "attente_code", "tentative": "t2", "url": lien_b},
                     {"etat": "preparation", "tentative": "t3"}])

    def json_(route, corps):
        route.fulfill(status=200, content_type="application/json", body=json.dumps(corps))

    def demarrer(route):
        vus.append("demarrer" + (" nouvelle" if "nouvelle=1" in route.request.url else ""))
        etat["v"] = next(reponses)
        json_(route, etat["v"])

    def suivi(route):
        if etat["retenir"]:
            retenues["etat"].append(route)
        else:
            json_(route, etat["v"])

    def annuler(route):
        vus.append("annuler " + ("t1" if "t1" in (route.request.post_data or "") else "?"))
        retenues["annuler"].append(route)

    def code(route):
        donnees = route.request.post_data or ""
        vus.append("code " + ("t2" if "t2" in donnees else "?") + (" nouveau" if "nouveau-code" in donnees else ""))
        etat["v"] = {"etat": "echec", "tentative": "t2", "cause": "code_refuse",
                     "message": "Claude a refusé ce code. Clique « Réessayer ».", "detail": "OAuth error: Invalid code"}
        json_(route, dict(etat["v"], accepte=True))

    with serveur_piston(reg, tmp_path, monkeypatch, peupler=True) as srv:
        context, page, erreurs = ouvrir_contexte(navigateur, srv.url, srv.jeton)
        try:
            page.route("**/ia/connexion/*/demarrer*", demarrer)
            page.route("**/ia/connexion/etat", suivi)
            page.route("**/ia/connexion/annuler", annuler)
            page.route("**/ia/connexion/code", code)
            page.goto(f"{srv.url}/ia", wait_until="networkidle")
            modale = page.locator("dialog#modale-ia")
            lien = modale.locator("[data-pour=attente_code] [data-lien-connexion]")
            champ = modale.locator("#code-ia")

            page.evaluate("() => window.ouvrirConnexionIA('claude', 'Claude')")
            expect(lien).to_have_attribute("href", lien_a)
            champ.fill("vieux-code")
            etat["retenir"] = True                       # un suivi de l'essai A restera en route
            for _ in range(40):
                if retenues["etat"]:
                    break
                page.wait_for_timeout(100)
            assert retenues["etat"], "aucun suivi de l'essai A"

            modale.locator("[data-annuler]").click()
            expect(modale).to_be_hidden()
            page.evaluate("() => window.ouvrirConnexionIA('claude', 'Claude')")      # relance immédiate
            expect(modale).to_be_visible()
            page.wait_for_timeout(300)
            assert vus == ["demarrer", "annuler t1"]     # la relance attend la fin de l'annulation
            assert champ.input_value() == "" and lien.get_attribute("href") == "#"
            retenues["annuler"].pop().fulfill(status=200, content_type="application/json",
                                              body=json.dumps({"etat": "annulee", "tentative": "t1"}))
            expect(lien).to_have_attribute("href", lien_b)
            assert vus == ["demarrer", "annuler t1", "demarrer"]

            etat["retenir"] = False                      # la réponse tardive de l'essai A arrive
            for r in retenues["etat"]:
                json_(r, {"etat": "attente_code", "tentative": "t1", "url": lien_a})
            page.wait_for_timeout(300)
            expect(lien).to_have_attribute("href", lien_b)

            champ.fill("nouveau-code")
            modale.locator("[data-form-code] button[type=submit]").click()
            expect(modale.locator("[data-message-echec]")).to_have_text("Claude a refusé ce code. Clique « Réessayer ».")
            expect(modale.locator("[data-detail-echec]")).to_have_text("Message reçu : OAuth error: Invalid code")
            assert "code t2 nouveau" in vus

            modale.locator("[data-reessayer]").click()
            expect(modale.locator("[data-pour=preparation]")).to_be_visible()
            assert vus[-1] == "demarrer nouvelle" and vus.count("code t2 nouveau") == 1
            assert champ.input_value() == "" and lien.get_attribute("href") == "#"
            assert not modale.locator("[data-detail-echec]").inner_text()
            assert not erreurs["console"] and not erreurs["page"], erreurs
        finally:
            context.close()


def test_connexion_ia_copier_le_lien(navigateur, reg, tmp_path, monkeypatch):
    """Modale de connexion (`_connexion_ia.html`) : « Copier le lien » met l'adresse de connexion dans le
    presse-papiers (quand le navigateur ne s'ouvre pas, elle se colle à la main), par l'API de la page ou, sans
    elle, par un champ caché ; un lien pas encore reçu ne copie rien, et une nouvelle tentative efface le retour."""
    lien_ok = "https://exemple.invalid/connexion?code=true&state=abc"
    etats = iter([{"etat": "preparation", "tentative": "t1"},
                  {"etat": "attente_code", "tentative": "t2", "url": lien_ok},
                  {"etat": "attente_appareil", "tentative": "t3", "url": lien_ok, "code": "ABCD-EFGH"}])
    courant = {"v": {}}

    def demarrer(route):
        courant["v"] = next(etats)
        route.fulfill(status=200, content_type="application/json", body=json.dumps(courant["v"]))

    def suivi(route):
        route.fulfill(status=200, content_type="application/json", body=json.dumps(courant["v"]))

    with serveur_piston(reg, tmp_path, monkeypatch, peupler=True) as srv:
        context, page, erreurs = ouvrir_contexte(navigateur, srv.url, srv.jeton)
        try:
            context.grant_permissions(["clipboard-read", "clipboard-write"], origin=srv.url)
            page.route("**/ia/connexion/*/demarrer*", demarrer)
            page.route("**/ia/connexion/etat", suivi)
            page.route("**/ia/connexion/annuler", lambda r: r.fulfill(
                status=200, content_type="application/json", body=json.dumps({"etat": "annulee"})))
            page.goto(f"{srv.url}/ia", wait_until="networkidle")
            modale = page.locator("dialog#modale-ia")
            bloc = modale.locator("[data-pour=attente_code]")
            retour = bloc.locator("[data-lien-copie]")

            # Lien pas encore reçu : le bouton ne copie rien.
            page.evaluate("() => window.ouvrirConnexionIA('claude', 'Claude')")
            expect(modale.locator("[data-pour=preparation]")).to_be_visible()
            page.evaluate("() => navigator.clipboard.writeText('avant')")
            page.evaluate("() => document.querySelector('[data-pour=attente_code] [data-copier-lien]').click()")
            assert retour.inner_text() == "" and page.evaluate("() => navigator.clipboard.readText()") == "avant"
            modale.locator("[data-annuler]").click()

            # Mode « code » : l'adresse entière part dans le presse-papiers.
            page.evaluate("() => window.ouvrirConnexionIA('claude', 'Claude')")
            expect(bloc.locator("[data-lien-connexion]")).to_have_attribute("href", lien_ok)
            bouton = bloc.locator("[data-copier-lien]")
            expect(bouton).to_be_visible()
            bouton.click()
            expect(retour).to_have_text("Lien copié : colle-le dans ton navigateur.")
            assert page.evaluate("() => navigator.clipboard.readText()") == lien_ok
            modale.locator("[data-annuler]").click()

            # Mode « appareil », sans l'API du presse-papiers (vue web) : copie par un champ caché, retiré ensuite.
            page.evaluate("() => Object.defineProperty(navigator, 'clipboard', {value: undefined, configurable: true})")
            page.evaluate("() => window.ouvrirConnexionIA('codex', 'Codex')")
            appareil = modale.locator("[data-pour=attente_appareil]")
            expect(appareil.locator("[data-lien-connexion]")).to_have_attribute("href", lien_ok)
            assert bloc.locator("[data-lien-copie]").inner_text() == ""     # vidé à la nouvelle tentative
            appareil.locator("[data-copier-lien]").click()
            expect(appareil.locator("[data-lien-copie]")).to_have_text(re.compile(r"^(Lien copié|La copie n'a pas marché)"))
            assert modale.locator("textarea").count() == 0
            assert not erreurs["console"] and not erreurs["page"], erreurs
        finally:
            context.close()


def test_session_expiree_propose_la_reconnexion_une_fois(navigateur, reg, tmp_path, monkeypatch):
    """Session de l'IA expirée (`reconnexion.py`) : un bandeau sur chaque page, la modale de connexion qui s'ouvre
    d'elle-même à la première page vue (une fois par expiration, pas à chaque page), et le lien du bandeau qui la
    rouvre ; une nouvelle expiration la propose de nouveau."""
    from jobsearch import reconnexion
    demarrages = []

    def demarrer(route):
        demarrages.append(route.request.url)
        route.fulfill(status=200, content_type="application/json",
                      body=json.dumps({"etat": "preparation", "tentative": "t%d" % len(demarrages)}))

    reconnexion.FICHIER.write_text(json.dumps({"claude": {"depuis": "2026-12-23T08:00:00"}}), encoding="utf-8")
    with serveur_piston(reg, tmp_path, monkeypatch, peupler=True) as srv:
        context, page, erreurs = ouvrir_contexte(navigateur, srv.url, srv.jeton)
        try:
            page.route("**/ia/connexion/*/demarrer*", demarrer)
            page.route("**/ia/connexion/etat", lambda r: r.fulfill(
                status=200, content_type="application/json", body=json.dumps({"etat": "preparation", "tentative": "t1"})))
            page.route("**/ia/connexion/annuler", lambda r: r.fulfill(
                status=200, content_type="application/json", body=json.dumps({"etat": "annulee"})))
            modale = page.locator("dialog#modale-ia")
            bandeau = page.locator("#session-expiree")

            page.goto(f"{srv.url}/candidatures", wait_until="networkidle")
            expect(bandeau).to_be_visible()
            expect(bandeau).to_contain_text("Ta session Claude a expiré")
            expect(modale).to_be_visible()                      # proposée d'elle-même, une première fois
            expect(modale.locator("[data-pour=preparation]")).to_be_visible()
            assert len(demarrages) == 1 and "/ia/connexion/claude/demarrer" in demarrages[0]
            modale.locator("[data-annuler]").click()
            expect(modale).to_be_hidden()

            page.goto(f"{srv.url}/offres", wait_until="networkidle")
            expect(bandeau).to_be_visible()
            expect(modale).to_be_hidden()                       # pas à chaque page
            assert len(demarrages) == 1
            bandeau.get_by_role("link", name="Me reconnecter dans mon navigateur").click()
            expect(modale).to_be_visible()                      # le lien du bandeau la rouvre
            assert len(demarrages) == 2
            modale.locator("[data-annuler]").click()

            # Une nouvelle expiration (après une reconnexion) : la modale se propose de nouveau.
            reconnexion.FICHIER.write_text(json.dumps({"claude": {"depuis": "2026-12-24T08:00:00"}}), encoding="utf-8")
            page.goto(f"{srv.url}/candidatures", wait_until="networkidle")
            expect(modale).to_be_visible()
            assert len(demarrages) == 3
            modale.locator("[data-annuler]").click()

            reconnexion.effacer("claude")
            page.goto(f"{srv.url}/candidatures", wait_until="networkidle")
            expect(bandeau).to_have_count(0)
            assert not erreurs["console"] and not erreurs["page"], erreurs
        finally:
            context.close()


def test_bouton_en_cours_pendant_l_envoi(navigateur, reg, tmp_path, monkeypatch):
    """Bouton en cours (`button.occupe`, base.html) : tout bouton qui envoie un formulaire est bloqué avec son
    indicateur, à la place de son icône, jusqu'à la page suivante ; sa valeur part avec l'envoi et un second
    clic ne renvoie rien. Ce que le JS envoie lui-même (preventDefault), une modale qui se ferme et
    l'interrupteur restent tels quels."""
    envois = []

    def sans_page_suivante(route):
        # 204 : le navigateur reste sur la page, comme pendant une réponse lente, et le bouton reste « en cours ».
        envois.append(route.request.post_data or "")
        route.fulfill(status=204, body="")

    with serveur_piston(reg, tmp_path, monkeypatch, peupler=True) as srv:
        context, page, erreurs = ouvrir_contexte(navigateur, srv.url, srv.jeton)
        try:
            page.route("**/essai-lent", sans_page_suivante)
            page.goto(f"{srv.url}/", wait_until="networkidle")
            page.evaluate("""() => {
              const icone = document.querySelector("svg.icone");
              document.querySelector("main").insertAdjacentHTML("beforeend", `
                <form id="lent" method="post" action="/essai-lent"><button class="avec-icone" name="type" value="go">
                  <span>Envoyer</span></button></form>
                <form id="js" method="post" action="/essai-js"><button>Par le JS</button></form>
                <form id="bascule" method="post" action="/essai-bascule"><button class="interrupteur" role="switch"
                  aria-checked="false">Bascule</button></form>
                <dialog id="essai-modale"><form method="dialog"><button>Fermer</button></form></dialog>`);
              document.querySelector("#lent button").prepend(icone.cloneNode(true));
              document.getElementById("js").addEventListener("submit", e => e.preventDefault());
              document.getElementById("bascule").addEventListener("submit", e => e.preventDefault());
              document.getElementById("essai-modale").showModal();
            }""")

            # Modale qui se ferme : rien ne tourne.
            page.locator("#essai-modale button").click()
            expect(page.locator("#essai-modale")).not_to_be_visible()
            assert "occupe" not in (page.locator("#essai-modale button").get_attribute("class") or "")

            # Envoyé par le JS de la page, ou interrupteur : le bouton reste tel quel.
            for sel in ("#js button", "#bascule button"):
                page.locator(sel).click()
                page.wait_for_timeout(50)
                assert page.locator(sel).is_enabled()
                assert page.locator(sel).get_attribute("aria-busy") is None

            # Envoi en cours : bloqué, indicateur à la place de l'icône, valeur du bouton envoyée, une seule fois.
            # Playwright attend sans fin une navigation que le 204 annule : le bouton se lit par le script.
            page.locator("#lent button").click(no_wait_after=True)
            page.wait_for_timeout(300)
            lire = """() => {
              const b = document.querySelector('#lent button'), i = b.querySelector('svg.icone');
              return {occupe: b.classList.contains('occupe'), busy: b.getAttribute('aria-busy'), bloque: b.disabled,
                      texte: b.textContent.trim(), indicateur: getComputedStyle(b, '::before').content,
                      icone: getComputedStyle(i).display};
            }"""
            assert page.evaluate(lire) == {"occupe": True, "busy": "true", "bloque": True, "texte": "Envoyer",
                                           "indicateur": '""', "icone": "none"}
            page.evaluate("() => document.querySelector('#lent button').click()")
            page.wait_for_timeout(200)
            assert envois == ["type=go"]
            assert not erreurs["page"]
        finally:
            context.close()


def test_coller_le_texte_d_une_annonce_sans_texte(navigateur, reg, tmp_path, monkeypatch):
    """Annonce retenue sans texte (Indeed) : le bandeau de l'onglet Sources ouvre la modale « Coller le texte »,
    dont l'envoi reste bloqué tant que le champ est vide ; enregistré, le texte remplace le bandeau."""
    from conftest import annonce
    from jobsearch import ajout, dossier
    monkeypatch.setattr(ajout, "a_evaluer", lambda r, emp: False)
    monkeypatch.setattr(dossier, "produire_en_tache", lambda emp, reg=None: None)
    with serveur_piston(reg, tmp_path, monkeypatch, peupler=False) as srv:
        e = annonce(reg, entreprise="Exemple SA", titre="Cheffe de projet numérique", statut="retenue", texte="",
                    sources=["indeed"], url="https://ch.indeed.com/viewjob?jk=1")
        captures = dossier_captures()
        for schema, taille in (("light", (1280, 800)), ("dark", (1280, 800)), ("light", (390, 844))):
            context, page, erreurs = ouvrir_contexte(navigateur, srv.url, srv.jeton, color_scheme=schema, viewport=taille)
            try:
                page.goto(f"{srv.url}/annonce/{e}?onglet=sources", wait_until="networkidle")
                bouton = page.locator('[data-ouvrir-modale="texte-annonce"]')
                expect(bouton).to_be_visible()
                bouton.click()
                modale = page.locator("dialog#texte-annonce")
                expect(modale).to_be_visible()
                envoi = modale.locator("button.go")
                expect(envoi).to_be_disabled()
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "débordement"
                if captures:
                    page.wait_for_timeout(400)            # la fin de l'animation d'ouverture
                    page.screenshot(path=str(captures / ("coller-texte-%s-%d.png" % (schema, taille[0]))))
                modale.locator("[data-fermer-modale]").click()
                expect(modale).to_be_hidden()
                assert not any(erreurs.values()), erreurs
            finally:
                context.close()

        context, page, erreurs = ouvrir_contexte(navigateur, srv.url, srv.jeton)
        try:
            page.goto(f"{srv.url}/annonce/{e}?onglet=sources", wait_until="networkidle")
            page.locator('[data-ouvrir-modale="texte-annonce"]').click()
            modale = page.locator("dialog#texte-annonce")
            modale.locator("textarea").fill("Nous cherchons une personne pour conduire des projets numériques. " * 4)
            expect(modale.locator("button.go")).to_be_enabled()
            with page.expect_navigation():
                modale.locator("button.go").click()
            assert "Texte de l'annonce enregistré" in page.content()
            expect(page.locator('[data-ouvrir-modale="texte-annonce"]')).to_have_count(0)
            assert "Nous cherchons une personne" in page.locator(".texte-annonce").inner_text()
            assert not any(erreurs.values()), erreurs
        finally:
            context.close()


def test_suivi_ajouter_un_entretien_et_ses_notes(navigateur, reg, tmp_path, monkeypatch):
    """Onglet Suivi : les étapes, la modale « Ajouter un entretien » (date au calendrier, ouvert dans la modale et
    cliquable), la carte de l'entretien, puis ses notes écrites dans la modale « Ajouter des notes » ; rendu clair,
    sombre et mobile sans débordement."""
    import datetime as dt
    from conftest import annonce
    with serveur_piston(reg, tmp_path, monkeypatch, peupler=False) as srv:
        e = annonce(reg, entreprise="Exemple SA", titre="Cheffe de projet numérique", statut="candidature",
                    postulee_le=(dt.date.today() - dt.timedelta(days=8)).isoformat(), canal_envoi="portail")
        captures = dossier_captures()
        context, page, erreurs = ouvrir_contexte(navigateur, srv.url, srv.jeton)
        try:
            page.goto(f"{srv.url}/annonce/{e}", wait_until="networkidle")
            expect(page.locator("nav.onglets-annonce a[aria-current='page']")).to_have_text("Suivi")
            expect(page.locator(".etapes-suivi li")).to_have_count(5)
            expect(page.locator(".etapes-suivi li[aria-current='step'] .libelle")).to_have_text("Entretien")

            page.locator('.etat-vide [data-ouvrir-modale="ajout-entretien"]').click()
            modale = page.locator("dialog#ajout-entretien")
            expect(modale).to_be_visible()
            modale.locator(".ouvrir-calendrier").click()
            panneau = modale.locator(".panneau-date")
            expect(panneau).to_be_visible()                       # dans la modale, pas sous elle
            panneau.locator("button[tabindex='0']").click()       # aujourd'hui
            expect(panneau).to_have_count(0)
            assert modale.locator("input[name=date]").input_value() == dt.date.today().isoformat()
            expect(modale).to_be_visible()
            modale.locator("input[name=heure]").fill("9h30")
            modale.locator("input[name=avec]").fill("Claire Exemple")
            with page.expect_navigation():
                modale.locator("button.go").click()
            assert "Entretien enregistré" in page.content()
            carte = page.locator("article.carte-entretien")
            expect(carte).to_have_count(1)
            expect(carte.locator(".titre-carte")).to_have_text("1er entretien")
            expect(carte.locator(".meta")).to_contain_text("à 09:30")

            carte.locator("button", has_text="Ajouter des notes").click()
            modale = page.locator("dialog.modale[open]")
            modale.locator("textarea[name=notes]").fill("## Questions\n\n- Pourquoi ce poste ?\n\nBonne impression.")
            with page.expect_navigation():
                modale.locator("button.go").click()
            expect(carte.locator(".notes-entretien h2")).to_have_text("Questions")
            expect(carte.locator("button", has_text="Modifier")).to_be_visible()
            expect(page.locator("ol.journal li", has_text="Candidature envoyée · portail")).to_have_count(1)
            assert not any(erreurs.values()), erreurs
        finally:
            context.close()

        # Une invitation reçue par mail : sa carte montre le mail, « date à confirmer », et « Confirmer la date »
        # ouvre la modale sans reprendre le jour du mail comme rendez-vous.
        from jobsearch import courrier
        courrier.traiter(reg, [{"subject": "Exemple SA - votre second entretien",
                                "content_preview": "Merci de nous indiquer vos disponibilités pour un second entretien.",
                                "sender": "RH Exemple <rh@exemple.ch>", "account": "iCloud",
                                "received_date": dt.date.today().isoformat() + "T08:00:00",
                                "internet_message_id": "inv-ui", "mail_link": "message://%3Cinv-ui%3E"}])
        reg.commit()
        for schema, taille in (("light", (1280, 800)), ("dark", (1280, 800)), ("light", (390, 844))):
            context, page, erreurs = ouvrir_contexte(navigateur, srv.url, srv.jeton, color_scheme=schema, viewport=taille)
            try:
                page.goto(f"{srv.url}/annonce/{e}?onglet=suivi", wait_until="networkidle")
                propose = page.locator("article.carte-entretien", has_text="votre second entretien")
                expect(propose.locator(".puce.nouvelle")).to_have_text("date à confirmer")
                expect(propose.locator("a[href^='message://']")).to_have_text("ouvrir dans Mail")
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "débordement"
                if captures:
                    page.screenshot(path=str(captures / ("suivi-%s-%d.png" % (schema, taille[0]))), full_page=True)
                propose.locator("button", has_text="Confirmer la date").click()
                confirmer = page.locator("dialog.modale[open]")
                assert confirmer.locator("input[name=date]").input_value() == ""
                confirmer.locator("[data-fermer-modale]").click()
                expect(confirmer).to_have_count(0)
                page.locator("article.carte-entretien button", has_text="Modifier").click()
                modale = page.locator("dialog.modale[open]")
                expect(modale).to_be_visible()
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "débordement"
                if captures:
                    page.wait_for_timeout(400)
                    page.screenshot(path=str(captures / ("suivi-modale-%s-%d.png" % (schema, taille[0]))))
                assert not any(erreurs.values()), erreurs
            finally:
                context.close()


def test_preparation_apres_confirmation(navigateur, reg, tmp_path, monkeypatch):
    import datetime as dt
    from conftest import annonce
    from jobsearch import courrier
    with serveur_piston(reg, tmp_path, monkeypatch, peupler=False) as srv:
        jour = dt.date.today().isoformat()
        e = annonce(reg, entreprise="Exemple SA", titre="Analyste", statut="candidature", postulee_le=jour)
        courrier.traiter(reg, [{"subject": "Confirmation de réception de votre candidature", "sender": "RH Exemple",
                                "received_date": jour, "internet_message_id": "confirmation-ui"}])
        context, page, erreurs = ouvrir_contexte(navigateur, srv.url, srv.jeton, viewport=(390, 844))
        try:
            page.goto(f"{srv.url}/candidatures", wait_until="networkidle")
            page.get_by_role("link", name="Préparation", exact=True).click()
            expect(page.get_by_text("Aucun entretien prévu", exact=False)).to_be_visible()
            page.locator("textarea[name=motivation]").fill("Projet collectif")
            page.locator("input[name=faite]").check()
            with page.expect_navigation():
                page.get_by_role("button", name="Enregistrer ma préparation").click()
            expect(page.locator("textarea[name=motivation]")).to_have_value("Projet collectif")
            expect(page.locator("input[name=faite]")).to_be_checked()
            expect(page.locator("nav.onglets-annonce a[aria-current='page']")).to_be_in_viewport()
            captures = dossier_captures()
            if captures:
                page.locator("[data-flash-message]").wait_for(state="hidden")
                page.screenshot(path=str(captures / "preparation-mobile.png"), full_page=True)
            page.get_by_role("link", name="Voir le suivi").click()
            expect(page.locator("dl.champs")).to_contain_text("RH Exemple")
            expect(page.locator(".etapes-suivi li[aria-current='step'] .libelle")).to_have_text("Entretien")
            expect(page.get_by_role("link", name="Revoir ma préparation")).to_be_visible()
            assert page.url.startswith(f"{srv.url}/annonce/{e}")
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            assert not any(erreurs.values()), erreurs
        finally:
            context.close()
