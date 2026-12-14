"""La machine virtuelle, sans la lancer : configuration Lima et commandes passées."""

import json
import subprocess

import pytest

from jobsearch import hote, vm


@pytest.fixture
def lima(monkeypatch, tmp_path):
    """Lima simulé : garde les commandes, tient l'état de l'instance."""
    etat = {"instance": None}
    commandes = []

    def executer(cmd, **kw):
        commandes.append(cmd[1:])
        if cmd[1] == "list":
            out = json.dumps(etat["instance"]) if etat["instance"] else ""
            return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")
        if cmd[1] == "create":
            etat["instance"] = {"name": "jobsearch", "status": "Stopped"}
        if cmd[1] == "start":
            etat["instance"]["status"] = "Running"
        if cmd[1] == "shell" and "poweroff" in cmd or cmd[1:3] == ["stop", "--force"]:
            etat["instance"]["status"] = "Stopped"
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
    monkeypatch.setattr(vm, "EXECUTER", executer)
    monkeypatch.setattr(vm, "HYPERVISEUR", "lima")
    monkeypatch.setattr(vm, "limactl", lambda: "/opt/homebrew/bin/limactl")
    monkeypatch.setattr(vm, "DATA", tmp_path)
    monkeypatch.setattr("jobsearch.travailleur.jeton.DATA", tmp_path)
    return etat, commandes


def test_la_vm_ne_voit_que_le_dossier_partage(tmp_path, monkeypatch):
    monkeypatch.setattr("jobsearch.travailleur.jeton.DATA", tmp_path)
    c = vm.configuration()
    assert c["vmType"] == "vz" and c["mounts"] == [
        {"location": str(tmp_path / "partage-vm"), "mountPoint": "/donnees", "writable": True}]
    from conftest import POSIX
    assert not POSIX or (tmp_path / "partage-vm").stat().st_mode & 0o777 == 0o700
    assert c["portForwards"][0] == {"guestPort": 8776, "hostIP": "127.0.0.1", "hostPort": 8776}
    assert c["portForwards"][1] == {"guestPort": 8777, "hostIP": "127.0.0.1", "hostPort": 8777}   # l'écran
    assert c["portForwards"][2]["ignore"] is True and c["portForwards"][3]["ignore"] is True   # aucun autre port
    assert "claude.ai/install.sh" in c["provision"][1]["script"] and "astral.sh/uv" in c["provision"][1]["script"]
    systeme = c["provision"][0]["script"]
    assert "dl.google.com/linux/direct/google-chrome-stable_current_${ARCH}.deb" in systeme
    assert "dpkg --print-architecture" in systeme and "linux-${NODE_ARCH}.tar.xz" in systeme
    assert "sha256sum -c" in systeme and vm.MCP_CHROME in systeme


def test_lancer_ecran_et_chrome_sur_la_seule_boucle_locale():
    s = vm.LANCER % {"donnees": "/donnees", "code": "c", "port": 8776, "ecran": 8777, "vnc": 5901, "devtools": 9222}
    assert '"PasswordManagerEnabled": false' in vm.POSER_POLITIQUE and '"BrowserSignin": 0' in vm.POSER_POLITIQUE
    assert "-localhost yes" in s and "-rfbauth" in s                  # VNC : boucle locale de la VM, mot de passe
    assert "--remote-debugging-address=127.0.0.1" in s               # DevTools jamais exposé
    assert "JOBSEARCH_VM=1" in s


def test_lima_embarque_et_rangé_dans_les_donnees(monkeypatch, tmp_path):
    exe = tmp_path / "limactl"
    exe.write_text("")
    monkeypatch.setenv("JOBSEARCH_LIMACTL", str(exe))
    monkeypatch.setattr(vm, "DATA", tmp_path)
    assert vm.limactl() == str(exe) and vm.environnement_lima()["LIMA_HOME"] == str(tmp_path / "lima")


def test_mot_de_passe_de_l_ecran(monkeypatch, tmp_path):
    monkeypatch.setattr("jobsearch.travailleur.jeton.DATA", tmp_path)
    m = vm.ecran_motdepasse()
    f = tmp_path / "partage-vm" / "ecran.motdepasse"
    from conftest import POSIX
    assert len(m) == 8 and (not POSIX or f.stat().st_mode & 0o777 == 0o600) and vm.ecran_motdepasse() == m
    assert vm.adresse_ecran().startswith("http://127.0.0.1:8777/vnc.html?") and "password=" + m in vm.adresse_ecran()


def test_demarrer_cree_installe_et_lance(lima, monkeypatch, tmp_path):
    etat, commandes = lima
    monkeypatch.setattr(vm, "travailleur_etat", lambda: {"version": "1", "moteur": {"connecte": False}})
    assert vm.demarrer(attente_s=1)["version"] == "1"
    verbes = [c[0] for c in commandes]
    assert verbes.index("create") < verbes.index("start") < verbes.index("copy")
    assert (tmp_path / "partage-vm" / "travailleur.jeton").exists() and (tmp_path / "vm" / "jobsearch.yaml").exists()
    scripts = " ".join(c[-1] for c in commandes if c[0] == "shell")
    assert "uv pip install" in scripts and "jobsearch\" travailleur" in scripts and "JOBSEARCH_DATA=/donnees" in scripts
    copie = next(c for c in commandes if c[0] == "copy")
    assert copie[-1] == "jobsearch:code-jobsearch"


def test_copie_du_code_sans_donnees(tmp_path):
    vm.copie_du_code(tmp_path)
    assert (tmp_path / "pyproject.toml").exists() and (tmp_path / "src" / "jobsearch" / "vm" / "__init__.py").exists()
    assert (tmp_path / "config" / "settings.yaml").exists()
    assert not (tmp_path / "data").exists() and not list(tmp_path.rglob("__pycache__"))


def test_connexion_exige_une_vm_demarree(lima):
    with pytest.raises(vm.VMImpossible, match="arrêtée : rouvre la connexion"):
        vm.connexion()


def test_demarrer_relance_une_vm_dite_allumee_qui_ne_repond_plus(lima, monkeypatch):
    """Fermer puis rouvrir l'application en une minute : Lima dit encore « Running » (son agent s'éteint),
    mais la VM ne répond plus. Le démarrage termine l'agent et rallume la VM au lieu d'échouer."""
    etat, commandes = lima
    etat["instance"] = {"name": "jobsearch", "status": "Running"}
    sourde = vm.EXECUTER

    def executer(cmd, **kw):
        if cmd[1] == "shell" and cmd[-1] == "true" and etat["instance"]["status"] == "Running":
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="instance is stopped")
        return sourde(cmd, **kw)
    monkeypatch.setattr(vm, "EXECUTER", executer)
    monkeypatch.setattr(vm, "_tuer_agents", lambda: etat["instance"].update(status="Stopped"))
    monkeypatch.setattr(vm, "etat_a_jour", lambda: None)
    monkeypatch.setattr(vm, "ports_a_jour", lambda i: True)
    monkeypatch.setattr(vm, "travailleur_etat", lambda: {"version": "1"})
    assert vm.demarrer(attente_s=1)["version"] == "1"
    assert ["start", "--tty=false", "jobsearch"] in commandes


def test_vm_eteinte_et_demarrage_en_arriere_plan(lima, monkeypatch, tmp_path):
    etat, _ = lima
    monkeypatch.setattr(vm, "en_demarrage", lambda: False)
    assert not vm.eteinte()                                   # pas de VM : rien à rallumer ici
    etat["instance"] = {"name": "jobsearch", "status": "Stopped"}
    assert vm.eteinte()
    monkeypatch.setattr(vm, "en_demarrage", lambda: True)
    assert not vm.eteinte()                                   # un démarrage est déjà en route
    lances = []
    vm.demarrer_en_arriere_plan(popen=lambda cmd, **kw: lances.append((cmd, kw)))
    assert "'vm', 'demarrer'" in lances[0][0][-1] and all(lances[0][1][k] == v for k, v in hote.options_groupe().items())


def test_deconnexion_dans_la_vm(lima):
    etat, commandes = lima
    with pytest.raises(vm.VMImpossible, match="arrêtée"):
        vm.deconnexion()
    etat["instance"] = {"name": "jobsearch", "status": "Running"}
    assert "déconnecté" in vm.deconnexion()
    assert any(c[0] == "shell" and "claude auth logout" in c[-1] for c in commandes)


def test_vm_allumee_a_jour_rien_a_refaire(lima, monkeypatch):
    """VM déjà allumée et travailleur sur le code du Mac : ni copie ni relance."""
    etat, commandes = lima
    etat["instance"] = {"name": "jobsearch", "status": "Running"}
    monkeypatch.setattr(vm, "ports_a_jour", lambda i: True)
    monkeypatch.setattr(vm, "travailleur_etat", lambda: {"version": "1", "code": vm.empreinte_code()})
    assert vm.demarrer(attente_s=1)["code"] == vm.empreinte_code()
    assert not [c for c in commandes if c[0] in ("copy", "shell", "start")]


def test_vm_allumee_sur_un_vieux_code_reinstallee(lima, monkeypatch):
    """VM restée allumée pendant une mise à jour : son travailleur tourne sur l'ancien code
    (Indeed y plantait, « list index out of range ») ; demarrer le réinstalle et le relance."""
    etat, commandes = lima
    etat["instance"] = {"name": "jobsearch", "status": "Running"}
    monkeypatch.setattr(vm, "ports_a_jour", lambda i: True)
    reponses = iter([{"version": "1", "code": "ancien"}, {"version": "1", "code": vm.empreinte_code()}])
    monkeypatch.setattr(vm, "travailleur_etat", lambda: next(reponses))
    vm.demarrer(attente_s=1)
    verbes = [c[0] for c in commandes]
    assert "copy" in verbes and "start" not in verbes
    assert "jobsearch\" travailleur" in " ".join(c[-1] for c in commandes if c[0] == "shell")


def test_empreinte_du_code_suit_la_copie(tmp_path):
    """Le travailleur calcule l'empreinte sur sa copie : elle doit égaler celle du Mac."""
    vm.copie_du_code(tmp_path)
    assert vm.empreinte_code(tmp_path) == vm.empreinte_code()
    (tmp_path / "src" / "jobsearch" / "vm.py").write_text("# autre\n")
    assert vm.empreinte_code(tmp_path) != vm.empreinte_code()


def test_vm_eteinte_au_code_deja_installe_pas_reinstallee(lima, monkeypatch):
    """L'application éteint la VM en partant : au lancement suivant, la VM redémarre sans recopier
    le code s'il n'a pas changé (l'écran d'attente reste court)."""
    etat, commandes = lima
    etat["instance"] = {"name": "jobsearch", "status": "Stopped"}
    monkeypatch.setattr(vm, "ports_a_jour", lambda i: True)
    monkeypatch.setattr(vm, "code_installe", lambda: vm.empreinte_code())
    monkeypatch.setattr(vm, "travailleur_etat", lambda: {"version": "1", "code": vm.empreinte_code()})
    etapes = []
    vm.demarrer(attente_s=1, annoncer=etapes.append)
    verbes = [c[0] for c in commandes]
    assert "start" in verbes and "copy" not in verbes
    assert "uv pip install" not in " ".join(c[-1] for c in commandes if c[0] == "shell")
    assert etapes[0] == "Démarrage de la machine virtuelle" and etapes[-1] == "Lancement du travailleur"


def test_installation_marquee_a_la_fin(lima):
    etat, commandes = lima
    etat["instance"] = {"name": "jobsearch", "status": "Running"}
    vm.installer_code()
    scripts = [c[-1] for c in commandes if c[0] == "shell"]
    i = next(i for i, s in enumerate(scripts) if "uv pip install" in s)
    assert any(vm.MARQUE_CODE in s and vm.empreinte_code() in s for s in scripts[i + 1:])


def test_arreter_a_la_fermeture(lima, monkeypatch):
    """Le système de la VM s'éteint lui-même (`limactl stop` seul ne l'arrête pas) ; puis plus aucun agent."""
    etat, commandes = lima
    etat["instance"] = {"name": "jobsearch", "status": "Stopped"}
    assert "déjà arrêtée" in vm.arreter() and not [c for c in commandes if c[0] in ("stop", "shell")]
    etat["instance"]["status"] = "Running"
    tues = []
    monkeypatch.setattr(vm, "_tuer_agents", lambda: tues.append(1))
    assert vm.arreter() == "Machine virtuelle arrêtée." and tues
    assert any(c[0] == "shell" and "poweroff" in c for c in commandes) and not [c for c in commandes if c[0] == "stop"]


def test_arret_force_si_la_vm_ne_s_eteint_pas(lima, monkeypatch):
    etat, commandes = lima
    etat["instance"] = {"name": "jobsearch", "status": "Running"}
    sourde = lambda cmd, **kw: (commandes.append(cmd[1:]),
                                 cmd[1:3] == ["stop", "--force"] and etat["instance"].update(status="Stopped"),
                                 subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(etat["instance"]) if cmd[1] == "list" else "",
                                                             stderr=""))[-1]
    monkeypatch.setattr(vm, "EXECUTER", sourde)
    monkeypatch.setattr(vm.time, "sleep", lambda s: None)
    vm._arreter_vm(attente_s=0)
    assert ["stop", "--force", "jobsearch"] in commandes


@pytest.mark.skipif(not __import__("conftest").POSIX, reason="Lima et ses signaux : Mac et Linux")
def test_agents_orphelins_termines(monkeypatch, tmp_path):
    """Des agents Lima restés derrière (le 25.11 : quatre pour une VM) sont terminés, SIGKILL s'il le faut."""
    monkeypatch.setattr(vm, "DATA", tmp_path)
    monkeypatch.setattr(vm, "HYPERVISEUR", "lima")
    prise = str(tmp_path / "lima" / vm.nom() / "ha.sock")
    vivants = {101, 102}
    ps = lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, stderr="", stdout="".join(
        " %d /app/limactl hostagent --socket %s emploi\n" % (p, prise) for p in sorted(vivants))
        + " 200 /opt/homebrew/bin/limactl hostagent --socket /ailleurs/ha.sock autre\n")
    monkeypatch.setattr(vm, "EXECUTER", ps)
    assert vm._agents() == [101, 102]
    signaux = []

    def tuer(pid, sig):
        signaux.append((pid, sig))
        if sig == 9:
            vivants.discard(pid)
    monkeypatch.setattr(vm.os, "kill", tuer)
    monkeypatch.setattr(vm.time, "sleep", lambda s: None)
    vm._tuer_agents()
    assert not vivants and (101, 15) in signaux and (101, 9) in signaux and all(p != 200 for p, _ in signaux)


def test_avancement_du_premier_demarrage(lima, monkeypatch):
    """La première fois, l'avancement suit création, système, application et lancement ; les durées mesurées
    servent d'estimation la fois suivante. Pendant une étape, la barre avance sans annoncer fini."""
    etat, _ = lima
    monkeypatch.setattr(vm, "code_installe", lambda: None)
    monkeypatch.setattr(vm, "installer_code", lambda: None)
    monkeypatch.setattr(vm, "travailleur_etat", lambda: {"version": "1", "code": vm.empreinte_code()})
    vus = []
    monkeypatch.setattr(vm, "creer", lambda: vus.append(vm.avancement()) or etat.update(
        instance={"name": "jobsearch", "status": "Stopped"}))
    monkeypatch.setattr(vm, "en_demarrage", lambda: True)
    vm.demarrer(attente_s=1)
    a = vus[0]
    assert a["en_cours"] and a["premiere"] and a["detail"].startswith("Téléchargement d'Ubuntu")
    assert [e["id"] for e in a["etapes"]] == ["creation", "systeme", "installation", "lancement"]
    assert [e["etat"] for e in a["etapes"]] == ["en_cours", "a_faire", "a_faire", "a_faire"]
    assert 0 <= a["pourcentage"] < 20 and a["reste_min"] >= 20
    monkeypatch.setattr(vm, "en_demarrage", lambda: False)
    fin = vm.avancement()
    assert fin["fini"] and fin["pourcentage"] == 100 and not fin["erreur"]
    assert all(e["etat"] == "faite" for e in fin["etapes"])
    assert set(json.loads((vm.DATA / "vm" / "durees.json").read_text())) == {"creation", "systeme", "installation",
                                                                            "lancement"}


def test_avancement_plafonne_dans_une_etape(tmp_path, monkeypatch):
    """Une étape plus longue que prévu ne fige pas la barre (essai Windows : « 95 % » sans savoir si ça
    attendait) et ne la finit jamais ; l'écran le dit (`depasse`), puis propose la relance (`bloquee`)."""
    monkeypatch.setattr(vm, "DATA", tmp_path)
    monkeypatch.setattr(vm, "en_demarrage", lambda: True)
    a = vm.Avancement(["demarrage", "verification", "lancement"], False, lambda t: None)
    a.etape("demarrage")
    attendue = vm.ETAPES["demarrage"][2]
    total = sum(vm.ETAPES[i][2] for i in ("demarrage", "verification", "lancement"))
    debut = a.etat["debut_etape"]
    a_l_heure = vm.avancement(maintenant=debut + attendue * .5)
    assert not a_l_heure["depasse"] and not a_l_heure["bloquee"]
    au_plafond = vm.avancement(maintenant=debut + attendue * vm.PLAFOND_ETAPE)
    assert au_plafond["pourcentage"] == int(100 * attendue * vm.PLAFOND_ETAPE / total)
    plus_tard = vm.avancement(maintenant=debut + attendue * 2)
    assert plus_tard["depasse"] and not plus_tard["bloquee"]
    assert au_plafond["pourcentage"] < plus_tard["pourcentage"] < int(100 * attendue / total)
    loin = vm.avancement(maintenant=debut + 3600)                      # l'étape dure bien plus que prévu
    assert loin["bloquee"] and loin["ecoule_min"] == 60 and loin["pourcentage"] <= int(100 * attendue / total)
    a.etape("installation", remplace="verification")                 # le code a changé
    assert [e["id"] for e in vm.avancement()["etapes"]] == ["demarrage", "installation", "lancement"]
    a.finir(erreur="démarrage refusé par Lima")
    monkeypatch.setattr(vm, "en_demarrage", lambda: False)
    e = vm.avancement()
    assert not e["en_cours"] and not e["fini"] and "Lima" in e["erreur"]
    assert e["etape_echouee"] == vm.ETAPES["installation"][1] and not e["bloquee"]
    journal = (tmp_path / "logs" / "vm.log").read_text(encoding="utf-8")
    assert "étape demarrage faite en" in journal and "échec à l'étape installation" in journal


def test_part_faite_ne_finit_jamais_l_etape():
    assert vm._part_faite(0, 100) == 0
    assert vm._part_faite(50, 100) == .5
    parts = [vm._part_faite(t, 100) for t in (95, 150, 300, 1000, 10 ** 6)]
    assert parts == sorted(parts) and all(p < 1 for p in parts)
    assert vm._part_faite(10, 0) == vm.PLAFOND_ETAPE


def test_relancer_sans_perdre_le_demarrage_en_cours(tmp_path, monkeypatch):
    """« Relancer le démarrage » : rien n'est relancé par-dessus un démarrage qui tourne, sauf s'il semble
    bloqué (forcer) ; il est alors arrêté d'abord."""
    monkeypatch.setattr(vm, "DATA", tmp_path)
    lances, arretes = [], []
    monkeypatch.setattr(vm, "demarrer_en_arriere_plan", lambda: lances.append(1))
    monkeypatch.setattr(vm, "_arreter_demarrage", lambda: arretes.append(1))
    monkeypatch.setattr(vm.time, "sleep", lambda s: None)
    monkeypatch.setattr(vm, "en_demarrage", lambda: True)
    assert vm.relancer() is False and not lances and not arretes
    assert vm.relancer(forcer=True) is True and lances == [1] and arretes == [1]
    monkeypatch.setattr(vm, "en_demarrage", lambda: False)
    assert vm.relancer() is True and lances == [1, 1] and arretes == [1]


def test_arreter_demarrage_tue_le_processus_note_et_ses_enfants(tmp_path, monkeypatch):
    import psutil
    monkeypatch.setattr(vm, "DATA", tmp_path)
    (tmp_path / "vm").mkdir()
    (tmp_path / "vm" / "demarrage.json").write_text(json.dumps({"pid": 4321}))
    tues = []

    class Proc:
        def __init__(self, pid):
            self.pid = pid

        def children(self, recursive=False):
            return [Proc(4322)]

        def kill(self):
            tues.append(self.pid)
    monkeypatch.setattr(psutil, "Process", Proc)
    monkeypatch.setattr(psutil, "wait_procs", lambda procs, timeout: ([], []))
    vm._arreter_demarrage()
    assert tues == [4321, 4322]
    (tmp_path / "vm" / "demarrage.json").write_text(json.dumps({"pid": vm.os.getpid()}))
    tues.clear()
    vm._arreter_demarrage()                                             # jamais soi-même
    assert tues == []


def test_echec_oublie_quand_la_vm_repond(lima, monkeypatch):
    """Un échec noté ne s'affiche plus quand la VM, allumée hors de ce démarrage, répond sur le bon code."""
    etat, _ = lima
    etat.update(instance={"name": "jobsearch", "status": "Running"})
    a = vm.Avancement(["demarrage", "verification", "lancement"], False, lambda t: None)
    a.etape("demarrage")
    a.finir(erreur="le travailleur ne répond pas")
    monkeypatch.setattr(vm, "en_demarrage", lambda: False)
    assert vm.avancement()["erreur"]
    monkeypatch.setattr(vm, "travailleur_etat", lambda: {"version": "1", "code": vm.empreinte_code()})
    vm.demarrer(attente_s=1)
    e = vm.avancement()
    assert e["fini"] and not e["erreur"] and not e["etape_echouee"]


def test_installation_interrompue_reprend_a_l_etape_systeme(lima, monkeypatch):
    """Une première installation interrompue : le démarrage suivant le montre comme « Système » (15 à 30 min),
    pas comme un démarrage de 45 s qui resterait figé."""
    etat, _ = lima
    etat.update(instance={"name": "jobsearch", "status": "Stopped"})
    vus = []
    monkeypatch.setattr(vm.lima, "systeme_a_installer", lambda: True, raising=False)
    monkeypatch.setattr(vm.lima, "allumer", lambda: vus.append(vm.avancement()) or etat.update(
        instance={"name": "jobsearch", "status": "Running"}))
    monkeypatch.setattr(vm, "code_installe", lambda: vm.empreinte_code())
    monkeypatch.setattr(vm, "installer_moteurs", lambda: None)
    monkeypatch.setattr(vm, "travailleur_etat", lambda: {"version": "1", "code": vm.empreinte_code()})
    monkeypatch.setattr(vm, "en_demarrage", lambda: True)
    vm.demarrer(attente_s=1)
    a = vus[0]
    assert a["premiere"] and [e["id"] for e in a["etapes"]] == ["systeme", "verification", "lancement"]
    assert a["detail"] == vm.ETAPES["systeme"][1]


def test_en_demarrage_suit_le_verrou(tmp_path, monkeypatch):
    from jobsearch import hote
    monkeypatch.setattr(vm, "DATA", tmp_path)
    assert not vm.en_demarrage()
    (tmp_path / "vm").mkdir()
    with open(tmp_path / "vm" / "demarrer.lock", "a+") as v:
        assert hote.prendre(v)
        assert vm.en_demarrage()
    assert not vm.en_demarrage()


def test_disque_plein_avant_la_creation(lima, monkeypatch):
    """Disque du Mac presque plein : rien n'est créé ni démarré, et le message le dit en clair
    (sinon la VM ne rend que des « Input/output error »)."""
    etat, commandes = lima
    monkeypatch.setattr(vm, "espace_libre_go", lambda: 0.2)
    from jobsearch import hote
    with pytest.raises(vm.VMImpossible, match="disque de %s est presque plein \\(204 Mo libres\\).*15 Go" % hote.libelle("ton")):
        vm.demarrer(attente_s=1)
    assert not any(c[0] in ("create", "start") for c in commandes)


def test_creer_exige_plus_de_place_que_demarrer(lima, monkeypatch):
    etat, commandes = lima
    monkeypatch.setattr(vm, "espace_libre_go", lambda: 8.0)
    with pytest.raises(vm.VMImpossible, match="15 Go"):
        vm.demarrer(attente_s=1)
    etat["instance"] = {"name": "jobsearch", "status": "Stopped"}
    monkeypatch.setattr(vm, "travailleur_etat", lambda: {"version": "1"})
    assert vm.demarrer(attente_s=1)["version"] == "1"          # 8 Go suffisent pour démarrer


def test_connexion_refusee_disque_plein(lima, monkeypatch):
    etat, commandes = lima
    etat["instance"] = {"name": "jobsearch", "status": "Running"}
    monkeypatch.setattr(vm, "espace_libre_go", lambda: 1.5)
    with pytest.raises(vm.VMImpossible, match="1.5 Go libres"):
        vm.connexion()
    assert not any(c[0] == "shell" for c in commandes)


def test_espace_inconnu_ne_bloque_rien(monkeypatch):
    monkeypatch.setattr(vm, "espace_libre_go", lambda: None)
    assert vm.disque_plein(15) is None


# --- Le travailleur ne répond pas : ce qu'en voit la VM, gardé dans le diagnostic ------------------


class _Hyperviseur:
    """Un hyperviseur dont seule la sonde du travailleur répond (sortie de SONDER_TRAVAILLEUR)."""

    def __init__(self, sortie=None, echec=None):
        self.sortie, self.echec, self.scripts = sortie, echec, []

    def shell(self, script, timeout=600, root=False, **kw):
        self.scripts.append(script)
        if self.echec:
            raise self.echec
        return subprocess.CompletedProcess([], 0, stdout=self.sortie, stderr="")


def _injoignable(message="travailleur injoignable (ConnectError)", cause=None):
    from jobsearch import moteur
    ex = moteur.MoteurImpossible(message)
    ex.__cause__ = cause
    return ex


def _connexion_refusee():
    import httpx
    return _injoignable(cause=httpx.ConnectError("refusé"))


@pytest.fixture
def sonde(monkeypatch, tmp_path):
    monkeypatch.setattr(vm, "DATA", tmp_path)
    monkeypatch.setattr("jobsearch.travailleur.jeton.DATA", tmp_path)

    def poser(sortie=None, echec=None):
        h = _Hyperviseur(sortie, echec)
        monkeypatch.setattr(vm, "hyperviseur", lambda: h)
        return h
    return poser


def _journal_vm(tmp_path):
    f = tmp_path / "logs" / "vm.log"
    return f.read_text(encoding="utf-8") if f.exists() else ""


def test_travailleur_arrete_au_lancement(sonde, tmp_path):
    jeton = "Abcdefghijklmnopqrstuvwxyz0123456789"
    h = sonde("processus=aucun\nsonde=impossible\n--- journal\nTraceback (most recent call last):\n"
              "OSError: [Errno 98] address already in use\nvaleur %s\n" % jeton)
    m = vm.travailleur_injoignable(_connexion_refusee())
    assert m.startswith("le travailleur s'est arrêté juste après son lancement, port 8776")
    assert str(tmp_path / "partage-vm" / "logs" / "travailleur.log") in m      # le vrai journal, dans le partage
    assert "Traceback" not in m and "Errno" not in m                          # jamais de sortie brute à l'écran
    j = _journal_vm(tmp_path)
    assert "hôte « connexion refusée »" in j and "processus=aucun" in j
    assert "travailleur.log | OSError: [Errno 98] address already in use" in j
    assert jeton not in j and "[masqué]" in j                                 # suite opaque jamais recopiée
    assert "8776" in h.scripts[0] and "/donnees/logs/travailleur.log" in h.scripts[0]
    assert "Authorization" not in h.scripts[0] and "jeton" not in h.scripts[0].lower()   # sonde sans jeton


def test_travailleur_vivant_sans_ecoute(sonde):
    sonde("processus=123\necoute=non\nhttp=aucune\n--- journal\n")
    assert "tourne dans la machine virtuelle mais n'écoute pas" in vm.travailleur_injoignable(_connexion_refusee())


def test_travailleur_joignable_dans_la_vm_mais_pas_depuis_l_hote(sonde, tmp_path):
    sonde("processus=123\necoute=oui\nhttp=401\n--- journal\nINFO: Uvicorn running on http://127.0.0.1:8776\n")
    m = vm.travailleur_injoignable(_connexion_refusee())
    assert "répond dans la machine virtuelle, mais pas depuis l'ordinateur (connexion refusée)" in m
    assert "relais des ports" in m and "http=401" in _journal_vm(tmp_path)


def test_travailleur_repond_par_une_erreur(sonde):
    sonde("processus=123\necoute=oui\nhttp=401\n--- journal\n")
    assert "répond, mais par une erreur (jeton refusé (HTTP 401))" in vm.travailleur_injoignable(
        _injoignable("travailleur : jeton refusé"))
    assert "par une erreur (HTTP 500)" in vm.travailleur_injoignable(_injoignable("travailleur : HTTP 500"))


def test_raison_de_l_hote_sans_texte_brut():
    import httpx
    assert vm._raison_hote(None) == "aucun essai"
    assert vm._raison_hote(_injoignable(cause=httpx.ReadTimeout("t"))) == "pas de réponse dans le délai"
    assert vm._raison_hote(_injoignable(cause=httpx.RemoteProtocolError("x"))) == "connexion coupée (RemoteProtocolError)"
    assert vm._raison_hote(RuntimeError("chemin C:\\Users\\quelqu'un")) == "erreur RuntimeError"


def test_sonde_impossible_ne_masque_pas_l_echec(sonde, tmp_path):
    sonde(echec=subprocess.TimeoutExpired("wsl.exe", 60))
    m = vm.travailleur_injoignable(_connexion_refusee())
    assert m.startswith("le travailleur ne répond pas (connexion refusée), port 8776")
    assert "sonde=impossible (TimeoutExpired)" in _journal_vm(tmp_path)


def test_lancement_garde_le_dernier_echec(lima, monkeypatch, tmp_path):
    """L'attente ne masque plus l'exception du dernier essai : l'échec de l'étape « lancement » la nomme."""
    monkeypatch.setattr(vm, "travailleur_etat", lambda: (_ for _ in ()).throw(_connexion_refusee()))
    with pytest.raises(vm.VMImpossible, match="connexion refusée"):
        vm.demarrer(attente_s=0.05)
    e = vm.avancement()
    assert e["erreur"] and "connexion refusée" in vm.diagnostic()["erreur"]
    assert "travailleur injoignable sur le port 8776" in _journal_vm(tmp_path)


def test_ce_qui_doit_durer_part_dans_sa_propre_session():
    """Sous WSL, un `nohup … &` meurt avec la session wsl.exe qui l'a lancé (microsoft/WSL#5143, constaté le
    12.12.2026) : travailleur, écran, Chrome et relais partent par `setsid -f`, entrée sur /dev/null."""
    import re
    from jobsearch.vm import wsl
    lancer = vm.LANCER % {"donnees": "/donnees", "code": "c", "port": 8776, "ecran": 8777, "vnc": 5901, "devtools": 9222}
    isoler = wsl.ISOLER % {"netns": "n", "hote": "10.200.0.1", "isolee": "10.200.0.2", "compte": "piston",
                           "donnees": "/donnees", "vnc": 5901, "devtools": 9222}
    for script in (lancer, isoler):
        assert "nohup" not in script and not re.search(r"2>&1 &(\s|$)", script)
    for commande in ("Xvnc", "openbox", "google-chrome", "websockify", '"$HOME/venv/bin/jobsearch" travailleur'):
        assert re.search(r"setsid -f " + re.escape(commande), lancer), commande
    assert lancer.rstrip().endswith('travailleur.log 2>&1 < /dev/null')
    # ISOLER (root) : écran et Chrome par D (setsid -f au nom du compte), relais socat par setsid -f
    assert "U setsid -f sh -c 'exec \"$@\" >> \"$0\" 2>&1'" in isoler
    for commande in ("ecran.log Xvnc", "ecran.log openbox", "chrome.log google-chrome"):
        assert "D /donnees/logs/" + commande in isoler, commande
    for port in (9222, 5901):
        assert "U setsid -f socat TCP-LISTEN:%d" % port in isoler


def test_journaux_de_la_vm_au_compte_jamais_ouverts_par_root():
    """Créés par root sous WSL, les journaux lui restaient (drvfs, 700/600) : le compte ne pouvait plus y écrire
    et le travailleur ne démarrait pas (« /donnees/logs/ecran.log: Permission denied », CI du 12.12.2026)."""
    import re
    from jobsearch.vm import wsl
    isoler = wsl.ISOLER % {"netns": "n", "hote": "10.200.0.1", "isolee": "10.200.0.2", "compte": "piston",
                           "donnees": "/donnees", "vnc": 5901, "devtools": 9222}
    monter = wsl.MONTER % {"donnees": "/donnees", "source": "D:/partage-vm", "compte": "piston"}
    assert not re.search(r">>? */donnees", isoler) and "mkdir -p /donnees/logs" not in isoler   # root n'y écrit rien
    assert "if [ -L /donnees/logs ]; then rm -f /donnees/logs; fi" in monter                    # pas de lien suivi
    assert "chown -h $U:$G /donnees/logs && chmod 700 /donnees/logs" in monter
    assert "find /donnees/logs -maxdepth 1 -type f ! -user $U -exec chown -h $U:$G {} +" in monter
    assert monter.index("mount -t drvfs") < monter.index("chown -h")                          # après le montage


def test_empreinte_du_code_dans_le_meme_ordre_partout(tmp_path):
    """Triés comme des chemins, Windows ignore la casse et Linux non : l'empreinte de l'hôte Windows et celle
    de la VM différaient, et chaque tâche relançait le travailleur. L'ordre suit le texte du chemin relatif."""
    from pathlib import PureWindowsPath
    (tmp_path / "pyproject.toml").write_text("x")
    for nom in ("src/a/CV.docx", "src/a/b.py", "src/a/Lettre.docx", "src/A2/z.py", "config/settings.yaml"):
        (tmp_path / nom).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / nom).write_text(nom)
    ordre = [f.relative_to(tmp_path).as_posix() for f in vm._fichiers_du_code(tmp_path)]
    assert ordre == ["pyproject.toml", "src/A2/z.py", "src/a/CV.docx", "src/a/Lettre.docx", "src/a/b.py",
                     "config/settings.yaml"]
    assert ordre[1:5] != sorted(ordre[1:5], key=PureWindowsPath)       # ce que donnait le tri des chemins sous Windows
