"""Réglages › Apparence : auto par défaut (le système décide), clair ou sombre imposés à toutes les pages."""

import re

from fastapi.testclient import TestClient

from jobsearch import profil


def _theme(html):
    m = re.search(r"<html[^>]*>", html).group(0)
    t = re.search(r'data-theme="([a-z]+)"', m)
    return t.group(1) if t else None


def test_auto_par_defaut_puis_choix_applique_partout(reg, monkeypatch):
    from jobsearch.web import app as appmod
    monkeypatch.setattr(appmod, "_reg", lambda: type(reg)(reg.chemin))
    web = TestClient(appmod.app)
    page = web.get("/apparence").text
    assert profil.apparence() == "auto" and _theme(page) is None
    assert re.search(r'value="auto" checked', page)
    assert page.count('class="apercu-apparence"') == 3 and 'apercu-ecran theme-sombre' in page

    web.post("/apparence", data={"apparence": "sombre"})
    assert profil.apparence() == "sombre"
    assert _theme(web.get("/reglages").text) == "sombre"
    assert re.search(r'value="sombre" checked', web.get("/apparence").text)

    web.post("/apparence", data={"apparence": "clair"})
    assert _theme(web.get("/").text) == "clair"

    web.post("/apparence", data={"apparence": "auto"})
    assert profil.apparence() == "auto" and "apparence" not in (profil.charger().get("interface") or {})


def test_valeur_inconnue_refusee(reg, monkeypatch):
    from jobsearch.web import app as appmod
    monkeypatch.setattr(appmod, "_reg", lambda: type(reg)(reg.chemin))
    r = TestClient(appmod.app).post("/apparence", data={"apparence": "violet"}, follow_redirects=False)
    assert "ok=0" in r.headers["location"] and profil.apparence() == "auto"
