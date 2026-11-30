"""Effacer mes données : ce qui appartient à la personne part, l'application (VM, jetons, verrous) reste."""

import pytest
from fastapi.testclient import TestClient

from jobsearch import effacement, hote


class Coffre:
    def __init__(self, **entrees):
        self.entrees = dict(entrees)

    def lire(self, service):
        return self.entrees.get(service)

    def ecrire(self, service, compte, valeur):
        self.entrees[service] = valeur
        return True

    def retirer(self, service):
        self.entrees.pop(service, None)


def _installation(d):
    for f in ("jobsearch.db", "jobsearch.db-wal", "profil.yaml", "coordonnees.yaml", "jeton", "passage.lock"):
        (d / f).write_text("x", encoding="utf-8")
    for sous in ("dossiers/1", "entretiens", "sauvegardes", "runs/2026-11-25-1", "logs", "cache/pages",
                 "lima/emploi", "vm", "partage-vm/logs"):
        (d / sous).mkdir(parents=True)
        (d / sous / "f").write_text("x", encoding="utf-8")
    (d / "partage-vm" / "travailleur.jeton").write_text("x", encoding="utf-8")


def test_efface_les_donnees_et_garde_l_application(tmp_path):
    _installation(tmp_path)
    coffre = Coffre(**{"jobsearch-apify": "apify_api_secret"})
    assert effacement.effacer(tmp_path, coffre=coffre, taches=False) == []
    for nom in effacement.PERSONNELLES:
        assert not (tmp_path / nom).exists(), nom
    for reste in ("jeton", "passage.lock", "lima/emploi/f", "vm/f", "partage-vm/travailleur.jeton", "partage-vm/logs/f"):
        assert (tmp_path / reste).exists(), reste
    assert coffre.entrees == {}


def test_un_lien_est_retire_sans_toucher_sa_cible(tmp_path):
    ailleurs = tmp_path / "ailleurs"
    ailleurs.mkdir()
    (ailleurs / "precieux").write_text("x", encoding="utf-8")
    d = tmp_path / "donnees"
    d.mkdir()
    (d / "dossiers").symlink_to(ailleurs, target_is_directory=True)
    assert effacement.effacer(d, coffre=Coffre(), taches=False) == []
    assert not (d / "dossiers").exists() and (ailleurs / "precieux").exists()


def test_refuse_pendant_un_passage(tmp_path):
    _installation(tmp_path)
    with hote.verrou(tmp_path / "passage.lock") as tenu:
        assert tenu
        with pytest.raises(effacement.EffacementRefuse, match="passage"):
            effacement.effacer(tmp_path, coffre=Coffre(), taches=False)
    assert (tmp_path / "jobsearch.db").exists()


def test_page_et_confirmation(reg, monkeypatch):
    from jobsearch.web import app as appmod
    monkeypatch.setattr(appmod, "_reg", lambda: type(reg)(reg.chemin))
    appels = []
    monkeypatch.setattr(effacement, "effacer", lambda: appels.append(1) or [])
    web = TestClient(appmod.app)
    page = web.get("/reglages/effacer").text
    assert 'data-confirmer-modale="confirmer-effacer"' in page and 'value="tout"' in page
    r = web.post("/reglages/effacer", follow_redirects=False)              # sans la confirmation de la modale
    assert "ok=0" in r.headers["location"] and appels == []
    r = web.post("/reglages/effacer", data={"confirmer": "tout"}, follow_redirects=False)
    assert r.headers["location"].startswith("/?") and "ok=1" in r.headers["location"] and appels == [1]


def test_refuse_depuis_le_telephone(reg, monkeypatch):
    from jobsearch.web import app as appmod
    monkeypatch.setattr(appmod, "_reg", lambda: type(reg)(reg.chemin))
    monkeypatch.setattr(appmod, "depuis_le_mac", lambda req: False)
    appels = []
    monkeypatch.setattr(effacement, "effacer", lambda: appels.append(1) or [])
    web = TestClient(appmod.app)
    assert "confirmer-effacer" not in web.get("/reglages/effacer").text
    r = web.post("/reglages/effacer", data={"confirmer": "tout"}, follow_redirects=False)
    assert "ok=0" in r.headers["location"] and appels == []


def test_passage_en_cours_rien_n_est_efface(reg, monkeypatch):
    from jobsearch.web import app as appmod
    monkeypatch.setattr(appmod, "_reg", lambda: type(reg)(reg.chemin))

    def refuse():
        raise effacement.EffacementRefuse("un passage est en cours")
    monkeypatch.setattr(effacement, "effacer", refuse)
    r = TestClient(appmod.app).post("/reglages/effacer", data={"confirmer": "tout"}, follow_redirects=False)
    assert r.headers["location"].startswith("/reglages/effacer?") and "ok=0" in r.headers["location"]
