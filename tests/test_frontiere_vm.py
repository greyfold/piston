"""La frontière Mac/VM : ce que le Mac écrit dans le dossier partagé, ce qu'il y relit, ce qu'il
en efface, et ce qu'il ne croit pas sur parole."""

import json
import os
import subprocess
import sys

import pytest

from conftest import annonce
from jobsearch import agent_claude, vm
from jobsearch.notify import notifier as NOTIFIER      # la vraie, avant conftest

pytestmark = pytest.mark.usefixtures("jobroom_en_service")   # code des preuves Job-Room, coupé en version 1


@pytest.fixture
def jobroom_prepare(reg, monkeypatch):
    """Deux candidatures parties ; seule la première est à saisir dans Job-Room."""
    e1 = annonce(reg, statut="candidature", entreprise="Alpha")
    e2 = annonce(reg, statut="candidature", entreprise="Beta", titre="Autre poste")
    monkeypatch.setattr("jobsearch.followups.jobroom", lambda reg: {"a_saisir": [{"empreinte": e1}]})
    monkeypatch.setattr("jobsearch.preremplissage.jobroom", lambda reg, emp: ({"poste": "Designer"}, ["alpha"]))
    return e1, e2


def _evenements(tache, *lignes):
    f = agent_claude.dossier_tache(tache) / "evenements.jsonl"
    f.write_text("".join(json.dumps(x) + "\n" for x in lignes), encoding="utf-8")
    return f


def test_jobroom_permis_garde_cote_mac(reg, jobroom_prepare, monkeypatch):
    e1, e2 = jobroom_prepare
    saisies = []
    monkeypatch.setattr("jobsearch.actions.appliquer", lambda reg, emp, type_, d: saisies.append(emp) or "ok")
    t = agent_claude.lancer(reg, "jobroom")
    d = agent_claude.dossier_tache(t)
    prevu = json.loads((d / "donnees.json").read_text(encoding="utf-8"))
    assert [p["empreinte"] for p in prevu["preuves"]] == [e1]
    prevu["preuves"].append({"empreinte": e2})                       # la VM réécrit donnees.json
    (d / "donnees.json").write_text(json.dumps(prevu), encoding="utf-8")
    _evenements(t, {"type": "jobroom_fait", "empreinte": e2, "compteur": "1 → 2"},
                {"type": "jobroom_fait", "empreinte": e1, "compteur": "2 → 3"})
    assert agent_claude.relever(reg) == 1 and saisies == [e1]


def test_preparer_refuse_un_dossier_ou_un_lien_deja_la(reg, tmp_path, monkeypatch):
    monkeypatch.setattr("jobsearch.preremplissage.employeur",
                        lambda reg, emp: ("https://exemple.ch/postuler", {"prenom": "Camille"}, {}))
    cible = tmp_path / "fichiers-du-mac"
    cible.mkdir()
    (cible / "donnees.json").write_text("à garder", encoding="utf-8")
    taches = agent_claude.partage() / "taches"
    taches.mkdir(parents=True)
    os.symlink(cible, taches / "7")                                  # posé par la VM
    with pytest.raises(agent_claude.PreparationRefusee):
        agent_claude.preparer(reg, 7, "formulaire", "emp1")
    assert (cible / "donnees.json").read_text(encoding="utf-8") == "à garder"
    assert sorted(p.name for p in cible.iterdir()) == ["donnees.json"]
    (taches / "8").mkdir()                                            # un vrai dossier : refusé aussi
    with pytest.raises(agent_claude.PreparationRefusee):
        agent_claude.preparer(reg, 8, "formulaire", "emp1")
    # Rien ne traîne hors du partage : le dossier préparé à part est effacé.
    assert not [p for p in agent_claude.partage().parent.iterdir() if p.name.startswith(".tache-")]


def test_preparer_refuse_taches_en_lien(reg, tmp_path, monkeypatch):
    monkeypatch.setattr("jobsearch.preremplissage.employeur",
                        lambda reg, emp: ("https://exemple.ch/postuler", {}, {}))
    cible = tmp_path / "ailleurs"
    cible.mkdir()
    agent_claude.partage().mkdir(parents=True)
    os.symlink(cible, agent_claude.partage() / "taches")
    with pytest.raises(OSError):
        agent_claude.preparer(reg, 9, "formulaire", "emp1")
    assert list(cible.iterdir()) == []


def test_lancement_refuse_puis_lien_efface(reg, tmp_path, monkeypatch):
    e = annonce(reg, statut="retenue")
    monkeypatch.setattr("jobsearch.preremplissage.employeur", lambda reg, emp: ("https://exemple.ch/p", {}, {}))
    cible = tmp_path / "cible"
    cible.mkdir()
    taches = agent_claude.partage() / "taches"
    taches.mkdir(parents=True)
    prochain = (reg.cx.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM taches_claude").fetchone()[0]
                if reg.cx.execute("SELECT name FROM sqlite_master WHERE name='taches_claude'").fetchone() else 1)
    os.symlink(cible, taches / str(prochain))
    with pytest.raises(agent_claude.LancementImpossible, match="existe déjà"):
        agent_claude.lancer(reg, "formulaire", e)
    assert not os.path.lexists(taches / str(prochain)) and cible.exists() and agent_claude.LANCEES == []


def test_releve_ne_suit_pas_un_lien(reg, tmp_path, monkeypatch):
    e = annonce(reg, statut="retenue")
    monkeypatch.setattr("jobsearch.preremplissage.employeur", lambda reg, emp: ("https://exemple.ch/p", {}, {}))
    t = agent_claude.lancer(reg, "formulaire", e)
    ailleurs = tmp_path / "evenements-du-mac.jsonl"
    ailleurs.write_text(json.dumps({"type": "etat", "etat": "arret", "message": "x"}) + "\n", encoding="utf-8")
    os.symlink(ailleurs, agent_claude.dossier_tache(t) / "evenements.jsonl")
    assert agent_claude.relever(reg) == 0 and agent_claude.lire(reg, t)["etat"] == "en_cours"


def test_envoi_signale_ne_vaut_pas_envoi(reg, monkeypatch):
    lancees = []
    monkeypatch.setattr(agent_claude, "apres_envoi", lambda reg, emp: lancees.append(emp))
    monkeypatch.setattr("jobsearch.preremplissage.employeur", lambda reg, emp: ("https://exemple.ch/p", {}, {}))
    e = annonce(reg, statut="retenue")
    t = agent_claude.lancer(reg, "formulaire", e)
    j = agent_claude.lancer(reg, "jobroom")                          # attend que Chrome se libère
    assert agent_claude.lire(reg, j)["etat"] == "en_file"
    _evenements(t, {"type": "etat", "etat": "a_envoyer"},
                {"type": "envoyee", "empreinte": e, "url": "https://www.jobup.ch/fr/application/ok/"},
                {"type": "etat", "etat": "fait"})
    agent_claude.relever(reg)
    tache = agent_claude.lire(reg, t)
    assert tache["etat"] == "envoi_a_confirmer" and "Marquer envoyée" in tache["message"]
    assert reg.get(e)["statut"] == "retenue" and lancees == []         # rien de noté, pas de Job-Room
    assert not agent_claude.vue(tache)["active"] and agent_claude.lire(reg, j)["etat"] == "en_cours"
    assert not agent_claude.dossier_tache(t).exists()                 # CV et coordonnées effacés


def test_balayage_des_dossiers_restes(reg, monkeypatch):
    e = annonce(reg, statut="retenue")
    monkeypatch.setattr("jobsearch.preremplissage.employeur", lambda reg, emp: ("https://exemple.ch/p", {}, {}))
    t = agent_claude.lancer(reg, "formulaire", e)
    reste = agent_claude.partage() / "taches" / "999"
    (reste / "documents").mkdir(parents=True)                         # tâche inconnue de la base
    agent_claude.relever(reg)
    assert not reste.exists() and agent_claude.dossier_tache(t).exists()    # la tâche en cours garde le sien
    agent_claude.noter(reg, t, "arret", "arrêtée à la main")
    agent_claude.relever(reg)
    assert not agent_claude.dossier_tache(t).exists()


def test_notification_mac_deposee_pour_l_application(monkeypatch, tmp_path):
    """Sur Mac, dans l'application : la notification est déposée pour elle (elle la poste à son nom), avec la
    page à ouvrir et le bouton ; jamais osascript, jamais Chrome, jamais une adresse."""
    from jobsearch import hote
    from jobsearch.hote import macos
    lances = []
    monkeypatch.setattr(macos.subprocess, "run", lambda cmd, **kw: lances.append(cmd))
    monkeypatch.setattr(hote, "_impl", macos)
    monkeypatch.setenv("JOBSEARCH_NOTIFICATIONS", str(tmp_path / "notifications"))
    assert NOTIFIER("Piston · Formulaire rempli", "Relis", lien="/navigateur", telephone=False,
                    bouton="Relire le formulaire") == [hote.SYSTEME]
    assert NOTIFIER("Titre", "Texte", lien="http://localhost:8775/x", telephone=False)
    fichiers = sorted((tmp_path / "notifications").iterdir())
    assert [f.suffix for f in fichiers] == [".json", ".json"] and lances == []
    n = json.loads(fichiers[0].read_text(encoding="utf-8"))
    assert n == {"titre": "Formulaire rempli", "texte": "Relis", "urgent": False, "lien": "/navigateur",
                 "bouton": "Relire le formulaire"}                   # « Piston · » : déjà le nom de l'application
    assert json.loads(fichiers[1].read_text(encoding="utf-8"))["lien"] == "/"     # une adresse : l'accueil


def test_notification_mac_sans_application_par_osascript(monkeypatch):
    """Tableau de bord lancé à la main (développement) : une notification simple, par osascript seulement."""
    from jobsearch import hote
    from jobsearch.hote import macos
    commandes = []
    monkeypatch.setattr(macos.subprocess, "run",
                        lambda cmd, **kw: commandes.append(cmd) or subprocess.CompletedProcess(cmd, 0))
    monkeypatch.setattr(hote, "_impl", macos)
    NOTIFIER('Titre "x"', "Texte", telephone=False, bouton="Ouvrir")
    assert [c[0] for c in commandes] == ["osascript"] and '\\"x\\"' in commandes[0][-1]
    assert "Chrome" not in commandes[0][-1] and "do shell script" not in commandes[0][-1]


def test_bouton_passe_meme_notifications_coupees(monkeypatch):
    from jobsearch import hote, notify
    vus = []
    monkeypatch.setattr(notify, "reglages", lambda: {"notifications": {"macos": False}})
    monkeypatch.setattr(hote, "notifier", lambda *a, **k: vus.append((a, k)) or True)
    assert NOTIFIER("Info", "x", telephone=False) == []
    assert NOTIFIER("Agir", "x", telephone=False, bouton="Ouvrir") == [hote.SYSTEME]
    assert [a[0] for a, k in vus] == ["Agir"]


@pytest.mark.parametrize("lien, attendu", [
    ("/dossier/ab#retouches", "/dossier/ab#retouches"), (None, "/"), ("", "/"), ("navigateur", "/"),
    ("//exemple.ch/x", "/"), ("http://localhost/", "/"), ("javascript:alert(1)", "/"), ("/a\\b", "/"),
    ("/a\nb", "/"), ("/" + "x" * 600, "/" + "x" * 499)])
def test_lien_local(lien, attendu):
    from jobsearch.notify import lien_local
    assert lien_local(lien) == attendu


def test_alertes_windows_ouvrent_l_application_jamais_chrome(monkeypatch):
    """Sous Windows : une notification toast par l'API de Windows (WinRT), au nom de l'application, sans
    lancer aucun programme (ni PowerShell) ; texte échappé ; son bouton et un clic ramènent l'application
    (piston://), jamais Chrome."""
    from jobsearch import hote
    from jobsearch.hote import windows
    vus = []

    class Document:
        def load_xml(self, xml):
            self.xml = xml

    class Notification:
        def __init__(self, document):
            self.document = document

    class Gestionnaire:
        @staticmethod
        def create_toast_notifier(application="(paquet)"):
            class Notifieur:
                def show(self, notification):
                    vus.append((application, notification.document.xml))
            return Notifieur()

    def aucun_programme(*a, **k):
        raise AssertionError("une notification ne lance aucun programme")
    monkeypatch.setattr(windows, "_api_toast", lambda: (Document, Notification, Gestionnaire))
    monkeypatch.setattr(windows, "paquet", lambda: None)
    monkeypatch.setattr(subprocess, "Popen", aucun_programme)
    monkeypatch.setattr(subprocess, "run", aucun_programme)
    monkeypatch.setattr(hote, "_impl", windows)
    assert NOTIFIER("Titre", "Texte '@ <b>piège</b>", telephone=False, bouton="Ouvrir l'application")
    (application, xml), = vus
    assert application == "app.rechercheemploi.piston"
    assert "piston://ouvrir" in xml and "Ouvrir l&apos;application" in xml
    assert "&apos;@" in xml and "<b>" not in xml and "Chrome" not in xml and "http" not in xml

    # Installée par le Microsoft Store : la notification est signée par l'application du paquet.
    monkeypatch.setattr(windows, "paquet", lambda: "Piston_8wekyb3d8bbwe")
    assert NOTIFIER("Titre", "Texte", telephone=False)
    assert vus[-1][0] == "(paquet)" and "piston://ouvrir" in vus[-1][1]


def test_alerte_windows_refusee_sans_planter(monkeypatch):
    """WinRT absent ou notification refusée par Windows : faux, jamais une exception chez l'appelant."""
    from jobsearch.hote import windows

    def refuse():
        raise OSError("refusée")
    assert windows._toast("<toast/>", api=refuse) is False
    monkeypatch.setattr(windows, "_api_toast", lambda: (_ for _ in ()).throw(ImportError("winrt")))
    assert windows.notifier("T", "x") is False


def test_noter_une_seule_notification_sans_chrome_ni_adresse(reg, monkeypatch):
    vues = []
    monkeypatch.setattr("jobsearch.notify.notifier", lambda *a, **k: vues.append((a, k)))
    monkeypatch.setattr("jobsearch.preremplissage.employeur", lambda reg, emp: ("https://exemple.ch/p", {}, {}))
    e = annonce(reg, statut="retenue")
    t = agent_claude.lancer(reg, "formulaire", e)
    agent_claude.noter(reg, t, "arret", "panne")
    (a, k), = vues
    assert k["lien"] == "/annonce/%s" % e and k["bouton"] and k["urgent"]
    assert "Chrome" not in " ".join(map(str, a))


def test_politique_chrome_sans_pages_locales():
    assert "file://*" in vm.POLITIQUE_CHROME["URLBlocklist"]
    assert '"URLBlocklist": ["file://*"' in vm.POSER_POLITIQUE        # reposée à chaque démarrage, comme root
    s = vm.LANCER % {"donnees": "/donnees", "code": "c", "port": 8776, "ecran": 8777, "vnc": 5901, "devtools": 9222}
    assert "sudo" not in s                                             # le compte de la VM n'en a pas besoin


@pytest.mark.skipif(sys.platform.startswith("win"), reason="Lima : Mac et Linux")
def test_limactl_de_l_application_sans_repli(monkeypatch, tmp_path):
    ailleurs = tmp_path / "bin"
    ailleurs.mkdir()
    (ailleurs / "limactl").write_text("")
    os.chmod(ailleurs / "limactl", 0o755)
    monkeypatch.setenv("PATH", str(ailleurs))
    monkeypatch.setenv("JOBSEARCH_LIMACTL", str(tmp_path / "absent"))     # l'application : seulement le sien
    with pytest.raises(vm.VMImpossible):
        vm.limactl()
    monkeypatch.delenv("JOBSEARCH_LIMACTL")                                # développement : celui du PATH
    assert vm.limactl() == str(ailleurs / "limactl")
    monkeypatch.setenv("PATH", str(tmp_path / "vide"))
    with pytest.raises(vm.VMImpossible):
        vm.limactl()
