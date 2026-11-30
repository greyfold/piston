"""Effacer mes données : ce qui appartient à la personne part, l'application (VM, jetons, verrous) reste."""

import pytest
from fastapi.testclient import TestClient

from jobsearch import config, effacement, hote
from jobsearch.db import Registre
from conftest import POSIX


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


@pytest.mark.skipif(not POSIX, reason="créer un lien demande des droits sous Windows")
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


# --- La fonction, cas par cas -----------------------------------------------------------------------


def test_ce_qui_est_a_l_application_n_est_jamais_dans_la_liste():
    """La VM, son partage, le jeton du tableau de bord et les verrous ne sont pas des données de la personne."""
    for nom in ("lima", "vm", "wsl", "partage-vm", "jeton", "passage.lock", "navigateur.lock"):
        assert nom not in effacement.PERSONNELLES
    assert all("/" not in n and "\\" not in n and n not in ("", ".", "..") for n in effacement.PERSONNELLES)


def test_dossier_vide_ou_deja_efface(tmp_path):
    """Rien à effacer n'est pas une erreur, et recommencer non plus."""
    assert effacement.effacer(tmp_path, coffre=Coffre(), taches=False) == []
    _installation(tmp_path)
    assert effacement.effacer(tmp_path, coffre=Coffre(), taches=False) == []
    assert effacement.effacer(tmp_path, coffre=Coffre(), taches=False) == []
    assert (tmp_path / "lima" / "emploi" / "f").exists()


def test_par_defaut_le_dossier_des_donnees(monkeypatch):
    d = config.DATA                                   # tmp_path/donnees (conftest)
    d.mkdir(parents=True, exist_ok=True)
    _installation(d)
    assert effacement.effacer(coffre=Coffre(), taches=False) == []
    assert not (d / "jobsearch.db").exists() and (d / "jeton").exists()


def test_le_verrou_est_rendu_apres(tmp_path):
    _installation(tmp_path)
    effacement.effacer(tmp_path, coffre=Coffre(), taches=False)
    with hote.verrou(tmp_path / "passage.lock") as tenu:
        assert tenu


def test_ce_qui_resiste_est_signale_et_le_reste_part(tmp_path, monkeypatch):
    _installation(tmp_path)
    vrai = effacement._retirer

    def retirer(chemin):
        if chemin.name == "sauvegardes":
            raise PermissionError("fichier ouvert")
        vrai(chemin)
    monkeypatch.setattr(effacement, "_retirer", retirer)
    assert effacement.effacer(tmp_path, coffre=Coffre(), taches=False) == ["sauvegardes"]
    assert (tmp_path / "sauvegardes").exists()
    assert not (tmp_path / "jobsearch.db").exists() and not (tmp_path / "profil.yaml").exists()


def test_coffre_qui_refuse(tmp_path):
    class CoffreRetif(Coffre):
        def retirer(self, service):
            raise OSError("trousseau verrouillé")
    _installation(tmp_path)
    assert effacement.effacer(tmp_path, coffre=CoffreRetif(), taches=False) == [hote.libelle("coffre")]
    assert not (tmp_path / "jobsearch.db").exists()


def test_le_coffre_ne_perd_que_les_cles_de_l_application(tmp_path):
    coffre = Coffre(**{"jobsearch-apify": "apify_api_secret", "autre-application": "garde-moi"})
    effacement.effacer(tmp_path, coffre=coffre, taches=False)
    assert coffre.entrees == {"autre-application": "garde-moi"}


def test_les_taches_du_partage_partent_le_jeton_du_travailleur_reste():
    from jobsearch import agent_claude
    partage = agent_claude.partage()
    for t in ("12", "13"):
        (partage / "taches" / t).mkdir(parents=True)
        (partage / "taches" / t / "cv.pdf").write_text("x", encoding="utf-8")
    (partage / "travailleur.jeton").write_text("x", encoding="utf-8")
    assert effacement.effacer(coffre=Coffre()) == []
    assert hote.partage_lister(partage, "taches") == []
    assert (partage / "travailleur.jeton").exists()


def test_sans_partage_rien_ne_casse(tmp_path):
    """Avant le premier démarrage de la VM, le partage n'existe pas encore."""
    _installation(tmp_path)
    assert effacement.effacer(tmp_path, coffre=Coffre()) == []


def test_le_profil_en_cache_est_oublie(monkeypatch):
    from jobsearch import profil
    monkeypatch.delenv("JOBSEARCH_PROFIL", raising=False)      # le vrai chemin : DATA/profil.yaml
    d = config.DATA
    d.mkdir(parents=True, exist_ok=True)
    (d / "profil.yaml").write_text("identite:\n  prenom: Exemple\n", encoding="utf-8")
    profil.oublier()
    assert profil.charger().get("identite", {}).get("prenom") == "Exemple"
    effacement.effacer(coffre=Coffre(), taches=False)
    assert profil.charger() == {}


def test_une_vraie_base_est_effacee_puis_recree_vide():
    d = config.DATA
    d.mkdir(parents=True, exist_ok=True)
    r = Registre(d / "jobsearch.db")
    r.cx.execute("CREATE TABLE trace (x)")
    r.cx.execute("INSERT INTO trace VALUES (1)")
    r.cx.commit()
    r.fermer()
    assert effacement.effacer(coffre=Coffre(), taches=False) == []
    assert not any(d.glob("jobsearch.db*"))
    r = Registre(d / "jobsearch.db")
    try:
        assert r.cx.execute("SELECT name FROM sqlite_master WHERE name='trace'").fetchone() is None
    finally:
        r.fermer()


# --- Le tableau de bord -----------------------------------------------------------------------------


def _web(reg, monkeypatch):
    from jobsearch.web import app as appmod
    monkeypatch.setattr(appmod, "_reg", lambda: type(reg)(reg.chemin))
    return TestClient(appmod.app)


def test_la_page_est_dans_les_reglages(reg, monkeypatch):
    web = _web(reg, monkeypatch)
    assert 'href="/reglages/effacer"' in web.get("/reglages").text
    page = web.get("/reglages/effacer").text
    assert "Ce qui est effacé" in page and "Ce qui reste" in page and "Fournisseur d" in page
    formulaire = page.split('id="form-effacer"')[1].split("</form>")[0]
    assert 'class="non"' in formulaire and 'class="go"' not in formulaire   # destructif, jamais l'action principale


@pytest.mark.parametrize("valeur", ["", "oui", "TOUT", "tout "])
def test_seule_la_confirmation_exacte_efface(reg, monkeypatch, valeur):
    appels = []
    monkeypatch.setattr(effacement, "effacer", lambda: appels.append(1) or [])
    r = _web(reg, monkeypatch).post("/reglages/effacer", data={"confirmer": valeur}, follow_redirects=False)
    assert r.status_code == 303 and "ok=0" in r.headers["location"] and appels == []


def test_effacement_incomplet_nomme_ce_qui_reste(reg, monkeypatch):
    monkeypatch.setattr(effacement, "effacer", lambda: ["sauvegardes", "jobsearch.db"])
    r = _web(reg, monkeypatch).post("/reglages/effacer", data={"confirmer": "tout"}, follow_redirects=False)
    loc = r.headers["location"]
    assert loc.startswith("/reglages/effacer?") and "ok=0" in loc and "sauvegardes" in loc and "jobsearch.db" in loc


def test_sans_jeton_rien_n_est_efface(reg, monkeypatch):
    appels = []
    monkeypatch.setattr(effacement, "effacer", lambda: appels.append(1) or [])
    web = _web(reg, monkeypatch)
    web.cookies.clear()
    r = web.post("/reglages/effacer", data={"confirmer": "tout"}, follow_redirects=False)
    assert r.status_code in (303, 401, 403) and appels == []


def test_de_bout_en_bout(reg, monkeypatch):
    """Le vrai effacement, par le tableau de bord, sur un dossier de données de test."""
    d = config.DATA
    d.mkdir(parents=True, exist_ok=True)
    _installation(d)
    monkeypatch.setattr(hote, "coffre", lambda: Coffre(**{"jobsearch-apify": "apify_api_secret"}))
    r = _web(reg, monkeypatch).post("/reglages/effacer", data={"confirmer": "tout"}, follow_redirects=False)
    assert "ok=1" in r.headers["location"], r.headers["location"]
    assert not (d / "jobsearch.db").exists() and not (d / "dossiers").exists()
    assert (d / "lima" / "emploi" / "f").exists() and (d / "jeton").exists()
