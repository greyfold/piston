"""Automatisation de la postulation : avertissement confidentialité, arrière-plan, jalons au journal,
pause sur action requise et reprise, statuts sur Aujourd'hui, vue de vérification et comptes au trousseau."""

import datetime as dt
import json
import threading

import pytest
from fastapi.testclient import TestClient

from conftest import annonce
from jobsearch import agent_claude, comptes, dossier as dmod, hote, mcp_vm, profil, session_vm
from jobsearch.hote.commun import CoffreMemoire


def _preparer_dossier_pret(reg, tmp_path, emp, url="https://acme.wd3.myworkdayjobs.com/fr-FR/emplois/poste"):
    d = tmp_path / ("dossier-" + emp[:8])
    d.mkdir(parents=True, exist_ok=True)
    (d / "Camille-CV-Acme.pdf").write_bytes(b"%PDF-1.4 cv")
    (d / "Camille-CV-Acme.docx").write_bytes(b"PK docx cv")
    (d / "Camille-Lettre-Acme.pdf").write_bytes(b"%PDF-1.4 lettre")
    (d / "Camille-Lettre-Acme.docx").write_bytes(b"PK docx lettre")
    (d / "Lettre.md").write_text("Note\n---\nMadame, Monsieur,\n\nCorps de la lettre.", encoding="utf-8")
    (d / "Envoi.md").write_text(
        "## 3. Réponses aux questions standard\n| Question | Réponse |\n|---|---|\n| Disponibilité | Immédiate |\n",
        encoding="utf-8",
    )
    reg.maj(emp, url_postuler=url)
    reg.cx.executescript(dmod.SCHEMA)
    reg.cx.execute("INSERT OR REPLACE INTO dossiers (empreinte, etat, chemin) VALUES (?,?,?)", (emp, "pret", str(d)))
    reg.commit()
    return d


@pytest.fixture
def web(reg, monkeypatch):
    from jobsearch.web import app as appmod
    monkeypatch.setattr(appmod, "_reg", lambda: type(reg)(reg.chemin))
    return TestClient(appmod.app)


def test_avertissement_confidentialite_et_ne_plus_afficher(web, reg, tmp_path, monkeypatch):
    monkeypatch.setattr("jobsearch.dossier.mettre_a_date", lambda reg, emp: None)
    e1 = annonce(reg, statut="retenue", entreprise="Acme SA", titre="Cheffe de produit")
    e2 = annonce(reg, statut="retenue", entreprise="Beta SA", titre="Product Owner")
    _preparer_dossier_pret(reg, tmp_path, e1)
    _preparer_dossier_pret(reg, tmp_path, e2, url="https://beta.ch/jobs/1")

    assert profil.avertissement_postulation_ia_a_afficher()
    html = web.get("/annonce/%s" % e1).text
    assert 'data-ouvrir-modale="avert-ia-%s"' % e1[:12] in html
    assert "tes informations personnelles" in html and 'name="ne_plus_afficher" value="1"' in html

    # Lancer une première fois sans cocher « Ne plus afficher » : l'avertissement reste actif pour la suivante.
    r = web.post("/annonce/%s/claude" % e1, data={"type": "formulaire", "retour": "/annonce/%s" % e1}, follow_redirects=False)
    assert r.status_code == 303 and "ok=1" in r.headers["location"]
    assert profil.avertissement_postulation_ia_a_afficher()
    assert 'data-ouvrir-modale="avert-ia-%s"' % e2[:12] in web.get("/annonce/%s" % e2).text

    # Cliquer « Ne plus afficher » : l'option est persistée et la modale disparaît.
    r = web.post("/annonce/%s/claude" % e2,
                 data={"type": "formulaire", "retour": "/annonce/%s" % e2, "ne_plus_afficher": "1"},
                 follow_redirects=False)
    assert r.status_code == 303 and not profil.avertissement_postulation_ia_a_afficher()
    e3 = annonce(reg, statut="retenue", entreprise="Gamma SA", titre="Lead Produit")
    _preparer_dossier_pret(reg, tmp_path, e3, url="https://gamma.ch/jobs/2")
    html3 = web.get("/annonce/%s" % e3).text
    assert 'data-ouvrir-modale="avert-ia-' not in html3
    assert 'action="/annonce/%s/claude"' % e3 in html3


def test_preparation_donnees_personnelles_documents_et_compte_trousseau(reg, tmp_path, monkeypatch):
    trousseau = CoffreMemoire()
    monkeypatch.setattr("jobsearch.hote.coffre", lambda: trousseau)
    monkeypatch.setattr("jobsearch.dossier.mettre_a_date", lambda reg, emp: None)
    e = annonce(reg, statut="retenue", entreprise="Acme SA", titre="Product Manager")
    _preparer_dossier_pret(reg, tmp_path, e)

    t = agent_claude.lancer(reg, "formulaire", e)
    dossier_vm = agent_claude.dossier_tache(t)
    donnees = json.loads((dossier_vm / "donnees.json").read_text(encoding="utf-8"))
    assert donnees["lien"].startswith("https://acme.wd3.myworkdayjobs.com/")
    assert donnees["valeurs"]["email"] and donnees["valeurs"]["prenom"]
    assert set(donnees["documents"]) == {"cv", "lettre"}
    assert (dossier_vm / "documents" / "cv.pdf").exists() and (dossier_vm / "documents" / "lettre.docx").exists()
    assert donnees["comptes"]["compte_existant"] is None
    # Le moteur d'IA ne reçoit jamais de mot de passe : seulement la clé à passer à saisir_mot_de_passe.
    assert donnees["comptes"]["creation_si_necessaire"] == {"identifiant": donnees["valeurs"]["email"],
                                                            "saisir": "creation"}
    secrets = json.loads((dossier_vm / "secrets.json").read_text(encoding="utf-8"))
    mdp_propose = secrets["creation"]
    assert len(mdp_propose) >= 16 and mdp_propose not in json.dumps(donnees)

    # La session crée le compte sur Workday et signale ses jalons.
    evenements = [
        {"type": "jalon", "texte": "Portail Workday ouvert"},
        {"type": "compte", "action": "cree", "url": "https://acme.wd3.myworkdayjobs.com/login",
         "identifiant": donnees["valeurs"]["email"]},
        {"type": "jalon", "texte": "Documents importés : CV et lettre"},
        {"type": "etat", "etat": "a_envoyer", "message": "Case de confidentialité à cocher avant envoi"},
    ]
    (dossier_vm / "evenements.jsonl").write_text(
        "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in evenements), encoding="utf-8"
    )
    agent_claude.relever(reg)

    # Le compte est dans la base (sans mot de passe) et le mot de passe uniquement dans le coffre à clés.
    c = comptes.chercher(reg, "acme.wd3.myworkdayjobs.com")
    assert c is not None and c["identifiant"] == donnees["valeurs"]["email"] and c["annonce"] == e
    assert "mot_de_passe" not in c and mdp_propose not in json.dumps(c)
    assert comptes.lire_mot_de_passe("acme.wd3.myworkdayjobs.com") == mdp_propose

    # Tous les jalons figurent dans le journal de l'annonce.
    textes = [j["texte"] for j in reg.journal(e)]
    assert any("remplissage lancé en arrière-plan" in x for x in textes)
    assert any("Portail Workday ouvert" in x for x in textes)
    # Le coffre à clés porte le nom du système (trousseau, gestionnaire d'identification…).
    assert any("compte créé sur" in x and hote.libelle("coffre") in x for x in textes)
    assert any("Documents importés : CV et lettre" in x for x in textes)
    assert any("formulaire rempli, prêt à vérifier" in x for x in textes)


def test_pause_action_requise_notification_et_reprise(web, reg, tmp_path, monkeypatch):
    notifs = []
    monkeypatch.setattr("jobsearch.notify.notifier",
                        lambda titre, texte, urgent=False, lien="/", bouton=None: notifs.append((titre, texte, urgent, lien, bouton)))
    monkeypatch.setattr("jobsearch.dossier.mettre_a_date", lambda reg, emp: None)

    e = annonce(reg, statut="retenue", entreprise="Helvetia", titre="Responsable Produit")
    _preparer_dossier_pret(reg, tmp_path, e, url="https://jobs.helvetia.ch/postuler/42")
    t = agent_claude.lancer(reg, "formulaire", e)
    dossier_vm = agent_claude.dossier_tache(t)

    # Dans la VM, l'outil MCP `attendre_action_utilisateur` met en pause et attend `reprise.json`.
    monkeypatch.setenv("JOBSEARCH_TACHE", str(t))
    monkeypatch.setattr("jobsearch.config.DATA", agent_claude.partage())
    resultat = {}

    def appel_mcp():
        resultat["retour"] = mcp_vm.appeler(
            "attendre_action_utilisateur",
            {"message": "Clique le lien de confirmation reçu par e-mail avant de continuer"},
            t,
        )

    fil = threading.Thread(target=appel_mcp)
    vrai_attendre = session_vm.attendre_reprise
    monkeypatch.setattr(session_vm, "attendre_reprise", lambda: vrai_attendre(delai_s=5, pas_s=0.05))
    fil.start()

    # Attendons que l'événement `action_requise` soit écrit dans `evenements.jsonl`.
    for _ in range(40):
        if (dossier_vm / "evenements.jsonl").exists():
            break
        threading.Event().wait(0.02)

    agent_claude.relever(reg)
    assert agent_claude.lire(reg, t)["etat"] == "action_requise"
    assert notifs and "action requise" in notifs[-1][0] and notifs[-1][2] is True
    assert notifs[-1][3] == "/postuler/%s" % e and notifs[-1][4]

    # Sur « Aujourd'hui », le statut rouge « non validée · action requise » et le message sont visibles.
    accueil = web.get("/?ensuite=1").text
    bloc_liste = accueil.split('id="retenues"')[1].split('id="detail"')[0]
    assert "non validée · action requise" in bloc_liste
    assert "Clique le lien de confirmation" in bloc_liste

    # La personne confirme avoir fait l'action : `reprise.json` réveille la tâche en pause.
    r = web.post("/annonce/%s/reprendre" % e, data={"retour": "/postuler/%s" % e, "note": "lien cliqué"}, follow_redirects=False)
    assert r.status_code == 303 and "ok=1" in r.headers["location"]
    fil.join(timeout=3)
    assert not fil.is_alive()
    texte_retour, est_erreur = resultat["retour"]
    assert not est_erreur and "confirmé" in texte_retour and "lien cliqué" in texte_retour

    agent_claude.relever(reg)
    assert agent_claude.lire(reg, t)["etat"] == "en_cours"
    assert any("action confirmée, reprise" in j["texte"] for j in reg.journal(e))


def test_cycle_des_statuts_sur_aujourdhui_et_vue_postuler(web, reg, tmp_path, monkeypatch):
    monkeypatch.setattr("jobsearch.dossier.mettre_a_date", lambda reg, emp: None)
    e_ok = annonce(reg, statut="retenue", entreprise="Alpha SA", titre="Directrice Produit")
    e_err = annonce(reg, statut="retenue", entreprise="Omega SA", titre="Product Lead")
    e_pret = annonce(reg, statut="retenue", entreprise="Delta SA", titre="Head of Product")
    for emp, h in ((e_ok, "alpha.ch"), (e_err, "omega.ch"), (e_pret, "delta.ch")):
        _preparer_dossier_pret(reg, tmp_path, emp, url="https://%s/postuler" % h)

    # 1. Lancement : « en cours » sur Alpha, « erreur » sur Omega, « à vérifier » sur Delta.
    t_ok = agent_claude.lancer(reg, "formulaire", e_ok)
    t_err = agent_claude.lancer(reg, "formulaire", e_err)
    agent_claude.noter(reg, t_ok, "arret", "Champ obligatoire inconnu : numéro de matricule")
    # t_err a démarré quand t_ok s'est arrêté ; passons t_err en « a_envoyer » et relançons e_pret en cours.
    agent_claude.noter(reg, t_err, "a_envoyer", "Relis la disponibilité avant d'envoyer")
    t_pret = agent_claude.lancer(reg, "formulaire", e_pret)      # en file (t_err tient Chrome en a_envoyer)

    accueil = web.get("/?ensuite=1").text
    liste = accueil.split('id="retenues"')[1].split('id="detail"')[0]
    # L'erreur remonte en tête de la liste Aujourd'hui, suivie de « à vérifier », puis « en file ».
    assert "non validée · erreur" in liste and "numéro de matricule" in liste
    assert "à vérifier" in liste and "en file" in liste
    assert liste.index("Alpha SA") < liste.index("Omega SA") < liste.index("Delta SA")

    # Le volet de notifications remonte aussi l'erreur et le formulaire prêt à vérifier.
    volet_notifs = accueil.split('id="notifications"')[1].split("</dialog>")[0]
    assert "Formulaire prêt à vérifier" in volet_notifs and ("/postuler/%s" % e_err) in volet_notifs
    assert "Postulation non validée · erreur" in volet_notifs

    # 2. Vue pleine largeur `/postuler/<emp>` : vérifier et cliquer « Valider l'envoi ».
    vue_postuler = web.get("/postuler/%s" % e_err).text
    assert "Omega SA" in vue_postuler and "Valider l&#39;envoi" in vue_postuler or "Valider l'envoi" in vue_postuler
    assert "Pas validé" in vue_postuler

    # Validation de l'envoi sur Omega : quitte aussitôt la liste d'Aujourd'hui (elle est dans Candidatures),
    # et libère Chrome (Delta démarre aussitôt de « en file » à « en cours »).
    r = web.post("/action", data={
        "empreinte": e_err, "type": "candidature", "date": dt.date.today().isoformat(),
        "canal": "portail omega.ch", "retour": "/?ensuite=1",
    }, follow_redirects=False)
    assert r.status_code == 303
    assert agent_claude.lire(reg, t_pret)["etat"] == "en_cours"

    accueil2 = web.get("/?ensuite=1").text
    liste2 = accueil2.split('id="retenues"')[1].split('id="detail"')[0]
    assert "Omega SA" not in liste2 and ">validée<" not in liste2 and "en cours" in liste2
    assert liste2.index("Alpha SA") < liste2.index("Delta SA")
    assert "Omega SA" in web.get("/candidatures").text

    # 3. Invalidation explicite par la personne (« Pas validé ») : visible en rouge sur Aujourd'hui.
    web.post("/annonce/%s/invalider" % e_pret, data={"motif": "Offre expirée sur le site"}, follow_redirects=False)
    accueil3 = web.get("/?ensuite=1").text
    liste3 = accueil3.split('id="retenues"')[1].split('id="detail"')[0]
    assert ">non validée<" in liste3 and "Offre expirée sur le site" in liste3


def test_page_comptes_plateformes_securite_et_reconnexion(web, reg, monkeypatch):
    trousseau = CoffreMemoire()
    monkeypatch.setattr("jobsearch.hote.coffre", lambda: trousseau)

    # Vide au départ.
    vide = web.get("/comptes").text
    assert "<h1>Comptes des plateformes</h1>" in vide and "Aucun compte enregistré" in vide

    # Ajout d'un compte avec génération automatique de mot de passe.
    r = web.post("/comptes/ajouter", data={
        "url": "https://entreprise.wd3.myworkdayjobs.com/login",
        "identifiant": "camille@exemple.ch",
        "mot_de_passe": "",
        "nom": "Workday · Entreprise SA",
    }, follow_redirects=False)
    assert r.status_code == 303 and "ok=1" in r.headers["location"]
    c = comptes.chercher(reg, "entreprise.wd3.myworkdayjobs.com")
    mdp = comptes.lire_mot_de_passe("entreprise.wd3.myworkdayjobs.com")
    assert c and mdp and len(mdp) == 20

    # Le mot de passe n'apparaît jamais en clair dans le HTML de /comptes ; il se lit à la demande sur le Mac.
    page = web.get("/comptes").text
    assert "Workday · Entreprise SA" in page and "camille@exemple.ch" in page
    assert mdp not in page and "••••••••••••" in page
    rep_mdp = web.post("/comptes/%d/mot-de-passe" % c["id"])
    assert rep_mdp.status_code == 200 and rep_mdp.json()["mot_de_passe"] == mdp

    # Reconnexion en un clic via l'outil : prépare la tâche `pre-reconnexion` et ouvre `/navigateur?compte=<id>`.
    r_conn = web.post("/comptes/%d/connecter" % c["id"], follow_redirects=False)
    assert r_conn.status_code == 303 and r_conn.headers["location"].startswith("/navigateur?compte=%d" % c["id"])
    assert agent_claude.LANCEES[-1][1] == "pre-reconnexion"
    nav = web.get("/navigateur?compte=%d" % c["id"]).text
    assert "Workday · Entreprise SA" in nav and 'href="/comptes"' in nav

    # Depuis un appareil distant (téléphone sur le réseau local) : ni lecture du mot de passe, ni ajout, ni reconnexion.
    from jobsearch.web import app as appmod
    monkeypatch.setattr(appmod, "depuis_le_mac", lambda req: False)
    monkeypatch.setattr(appmod, "autorise", lambda req: True)
    assert web.post("/comptes/%d/mot-de-passe" % c["id"]).status_code == 403
    assert "ok=0" in web.post("/comptes/%d/connecter" % c["id"], follow_redirects=False).headers["location"]
    page_tel = web.get("/comptes").text
    assert "data-afficher-mdp" not in page_tel and "Reconnecter" not in page_tel

    # Retrait du compte sur le Mac : efface à la fois la ligne et l'entrée du trousseau.
    monkeypatch.setattr(appmod, "depuis_le_mac", lambda req: True)
    web.post("/comptes/%d/retirer" % c["id"], data={"confirmer": "1"}, follow_redirects=False)
    assert comptes.chercher(reg, "entreprise.wd3.myworkdayjobs.com") is None
    assert comptes.lire_mot_de_passe("entreprise.wd3.myworkdayjobs.com") is None


def _lancer_avec_secrets(reg, tmp_path, monkeypatch, url="https://acme.wd3.myworkdayjobs.com/fr-FR/emplois/poste"):
    monkeypatch.setattr("jobsearch.dossier.mettre_a_date", lambda reg, emp: None)
    e = annonce(reg, statut="retenue", entreprise="Acme SA", titre="Product Manager")
    _preparer_dossier_pret(reg, tmp_path, e, url=url)
    t = agent_claude.lancer(reg, "formulaire", e)
    return e, t, agent_claude.dossier_tache(t)


def test_saisir_mot_de_passe_sans_le_montrer_au_moteur(reg, tmp_path, monkeypatch):
    """Le serveur de la session lit `secrets.json` au démarrage, l'efface, et tape lui-même le mot de passe :
    ni `formulaire` ni la réponse de `saisir_mot_de_passe` ne le contiennent."""
    trousseau = CoffreMemoire()
    monkeypatch.setattr("jobsearch.hote.coffre", lambda: trousseau)
    comptes.enregistrer(reg, "https://acme.wd3.myworkdayjobs.com/login", "camille@exemple.ch", mot_de_passe="Ancien-mdp-12345!")
    e, t, dossier_vm = _lancer_avec_secrets(reg, tmp_path, monkeypatch)
    monkeypatch.setenv("JOBSEARCH_TACHE", str(t))
    monkeypatch.setattr("jobsearch.config.DATA", agent_claude.partage())
    monkeypatch.setattr(mcp_vm, "_SECRETS", {})

    assert mcp_vm.charger_secrets() == 2
    assert not (dossier_vm / "secrets.json").exists()               # effacé : plus rien à lire sur le disque
    texte, erreur = mcp_vm.appeler("formulaire", {"annonce": e}, t)
    assert not erreur and "Ancien-mdp-12345!" not in texte and mcp_vm._SECRETS["creation"] not in texte
    existant = json.loads(texte)["comptes"]["compte_existant"]
    assert existant["saisir"] == "acme.wd3.myworkdayjobs.com" and "mot_de_passe" not in existant

    tapes = []
    monkeypatch.setattr(mcp_vm, "REMPLIR", lambda mdp, hote: (tapes.append((mdp, hote)) or (1, hote or "acme.wd3.myworkdayjobs.com")))
    texte, erreur = mcp_vm.appeler("saisir_mot_de_passe", {"cle": "acme.wd3.myworkdayjobs.com"}, t)
    assert not erreur and "Ancien-mdp-12345!" not in texte
    assert tapes[-1] == ("Ancien-mdp-12345!", "acme.wd3.myworkdayjobs.com")   # seulement sur ce portail
    texte, erreur = mcp_vm.appeler("saisir_mot_de_passe", {"cle": "creation"}, t)
    assert not erreur and tapes[-1][1] is None and tapes[-1][0] not in texte
    assert mcp_vm.appeler("saisir_mot_de_passe", {"cle": "autre.example.com"}, t)[1]

    # Aucun champ visible : erreur, rien de noté.
    monkeypatch.setattr(mcp_vm, "REMPLIR", lambda mdp, hote: (0, ""))
    texte, erreur = mcp_vm.appeler("saisir_mot_de_passe", {"cle": "creation"}, t)
    assert erreur and "Aucun champ" in texte
    evenements = (dossier_vm / "evenements.jsonl").read_text(encoding="utf-8")
    assert "Ancien-mdp-12345!" not in evenements and evenements.count("mot_de_passe_saisi") == 2


def test_creation_non_confirmee_compte_a_confirmer(web, reg, tmp_path, monkeypatch):
    """« tentative » : le portail n'a rien confirmé. Le compte est gardé « à confirmer » avec son mot de passe,
    sur l'hôte où le mot de passe a vraiment été tapé ; une connexion constatée le confirme."""
    trousseau = CoffreMemoire()
    monkeypatch.setattr("jobsearch.hote.coffre", lambda: trousseau)
    e, t, dossier_vm = _lancer_avec_secrets(reg, tmp_path, monkeypatch)
    mdp_propose = json.loads((dossier_vm / "secrets.json").read_text(encoding="utf-8"))["creation"]
    evenements = [
        {"type": "mot_de_passe_saisi", "cle": "creation", "hote": "acme.wd3.myworkdayjobs.com"},
        {"type": "compte", "action": "tentative", "url": "https://ailleurs.example.com/login",
         "identifiant": "camille@exemple.ch"},
    ]
    (dossier_vm / "evenements.jsonl").write_text(
        "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in evenements), encoding="utf-8")
    agent_claude.relever(reg)

    c = comptes.chercher(reg, "acme.wd3.myworkdayjobs.com")
    assert c and c["etat"] == "a_confirmer" and c["derniere_connexion_le"] is None
    assert comptes.chercher(reg, "ailleurs.example.com") is None
    assert comptes.lire_mot_de_passe("acme.wd3.myworkdayjobs.com") == mdp_propose
    textes = [j["texte"] for j in reg.journal(e)]
    assert any("création de compte non confirmée" in x and "à confirmer" in x for x in textes)
    assert not any("compte créé sur" in x for x in textes)
    page = web.get("/comptes").text
    assert "à confirmer" in page and "non confirmée par le portail" in page

    # Ouvrir le portail depuis la page Comptes ne prouve rien ; une connexion constatée par la session, si.
    comptes.noter_connexion(reg, "acme.wd3.myworkdayjobs.com")
    assert comptes.chercher(reg, "acme.wd3.myworkdayjobs.com")["etat"] == "a_confirmer"
    comptes.appliquer_evenement_tache(reg, t, {"type": "compte", "action": "connecte",
                                               "url": "https://acme.wd3.myworkdayjobs.com/fr-FR/emplois"})
    assert comptes.chercher(reg, "acme.wd3.myworkdayjobs.com")["etat"] == "confirme"
    assert "à confirmer" not in web.get("/comptes").text
