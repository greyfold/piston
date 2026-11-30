"""Cas limites, sécurité, états vides et robustesse de l'application web FastAPI.

Couvre :
- sécurité (XSS Markdown/HTML, images distantes bloquées, traversée de chemin, CSRF Origin/Referer, open redirect) ;
- états limites (identifiants inexistants, entrées vides/mal formées, Unicode/chaînes longues) ;
- parcours complets de routes peu couvertes (export/import parcours, entretiens sur l'annonce, API JSON).
"""

from __future__ import annotations

import datetime as dt
import io
import json

import pytest
from fastapi.testclient import TestClient

from conftest import annonce
from jobsearch import dossier, entretiens, parcours
from jobsearch.web import app as appmod


@pytest.fixture
def client(reg, monkeypatch):
    def _ouvrir():
        r = type(reg)(reg.chemin)
        parcours._schema(r)
        return r

    monkeypatch.setattr(appmod, "_reg", lambda: type(reg)(reg.chemin))
    monkeypatch.setattr(parcours, "ouvrir", _ouvrir)
    return TestClient(appmod.app)


# ---------------------------------------------------------------------------
# Sécurité : Markdown XSS, images distantes, échappement HTML, CSRF, path traversal
# ---------------------------------------------------------------------------

def test_texte_html_bloque_xss_javascript_et_images_distantes():
    html = str(
        appmod.texte_html(
            '<script>alert(1)</script>\n\n'
            '<img src=x onerror=alert(2)>\n\n'
            '[cliquer](javascript:alert(3))\n\n'
            '[donnee](data:text/html,<script>alert(4)</script>)\n\n'
            '![traceur](https://traceur.example/pixel.png)\n\n'
            '![local](/static/ok.png)\n\n'
            '![relatif](//evil.example/a.png)\n\n'
            '[ok](https://exemple.ch/offre)'
        )
    )
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert "<img src=x" not in html and "&lt;img src=x" in html
    assert "javascript:" not in html
    assert "data:text/html" not in html
    # Image distante transformée en lien (pas chargée automatiquement par <img>)
    assert '<img src="https://traceur.example/pixel.png"' not in html
    assert '<a href="https://traceur.example/pixel.png">traceur</a>' in html
    # Image locale autorisée, protocole relatif bloqué
    assert '<img alt="local" src="/static/ok.png"' in html
    assert 'src="//evil.example/a.png"' not in html
    assert '<a href="https://exemple.ch/offre">ok</a>' in html


def test_echappement_xss_dans_annonces_vues_principales(reg, client):
    payload = '<script>window.__xss=1</script> "Été & <b>Test</b>"'
    emp = annonce(
        reg,
        entreprise=payload,
        titre=f"Chef de projet {payload}",
        lieu="Genève <img src=x onerror=alert(1)>",
        statut="A",
        texte=f"Description {payload}",
    )
    for url in ("/", "/trier", "/offres", "/candidatures", f"/annonce/{emp}"):
        r = client.get(url, follow_redirects=True)
        assert r.status_code == 200, url
        assert "<script>window.__xss=1</script>" not in r.text, url
        assert "<img src=x onerror=alert(1)>" not in r.text, url


def test_traversee_de_chemin_refusee_sur_dossier(reg, client, tmp_path, monkeypatch):
    monkeypatch.setattr(dossier, "DATA", tmp_path)
    secret = tmp_path / "secret.txt"
    secret.write_text("NE_PAS_LIRE", encoding="utf-8")
    emp = annonce(reg, statut="retenue")
    dos = tmp_path / "dossiers" / "exemple"
    dos.mkdir(parents=True)
    (dos / "CV.pdf").write_bytes(b"%PDF-1.4")
    dossier._schema(reg)
    reg.cx.execute(
        "INSERT INTO dossiers (empreinte, etat, chemin) VALUES (?, 'pret', ?)",
        (emp, str(dos)),
    )
    reg.commit()

    for tentative in ("..%2F..%2Fsecret.txt", "../secret.txt", "..\\secret.txt", "sous/CV.pdf"):
        r = client.get(f"/dossier/{emp}/fichier/{tentative}")
        assert r.status_code in (400, 404), (tentative, r.status_code)
        assert "NE_PAS_LIRE" not in r.text
        r2 = client.get(f"/dossier/{emp}/apercu/{tentative}")
        assert r2.status_code in (400, 404), (tentative, r2.status_code)
        assert "NE_PAS_LIRE" not in r2.text

    # Fichier légitime servi correctement
    ok = client.get(f"/dossier/{emp}/fichier/CV.pdf")
    assert ok.status_code == 200 and ok.content.startswith(b"%PDF-1.4")


def test_csrf_post_autre_origine_refuse_sur_routes_sensibles(reg, client):
    emp = annonce(reg, statut="A")
    entetes = {"Origin": "https://attaquant.example"}
    for url, data in (
        ("/action", {"empreinte": emp, "type": "pasgo"}),
        ("/offres/ajouter", {"url": "https://exemple.ch/poste"}),
        ("/premiers-pas/masquer", {}),
        ("/sources/retirer", {"id": "jobup"}),
    ):
        r = client.post(url, data=data, headers=entetes)
        assert r.status_code == 403, f"{url} aurait dû refuser Origin étranger"
    # L'annonce n'a pas été modifiée
    assert reg.get(emp)["statut"] == "A"


def test_action_retour_externe_ou_protocole_relatif_ne_redirige_pas_dehors(reg, client):
    emp = annonce(reg, statut="A")
    for retour in ("https://evil.example/phish", "//evil.example/phish", "javascript:alert(1)"):
        r = client.post(
            "/action",
            data={"empreinte": emp, "type": "attendre", "retour": retour},
            follow_redirects=False,
        )
        assert r.status_code in (302, 303)
        loc = r.headers["location"]
        assert loc.startswith("/") and not loc.startswith("//"), f"Redirection non sûre : {loc}"


# ---------------------------------------------------------------------------
# Identifiants inexistants, entrées invalides et états limites
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "url",
    [
        "/annonce/empreinte-inexistante",
        "/dossier/empreinte-inexistante",
        "/dossier/empreinte-inexistante/tout.zip",
        "/sources/source-inexistante",
        "/profil/etape-inexistante",
        "/premiers-pas/tache-inexistante",
    ],
)
def test_ressources_inexistantes_repondent_proprement_sans_500(client, url):
    r = client.get(url, follow_redirects=False)
    assert r.status_code in (302, 303, 404), (url, r.status_code)


def test_action_invalide_json_et_html(reg, client):
    emp = annonce(reg, statut="A")
    r_json = client.post(
        "/action",
        data={"empreinte": emp, "type": "action_imaginaire"},
        headers={"Accept": "application/json"},
    )
    assert r_json.status_code == 200
    body = r_json.json()
    assert body["ok"] is False and body["msg"]

    r_inconnu = client.post(
        "/action",
        data={"empreinte": "inconnue", "type": "go"},
        headers={"Accept": "application/json"},
    )
    assert r_inconnu.status_code == 200
    assert r_inconnu.json()["ok"] is False


def test_trier_vide_redirige_vers_accueil_et_redirections_anciennes(client):
    r = client.get("/trier", follow_redirects=False)
    assert r.status_code in (302, 303) and r.headers["location"].startswith("/")

    for ancien, cible in (("/registre", "/offres"), ("/pipeline", "/candidatures")):
        rr = client.get(ancien, follow_redirects=False)
        assert rr.status_code in (301, 302, 303, 307)
        assert rr.headers["location"].startswith(cible)


def test_offres_filtres_combines_et_recherche_vide(reg, client):
    annonce(reg, entreprise="Helvetia Tech", titre="Product Lead", statut="A", sources=["jobup"])
    annonce(reg, entreprise="Alpen Labs", titre="QA Engineer", statut="C", sources=["job-room"])

    r_defaut = client.get("/offres")
    assert r_defaut.status_code == 200
    assert "Helvetia Tech" in r_defaut.text and "Alpen Labs" not in r_defaut.text

    r_tous = client.get("/offres?statut=tous")
    assert "Helvetia Tech" in r_tous.text and "Alpen Labs" in r_tous.text

    r_q = client.get("/offres?q=introuvable-xyz")
    assert r_q.status_code == 200 and "Aucun résultat" in r_q.text

    r_src = client.get("/offres?statut=tous&source=job-room")
    assert "Alpen Labs" in r_src.text and "Helvetia Tech" not in r_src.text


def test_ajout_annonce_erreurs_et_validation(client):
    # Vide -> refusé sans 500
    r_vide = client.post("/offres/ajouter", data={"url": "", "texte": ""}, follow_redirects=True)
    assert r_vide.status_code == 200

    # URL mal formée -> refusé proprement
    r_bad = client.post("/offres/ajouter", data={"url": "pas-un-lien", "texte": ""}, follow_redirects=True)
    assert r_bad.status_code == 200


def test_parcours_export_import_json_et_fichier_corrompu(reg, client):
    parcours._schema(reg)
    parcours.ajouter(reg, "poste", "Product Manager — Exemple SA", detail="Pilotage produit et équipes.")
    reg.commit()

    exp = client.get("/reglages/parcours/exporter")
    assert exp.status_code == 200
    donnees = json.loads(exp.content.decode("utf-8"))
    assert "elements" in donnees and len(donnees["elements"]) == 1

    # Import JSON corrompu -> refusé proprement sans vider la base
    ko = client.post(
        "/reglages/parcours/importer",
        files={"fichier": ("casse.json", io.BytesIO(b"{invalide"), "application/json")},
        follow_redirects=True,
    )
    assert ko.status_code == 200
    assert len(parcours.elements(reg)) == 1

    # Import valide après vidage -> restauré
    parcours.vider(reg)
    reg.commit()
    assert parcours.elements(reg) == []
    ok = client.post(
        "/reglages/parcours/importer",
        files={"fichier": ("parcours.json", io.BytesIO(exp.content), "application/json")},
        follow_redirects=True,
    )
    assert ok.status_code == 200
    assert len(parcours.elements(reg)) == 1


def test_api_etat_et_demarrage_et_pages_principales_base_vide(client):
    etat = client.get("/api/etat")
    assert etat.status_code == 200
    j = etat.json()
    assert "a_trancher" in j and "passage" in j and "claude" in j

    dem = client.get("/api/demarrage")
    assert dem.status_code == 200

    for url in (
        "/",
        "/offres",
        "/offres/ajouter",
        "/candidatures",
        "/reglages",
        "/profil",
        "/profil/identite",
        "/profil/recherche",
        "/profil/pretri",
        "/profil/criteres",
        "/profil/formation",
        "/profil/certifications",
        "/profil/langues",
        "/profil/objectifs",
        "/reglages/parcours",
        "/parcours",
        "/parcours/ajout",
        "/sources",
        "/ia",
        "/connecteurs",
        "/confidentialite",
        "/sante",
        "/conditions",
        "/fonctions",
        "/bienvenue",
        "/demarrage",
        "/navigateur",
    ):
        r = client.get(url, follow_redirects=True)
        assert r.status_code == 200, f"Échec sur {url} : {r.status_code}"


def test_annonce_onglet_entretien_affiche_fiche_et_accueil_liste_entretien(reg, client, tmp_path, monkeypatch):
    monkeypatch.setattr(entretiens, "DATA", tmp_path)
    emp = annonce(reg, entreprise="Romandie SA", titre="Directrice produit", statut="entretien")
    demain = (dt.date.today() + dt.timedelta(days=1)).isoformat()
    d = entretiens.dossier()
    d.mkdir(parents=True)
    (d / f"{emp}.md").write_text(
        f"---\ndate: {demain}\nheure: '10:30'\nlieu: Lausanne\navec: Paul\n---\n\nQuestions préparées.\n",
        encoding="utf-8",
    )

    acc = client.get("/")
    assert acc.status_code == 200
    assert "Entretiens à venir" in acc.text and "Romandie SA" in acc.text

    page = client.get(f"/annonce/{emp}?onglet=entretien")
    assert page.status_code == 200
    assert "Questions préparées." in page.text and "10:30" in page.text


def test_filtres_jinja_dates_et_priorite_cas_limites():
    assert appmod.date_fr("") == ""
    assert appmod.date_fr("invalide") == "invalide"
    assert appmod.date_fr("2026-11-05") == "5 nov. 2026"
    assert appmod.date_fr("2026-11-05", court=True) == "5 nov."
    assert appmod.repere_fr("pas-date") == ("", "pas-date")
    assert appmod.il_y_a("") == ""
    assert appmod.jours_restants(None) is None

    # Priorité : délai proche avant note élevée, délai dépassé en dernier
    demain = (dt.date.today() + dt.timedelta(days=1)).isoformat()
    hier = (dt.date.today() - dt.timedelta(days=1)).isoformat()
    p_urgent = appmod.priorite({"delai_postulation": demain, "vue_le": "2026-11-01"}, note=60)
    p_sans_delai = appmod.priorite({"vue_le": "2026-11-01"}, note=95)
    p_depasse = appmod.priorite({"delai_postulation": hier, "vue_le": "2026-11-01"}, note=99)
    assert p_urgent < p_sans_delai < p_depasse
