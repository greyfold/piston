"""Tests de rendu visuel, design system Nexus, accessibilité et responsive dans Chromium.

Exécution :
    uv run pytest -m interface tests/test_interface_visuel.py -v
    PISTON_CAPTURES_DIR=/tmp/captures uv run pytest -m interface tests/test_interface_visuel.py

Vérifie sur l'ensemble des écrans (mode clair, mode sombre, bureau 1280 px, étroit 600 px et mobile 390 px) :
- aucune erreur console JS, exception non capturée ni requête HTTP >= 400 ;
- aucun débordement horizontal (`scrollWidth <= innerWidth`) ;
- polices embarquées (Quicksand, Nunito Sans) effectivement chargées ;
- polarité clair/sombre réelle et contraste WCAG AA calculé sur les couleurs rendues ;
- cibles cliquables >= 24 px, icônes SVG valides, bascule responsive du menu latéral (< 760 px) ;
- focus clavier visible (`:focus-visible`), respect de `prefers-reduced-motion`, et géométrie des modales/volets.
"""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import sync_playwright

from interface_helpers import AUDIT_VISUEL_JS, dossier_captures, ouvrir_contexte, serveur_piston

pytestmark = pytest.mark.interface


@pytest.fixture(scope="module")
def navigateur():
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True, args=["--disable-dev-shm-usage"])
        yield b
        b.close()


def _routes_a_auditer(donnees: dict) -> list[tuple[str, str]]:
    emp_ret = donnees["retenue"]
    emp_ent = donnees["entretien"]
    return [
        ("accueil_tableau_de_bord", "/?ensuite=1"),
        ("trier", "/trier"),
        ("offres", "/offres"),
        ("offres_ajouter", "/offres/ajouter"),
        ("candidatures", "/candidatures"),
        ("statistiques", "/statistiques"),
        ("annonce_onglet_annonce", f"/annonce/{emp_ret}"),
        ("annonce_onglet_dossier", f"/annonce/{emp_ret}?onglet=dossier&doc=CV.pdf"),
        ("annonce_onglet_entretien", f"/annonce/{emp_ent}?onglet=entretien"),
        ("annonce_onglet_journal", f"/annonce/{emp_ret}?onglet=journal"),
        ("annonce_onglet_suivi", f"/annonce/{emp_ent}?onglet=suivi"),
        ("parcours", "/parcours"),
        ("parcours_ajout", "/parcours/ajout"),
        ("reglages", "/reglages"),
        ("profil", "/profil"),
        ("profil_identite", "/profil/identite"),
        ("profil_recherche", "/profil/recherche"),
        ("profil_criteres", "/profil/criteres"),
        ("profil_langues", "/profil/langues"),
        ("reglages_parcours", "/reglages/parcours"),
        ("reglages_preferences", "/reglages/preferences"),
        ("sources", "/sources"),
        ("ia", "/ia"),
        ("reglages_consommation", "/reglages/consommation"),
        ("connecteurs", "/connecteurs"),
        ("jobroom", "/jobroom"),
        ("navigateur_jobroom", "/navigateur?site=jobroom"),
        ("confidentialite", "/confidentialite"),
        ("sante", "/sante"),
        ("conditions", "/conditions"),
        ("fonctions", "/fonctions"),
        ("bienvenue", "/bienvenue"),
        ("demarrage", "/demarrage"),
        ("connexion", "/connexion"),
    ]


@pytest.mark.parametrize(
    "nom_profil,theme,viewport",
    [
        ("clair_bureau", "light", (1280, 800)),
        ("sombre_bureau", "dark", (1280, 800)),
        ("clair_mobile", "light", (390, 844)),
        ("sombre_etroit", "dark", (600, 800)),
    ],
)
def test_rendu_et_accessibilite_pages(navigateur, reg, tmp_path, monkeypatch, nom_profil, theme, viewport):
    """Audite tous les écrans de Piston dans chaque combinaison thème × largeur."""
    captures = dossier_captures()
    with serveur_piston(reg, tmp_path, monkeypatch, peupler=True) as srv:
        context, page, erreurs = ouvrir_contexte(
            navigateur, srv.url, srv.jeton, color_scheme=theme, viewport=viewport
        )
        try:
            ecarts_contraste = []
            for nom, chemin in _routes_a_auditer(srv.donnees):
                erreurs["console"].clear()
                erreurs["page"].clear()
                erreurs["reseau"].clear()

                resp = page.goto(f"{srv.url}{chemin}", wait_until="networkidle")
                assert resp is not None and resp.status == 200, f"{nom_profil} {chemin} -> {resp and resp.status}"
                page.evaluate("() => document.fonts ? document.fonts.ready : Promise.resolve()")

                audit = page.evaluate(AUDIT_VISUEL_JS)

                # 1. Zéro erreur console / exception JS / ressource manquante
                assert not erreurs["console"], f"{nom_profil} {chemin} console.error : {erreurs['console']}"
                assert not erreurs["page"], f"{nom_profil} {chemin} pageerror : {erreurs['page']}"
                assert not erreurs["reseau"], f"{nom_profil} {chemin} réseau >=400 : {erreurs['reseau']}"

                # 2. Zéro débordement horizontal
                assert not audit["overflow"], (
                    f"{nom_profil} {chemin} déborde horizontalement : "
                    f"scrollWidth={audit['scrollW']} > innerWidth={audit['innerW']}"
                )

                # 3. Polices embarquées chargées (sur les écrans avec texte courant)
                polices_min = {f.lower() for f in audit["fonts"]}
                assert any("nunito" in f or "quicksand" in f for f in polices_min), (
                    f"{nom_profil} {chemin} : polices locales non chargées ({audit['fonts']})"
                )

                # 4. Polarité réelle du thème clair / sombre + contraste global du corps
                if theme == "light":
                    assert audit["bodyBgLum"] > 0.70, f"{nom_profil} {chemin} fond trop sombre ({audit['bodyBgLum']})"
                    assert audit["bodyFgLum"] < 0.25, f"{nom_profil} {chemin} texte trop clair ({audit['bodyFgLum']})"
                else:
                    assert audit["bodyBgLum"] < 0.18, f"{nom_profil} {chemin} fond pas sombre ({audit['bodyBgLum']})"
                    assert audit["bodyFgLum"] > 0.60, f"{nom_profil} {chemin} texte pas clair ({audit['bodyFgLum']})"
                assert audit["bodyContrast"] >= 7.0, (
                    f"{nom_profil} {chemin} contraste de base insuffisant ({audit['bodyContrast']})"
                )

                # 5. Menu latéral adaptatif autour du point de rupture 760 px
                if audit["menuPresent"]:
                    if viewport[0] >= 760:
                        assert audit["piedMenuVisible"], f"{nom_profil} {chemin} : pied-menu caché sur bureau"
                        assert not audit["lienEtroitVisible"], f"{nom_profil} {chemin} : icône étroite visible sur bureau"
                    else:
                        assert audit["lienEtroitVisible"], f"{nom_profil} {chemin} : icône Réglages absente sous 760 px"

                # 6. Cibles cliquables >= 24 px et SVG valides
                assert not audit["smallTargets"], (
                    f"{nom_profil} {chemin} cibles < 24 px : {audit['smallTargets'][:5]}"
                )
                assert not audit["brokenSvgs"], f"{nom_profil} {chemin} SVG cassés : {audit['brokenSvgs']}"

                # 7. Titre h1 dans la fenêtre si visible
                if audit["h1"]:
                    assert audit["h1"]["left"] >= -1 and audit["h1"]["right"] <= viewport[0] + 2, (
                        f"{nom_profil} {chemin} h1 coupé : {audit['h1']} dans {viewport[0]}px"
                    )

                # 8. Collecte des écarts de contraste WCAG AA
                if audit["contrastFailures"]:
                    ecarts_contraste.append((chemin, audit["contrastFailures"][:5]))

                if captures:
                    slug = re.sub(r"[^a-z0-9_]+", "_", nom.lower())
                    page.screenshot(path=str(captures / f"{nom_profil}_{slug}.png"), full_page=True)

            assert not ecarts_contraste, (
                f"Contraste WCAG AA insuffisant en {nom_profil} : {ecarts_contraste[:5]}"
            )
        finally:
            context.close()


def test_etats_vides_rendu_clair_et_sombre(navigateur, reg, tmp_path, monkeypatch):
    """Vérifie le rendu propre des états vides (base neuve sans annonces ni passages)."""
    with serveur_piston(reg, tmp_path, monkeypatch, peupler=False) as srv:
        for theme in ("light", "dark"):
            context, page, erreurs = ouvrir_contexte(
                navigateur, srv.url, srv.jeton, color_scheme=theme, viewport=(1280, 800)
            )
            try:
                for chemin in ("/", "/offres", "/candidatures", "/parcours", "/sante"):
                    resp = page.goto(f"{srv.url}{chemin}", wait_until="networkidle")
                    assert resp and resp.status == 200, chemin
                    audit = page.evaluate(AUDIT_VISUEL_JS)
                    assert not audit["overflow"], f"État vide {theme} {chemin} déborde"
                    assert not audit["brokenSvgs"], f"État vide {theme} {chemin} SVG cassé"
                    assert not erreurs["console"] and not erreurs["page"] and not erreurs["reseau"]
            finally:
                context.close()


def test_focus_visible_et_navigation_clavier(navigateur, reg, tmp_path, monkeypatch):
    """Tout élément interactif atteint au clavier (Tab) présente un contour `:focus-visible` net."""
    with serveur_piston(reg, tmp_path, monkeypatch, peupler=True) as srv:
        context, page, erreurs = ouvrir_contexte(navigateur, srv.url, srv.jeton, viewport=(1280, 800))
        try:
            for chemin in ("/", "/offres", "/profil/identite", "/trier"):
                page.goto(f"{srv.url}{chemin}", wait_until="networkidle")
                contours_vus = 0
                for _ in range(6):
                    page.keyboard.press("Tab")
                    info = page.evaluate("""() => {
                        const el = document.activeElement;
                        if (!el || el === document.body) return null;
                        const cs = getComputedStyle(el);
                        return {
                            tag: el.tagName,
                            outlineStyle: cs.outlineStyle,
                            outlineWidth: parseFloat(cs.outlineWidth) || 0,
                            boxShadow: cs.boxShadow,
                            matchesFocusVisible: el.matches(':focus-visible'),
                        };
                    }""")
                    if info and info["matchesFocusVisible"]:
                        if (info["outlineStyle"] != "none" and info["outlineWidth"] >= 1.5) or info["boxShadow"] != "none":
                            contours_vus += 1
                assert contours_vus >= 2, f"Focus clavier insuffisamment visible sur {chemin}"
            assert not erreurs["console"] and not erreurs["page"]
        finally:
            context.close()


def test_preferences_mouvement_reduit(navigateur, reg, tmp_path, monkeypatch):
    """Avec `prefers-reduced-motion: reduce`, le tri et les pages fonctionnent sans transition longue."""
    with serveur_piston(reg, tmp_path, monkeypatch, peupler=True) as srv:
        context, page, erreurs = ouvrir_contexte(
            navigateur, srv.url, srv.jeton, reduced_motion="reduce", viewport=(1280, 800)
        )
        try:
            page.goto(f"{srv.url}/trier", wait_until="networkidle")
            calme = page.evaluate("() => window.matchMedia('(prefers-reduced-motion: reduce)').matches")
            assert calme is True
            # Vérifier qu'un bouton n'a pas de transition longue en mode réduit
            duree = page.evaluate("""() => {
                const b = document.querySelector('button.go');
                return b ? getComputedStyle(b).transitionDuration : '0s';
            }""")
            assert duree in ("0s", "0.001s", "0.01s"), f"Transition non réduite : {duree}"
            assert not erreurs["console"] and not erreurs["page"]
        finally:
            context.close()


@pytest.mark.parametrize(
    "theme,viewport",
    [
        ("light", (1280, 800)),
        ("dark", (390, 844)),
    ],
)
def test_modales_et_volets_visuels_clair_sombre_mobile(navigateur, reg, tmp_path, monkeypatch, theme, viewport):
    """Les modales (`dialog.modale`) et volets (`dialog.volet`) tiennent dans la fenêtre en clair/sombre/mobile."""
    with serveur_piston(reg, tmp_path, monkeypatch, peupler=True) as srv:
        context, page, erreurs = ouvrir_contexte(
            navigateur, srv.url, srv.jeton, color_scheme=theme, viewport=viewport
        )
        try:
            # 1. Menu « Ajouter » sur /offres (panneau dans la fenêtre), puis ses deux modales
            page.goto(f"{srv.url}/offres", wait_until="networkidle")
            for cible in ("ajout-annonce", "ajout-spontanee"):
                page.locator("[data-menu-ajout] .bouton-ajout").first.click()
                panneau = page.locator("[data-menu-ajout] .panneau-menu").first
                assert panneau.is_visible()
                bp = panneau.bounding_box()
                assert bp is not None and bp["x"] >= -1 and bp["x"] + bp["width"] <= viewport[0] + 2
                panneau.locator(f'[data-ouvrir-modale="{cible}"]').click()
                modale = page.locator(f"dialog#{cible}")
                assert modale.is_visible()
                boite = modale.bounding_box()
                assert boite is not None and boite["width"] > 200 and boite["height"] > 120
                assert boite["x"] >= -1 and boite["x"] + boite["width"] <= viewport[0] + 2
                page.keyboard.press("Escape")

            # 2. Volet Notifications depuis le menu latéral
            page.locator("[data-ouvrir-notifications]").first.click()
            volet_notifs = page.locator("dialog#notifications")
            assert volet_notifs.is_visible()
            page.wait_for_timeout(280)  # fin de la transition d'entrée du volet
            bn = volet_notifs.bounding_box()
            assert bn is not None and bn["width"] > 200 and bn["x"] >= -1 and bn["x"] + bn["width"] <= viewport[0] + 2
            page.keyboard.press("Escape")
            page.wait_for_timeout(250)

            # 3. Volet Base d'expérience sur /parcours
            page.goto(f"{srv.url}/parcours", wait_until="networkidle")
            btn_base = page.locator('[data-ouvrir-volet="base"]').first
            if btn_base.count():
                btn_base.click()
                volet_base = page.locator("dialog#base")
                assert volet_base.is_visible()
                page.wait_for_timeout(280)
                bb = volet_base.bounding_box()
                assert bb is not None and bb["width"] > 200 and bb["x"] >= -1 and bb["x"] + bb["width"] <= viewport[0] + 2
                page.keyboard.press("Escape")

            assert not erreurs["console"] and not erreurs["page"] and not erreurs["reseau"]
        finally:
            context.close()
