"""Preuves Job-Room : l'option, la connexion dans le navigateur intégré, la préparation du lot de
preuves pour la VM et ce que le Mac relève de la saisie (sans Chrome : voir test_navigateur.py)."""

import json
from urllib.parse import unquote

import pytest
from fastapi.testclient import TestClient

from conftest import annonce
from jobsearch import agent_claude, preremplissage, profil


@pytest.fixture
def meme_base(reg, monkeypatch):
    """Ce qui ouvre sa propre connexion (preremplissage, noter_preuve) lit la base du test."""
    from jobsearch.db import Registre
    monkeypatch.setattr("jobsearch.db.Registre", lambda *a, **k: Registre(reg.chemin))
    return reg


@pytest.fixture
def web(meme_base, monkeypatch):
    from jobsearch.web import app as appmod
    monkeypatch.setattr(appmod, "_reg", lambda: type(meme_base)(meme_base.chemin))
    return TestClient(appmod.app)


@pytest.fixture
def deux_preuves(reg, monkeypatch, jobroom_en_service):
    """Deux candidatures parties à saisir, une troisième pas encore partie."""
    e1 = annonce(reg, statut="candidature", entreprise="Alpha SA", titre="Chef de projet", postulee_le="2026-12-10")
    e2 = annonce(reg, statut="candidature", entreprise="Beta Sàrl", titre="Analyste", postulee_le="2026-12-12")
    e3 = annonce(reg, statut="retenue", entreprise="Gamma", titre="Designer")
    monkeypatch.setattr("jobsearch.adresses.renseigner", lambda reg, emp: False)     # jamais le réseau
    return e1, e2, e3


def _evenements(tache, *lignes):
    """Ce que la VM note, à la suite de ce qu'elle a déjà noté (le Mac reprend où il s'était arrêté)."""
    with open(agent_claude.dossier_tache(tache) / "evenements.jsonl", "a", encoding="utf-8") as f:
        f.write("".join(json.dumps(x) + "\n" for x in lignes))


# --- L'option -------------------------------------------------------------------------------------


def test_option_eteinte_d_office_et_au_choix(web):
    assert not profil.option("jobroom")
    assert not profil.option("jobroom", {"identite": {"prenom": "J"}})          # profil d'avant l'accueil aussi
    page = web.get("/jobroom")
    assert page.status_code == 200 and 'aria-checked="false"' in page.text and "Saisir dans Job-Room" not in page.text
    r = web.post("/jobroom/option", data={"actif": "1"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/jobroom?")
    assert profil.option("jobroom")
    page = web.get("/jobroom").text
    assert 'aria-checked="true"' in page and "Se connecter à Job-Room" in page and "jamais connecté" in page
    web.post("/jobroom/option", data={"actif": "0"})
    assert not profil.option("jobroom")


def test_page_dans_les_reglages(web):
    reglages = web.get("/reglages").text
    assert 'href="/jobroom"' in reglages and "Job-Room" in reglages


def test_saisie_refusee_tant_que_l_option_est_eteinte(web):
    r = web.post("/jobroom/saisir", data={"retour": "/jobroom"}, follow_redirects=False)
    assert r.status_code == 303 and "désactivées" in unquote(r.headers["location"])
    assert not agent_claude.LANCEES


# --- Le lancement : d'abord la connexion dans « Navigateur » ----------------------------------------


def test_saisir_ouvre_le_navigateur_sur_job_room(web, reg, deux_preuves):
    e1, e2, _ = deux_preuves
    r = web.post("/jobroom/saisir", data={"retour": "/?ensuite=1#jobroom"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/navigateur?site=jobroom&msg=")
    (tache, type_, consigne), = agent_claude.LANCEES
    assert type_ == "pre-jobroom" and consigne == ""                           # sans IA
    prevu = json.loads((agent_claude.dossier_tache(tache) / "donnees.json").read_text(encoding="utf-8"))
    assert prevu["type"] == "pre-jobroom"
    assert sorted(p["empreinte"] for p in prevu["preuves"]) == sorted([e1, e2])
    alpha = next(p for p in prevu["preuves"] if p["empreinte"] == e1)
    assert alpha["valeurs"]["date"] == "10.12.2026" and alpha["valeurs"]["entreprise"] == "Alpha SA"
    assert alpha["jetons"]
    assert sorted(json.loads(reg.meta("tache_%d_permis" % tache))) == sorted([e1, e2])   # gardé côté Mac
    page = web.get(r.headers["location"]).text
    assert "Connecte-toi à Job-Room ci-dessous" in page and 'data-suivi-tache="%d"' % tache in page
    # Une seconde demande pendant la saisie : la même tâche, pas une seconde fenêtre.
    web.post("/jobroom/saisir", data={"retour": "/"}, follow_redirects=False)
    assert len(agent_claude.LANCEES) == 1


def test_une_seule_preuve_depuis_l_annonce(web, reg, deux_preuves):
    e1, _, e3 = deux_preuves
    r = web.post("/jobroom/saisir", data={"empreinte": e3, "retour": "/annonce/" + e3}, follow_redirects=False)
    assert "pas partie" in unquote(r.headers["location"]) and not agent_claude.LANCEES
    r = web.post("/jobroom/saisir", data={"empreinte": e1, "retour": "/annonce/" + e1}, follow_redirects=False)
    assert r.headers["location"].startswith("/navigateur?site=jobroom")
    tache = agent_claude.LANCEES[-1][0]
    prevu = json.loads((agent_claude.dossier_tache(tache) / "donnees.json").read_text(encoding="utf-8"))
    assert [p["empreinte"] for p in prevu["preuves"]] == [e1]


def test_sans_preuve_la_saisie_ne_fait_que_la_connexion(meme_base, jobroom_en_service):
    tache = preremplissage.lancer_jobroom()
    prevu = json.loads((agent_claude.dossier_tache(tache) / "donnees.json").read_text(encoding="utf-8"))
    assert prevu == {"type": "pre-jobroom", "preuves": []}


def test_refusee_si_le_navigateur_est_occupe(meme_base, reg, deux_preuves, monkeypatch):
    e = annonce(reg, statut="retenue", entreprise="Delta", titre="Ingénieur")
    monkeypatch.setattr(agent_claude, "preparer", lambda reg, tache, type_, emp: {})
    agent_claude.lancer(reg, "pre-formulaire", e)                               # tient Chrome
    with pytest.raises(preremplissage.PreremplissageImpossible, match="occupé"):
        preremplissage.lancer_jobroom()


# --- Ce que le Mac relève ---------------------------------------------------------------------------


def test_releve_connexion_preuves_et_doublon(meme_base, reg, deux_preuves, monkeypatch):
    e1, e2, e3 = deux_preuves
    notifs = []
    monkeypatch.setattr("jobsearch.notify.notifier", lambda *a, **k: notifs.append(a))
    tache = preremplissage.lancer_jobroom()
    _evenements(tache,
                {"type": "etat", "etat": "connexion", "message": "Connecte-toi"},
                {"type": "jobroom_connecte"},
                {"type": "etat", "etat": "en_cours", "message": "Preuve 1 sur 2 : Alpha SA"},
                {"type": "jobroom_fait", "empreinte": e1, "deja": False, "manuel": False},
                {"type": "jobroom_doublon", "empreinte": e2, "ligne": "Beta Sàrl\nAnalyste <b>x</b>"},
                {"type": "jobroom_fait", "empreinte": e3, "deja": False},          # pas confiée : ignorée
                {"type": "jobroom_connecte_faux"})
    agent_claude.relever(reg)
    assert reg.meta(agent_claude.META_JOBROOM_CONNECTE)
    assert reg.get(e1)["jobroom_saisie_le"]
    assert not reg.get(e2)["jobroom_saisie_le"] and not reg.get(e3).get("jobroom_saisie_le")
    journal = " ".join(x["texte"] for x in reg.journal(e2))
    assert "ligne semblable" in journal and "Saisie faite" in journal and "\n" not in journal
    vue = agent_claude.vue(agent_claude.lire(reg, tache))
    assert vue["etat"] == "en_cours" and vue["libelle"] == "Preuve 1 sur 2 : Alpha SA" and vue["active"]
    _evenements(tache, {"type": "etat", "etat": "fait", "message": "1 preuve(s) saisie(s)"})
    agent_claude.relever(reg)
    assert agent_claude.lire(reg, tache)["etat"] == "fait" and not agent_claude.dossier_tache(tache).exists()


def test_preuve_sauvegardee_par_la_personne_dite_au_registre(meme_base, reg, deux_preuves, monkeypatch):
    e1, _, _ = deux_preuves
    monkeypatch.setattr("jobsearch.notify.notifier", lambda *a, **k: None)
    tache = preremplissage.lancer_jobroom(e1)
    _evenements(tache, {"type": "jobroom_fait", "empreinte": e1, "manuel": True})
    agent_claude.relever(reg)
    assert reg.get(e1)["jobroom_saisie_le"]
    assert any("sauvegardée par toi" in x["texte"] for x in reg.journal(e1))
    assert "jobroom_controle" not in (reg.get(e1).get("extra") or {})


def test_saisie_en_arriere_plan_puis_liste_a_controler(web, reg, deux_preuves, monkeypatch):
    e1, e2, _ = deux_preuves
    notifs, deja_notee = [], []
    lire = type(reg)(reg.chemin)

    def notifier(*a, **k):
        notifs.append((a, k))
        deja_notee.append(bool(lire.get(e1)["jobroom_saisie_le"]))
    monkeypatch.setattr("jobsearch.notify.notifier", notifier)
    tache = preremplissage.lancer_jobroom()
    _evenements(tache,
                {"type": "jobroom_connecte"},
                {"type": "jobroom_fait", "empreinte": e1, "deja": False, "manuel": False},
                {"type": "jobroom_a_completer", "empreinte": e2, "raison": "vide : Lien\nde l'annonce"},
                {"type": "etat", "etat": "fait", "message": "1 preuve(s) saisie(s), à contrôler, 1 à compléter toi-même"})
    agent_claude.relever(reg)
    c = reg.get(e1)["extra"]["jobroom_controle"]
    assert c["controle_le"] is None and c["valeurs"]["entreprise"] == "Alpha SA" and c["valeurs"]["date"] == "10.12.2026"
    assert any("sauvegardée par l'application, à contrôler" in x["texte"] for x in reg.journal(e1))
    assert not reg.get(e2)["jobroom_saisie_le"]                       # reste à saisir, par la personne
    journal = " ".join(x["texte"] for x in reg.journal(e2))
    assert "pas sauvegardée" in journal and "vide : Lien de l'annonce" in journal
    # Un seul message, à la fin : il ouvre la liste à contrôler.
    assert [a[0] for a, _ in notifs] == ["Job-Room : saisie terminée"]
    assert notifs[0][1]["lien"] == "/jobroom#controle" and notifs[0][1]["bouton"] == "Contrôler"
    assert notifs[0][0][1].startswith("1 preuve(s) saisie(s)")
    assert deja_notee == [True]               # la fin (et la saisie suivante en file) vient après les preuves notées
    page = web.get("/jobroom").text
    assert 'id="controle"' in page and "Alpha SA — Chef de projet" in page and "10.12.2026" in page
    assert "en suspens" in page and "C'est bon" in page and "Beta Sàrl — Analyste" not in page
    r = web.post("/jobroom/controle", data={"empreinte": e1}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].endswith("#controle") and "ok=1" in r.headers["location"]
    assert reg.get(e1)["extra"]["jobroom_controle"]["controle_le"]
    assert 'id="controle"' not in web.get("/jobroom").text
    r = web.post("/jobroom/controle", data={"empreinte": e1}, follow_redirects=False)
    assert "ok=0" in r.headers["location"]                            # déjà contrôlée
    r = web.post("/jobroom/controle", data={"empreinte": "inconnue"}, follow_redirects=False)
    assert "ok=0" in r.headers["location"]


def test_liste_a_controler_echappe_ce_qui_vient_des_annonces(web, reg, jobroom_en_service):
    from jobsearch import followups
    e = annonce(reg, statut="candidature", entreprise="<script>x</script>", titre="Poste", postulee_le="2026-12-10")
    extra = dict(reg.get(e).get("extra") or {})
    extra["jobroom_controle"] = {"saisie_le": "2026-12-17", "controle_le": None,
                                 "valeurs": {"entreprise": "<img src=x onerror=alert(1)>", "npa": "1200", "ville": "Ville"}}
    reg.maj(e, extra=extra)
    reg.commit()
    [c] = followups.jobroom(reg)["a_controler"]
    assert ("Adresse", "1200 Ville") in c["details"] and ("Résultat", "en suspens") in c["details"]
    page = web.get("/jobroom").text
    assert "<script>x</script>" not in page and "<img src=x" not in page


def test_libelle_de_l_attente_de_connexion(reg, jobroom_en_service, meme_base):
    tache = preremplissage.lancer_jobroom()
    agent_claude.noter(reg, tache, "connexion", "Connecte-toi")
    vue = agent_claude.vue(agent_claude.lire(reg, tache))
    assert vue["libelle"] == "En attente de ta connexion à Job-Room" and vue["active"]
    agent_claude.noter(reg, tache, "arret", "connexion à Job-Room non faite")
    assert not agent_claude.vue(agent_claude.lire(reg, tache))["active"]


# --- Le départ : « Marquer envoyée » --------------------------------------------------------------


def test_marquer_envoyee_ouvre_job_room_et_saisit_la_preuve(web, reg, jobroom_en_service, monkeypatch):
    monkeypatch.setattr("jobsearch.adresses.renseigner", lambda reg, emp: False)
    e = annonce(reg, statut="retenue", entreprise="Omega", titre="Lead")
    r = web.post("/action", data={"empreinte": e, "type": "candidature", "retour": "/annonce/" + e},
                 follow_redirects=False)
    assert r.headers["location"].startswith("/navigateur?site=jobroom&")         # la connexion, tout de suite
    assert "connecte-toi" in unquote(r.headers["location"]) and "arrière-plan" in unquote(r.headers["location"])
    (tache, type_, consigne), = agent_claude.LANCEES
    assert type_ == "pre-jobroom" and consigne == ""                              # sans IA
    prevu = json.loads((agent_claude.dossier_tache(tache) / "donnees.json").read_text(encoding="utf-8"))
    assert [p["empreinte"] for p in prevu["preuves"]] == [e]


def test_marquer_envoyee_navigateur_occupe_la_saisie_attend(web, reg, jobroom_en_service, monkeypatch):
    monkeypatch.setattr("jobsearch.adresses.renseigner", lambda reg, emp: False)
    monkeypatch.setattr(agent_claude, "preparer", lambda reg, tache, type_, emp: {})
    autre = annonce(reg, statut="retenue", entreprise="Delta", titre="Ingénieur")
    agent_claude.lancer(reg, "pre-formulaire", autre)                             # tient Chrome
    e = annonce(reg, statut="retenue", entreprise="Omega", titre="Lead")
    r = web.post("/action", data={"empreinte": e, "type": "candidature", "retour": "/"}, follow_redirects=False)
    assert r.headers["location"].startswith("/?") and "attend que le navigateur" in unquote(r.headers["location"])
    reg.cx.rollback()
    assert agent_claude.derniere(reg, "pre-jobroom")["etat"] == "en_file"


def test_marquer_envoyee_sans_l_option_ne_lance_rien(web, reg, monkeypatch):
    e = annonce(reg, statut="retenue", entreprise="Omega", titre="Lead")
    r = web.post("/action", data={"empreinte": e, "type": "candidature", "retour": "/"}, follow_redirects=False)
    assert r.headers["location"].startswith("/?") and "Job-Room" not in unquote(r.headers["location"])
    assert not agent_claude.LANCEES


# --- L'objectif de postulations, condition de l'option ---------------------------------------------


def test_sans_objectif_l_option_ne_s_allume_pas(web):
    profil.enregistrer_objectifs("", "")
    page = web.get("/jobroom").text
    assert "Demande un objectif de postulations" in page and 'href="/profil/objectifs"' in page and " disabled>" in page
    r = web.post("/jobroom/option", data={"actif": "1"}, follow_redirects=False)
    assert "objectif de postulations" in unquote(r.headers["location"]) and not profil.option("jobroom")


def _accueil(web, **champs):
    data = {"objectif": "fixe", "poste": "Analyste", "cantons": ["GE"], "civilite": "", **champs}
    return web.post("/bienvenue/recherche", data=data, follow_redirects=False)


def test_accueil_propose_job_room_avec_l_objectif(web, monkeypatch):
    monkeypatch.setattr(profil, "en_accueil", lambda: True)
    page = web.get("/bienvenue/recherche").text
    assert 'id="rythme-jobroom"' in page and 'name="jobroom"' in page and 'name="jobroom" value="1" checked' not in page
    r = _accueil(web, rythme="oui", **{"objectifs.semaine_min": "2", "objectifs.mois_min": "", "jobroom": "1"})
    assert r.headers["location"] == "/bienvenue/sources" and profil.option("jobroom")
    _accueil(web, rythme="oui", **{"objectifs.semaine_min": "2", "objectifs.mois_min": ""})     # case décochée
    assert not profil.option("jobroom")
    _accueil(web, rythme="non", jobroom="1")                                 # sans objectif, la case ne compte pas
    assert not profil.option("jobroom") and not profil.option(profil.OPTION_OBJECTIFS)
