"""L'hyperviseur de Windows (vm/wsl.py), sans WSL : un faux wsl.exe garde les commandes et tient l'état."""

import subprocess

import pytest

from jobsearch import vm
from jobsearch.vm import invite, wsl


class FauxWSL:
    def __init__(self, distributions=(), allumees=()):
        self.distributions, self.allumees = list(distributions), set(allumees)
        self.commandes, self.scripts = [], []
        self.provisionne = False
        self.wsl_conf_change = True

    def __call__(self, cmd, input=None, **kw):
        assert cmd[0] == "wsl.exe" and kw.get("env", {}).get("WSL_UTF8") == "1"
        assert "text" not in kw and (input is None or isinstance(input, bytes))     # jamais de CRLF ajouté
        if isinstance(input, bytes):
            input = input.decode("utf-8") if not input.startswith(b"\x1f") and b"\x00" not in input[:512] else input
            assert not isinstance(input, str) or "\r" not in input
        args = cmd[1:]
        self.commandes.append(args)
        ok = lambda out="": subprocess.CompletedProcess(cmd, 0, stdout=out.encode(), stderr=b"")
        if args[:2] == ["--list", "--quiet"]:
            noms = sorted(self.allumees) if "--running" in args else self.distributions
            return ok("\x00".join("") + "\n".join(noms) + "\n")
        if args[0] == "--import":
            self.distributions.append(args[1])
            return ok()
        if args[0] == "--terminate":
            self.allumees.discard(args[1])
            return ok()
        if args[0] == "--unregister":
            self.distributions.remove(args[1])
            return ok()
        if args[0] == "-d":
            self.allumees.add(args[1])
            utilisateur = args[3]
            if isinstance(input, str):
                assert input.startswith(wsl.SANS_BUREAU)       # jamais l'écran WSLg du bureau de Windows
                input = input[len(wsl.SANS_BUREAU):]
            self.scripts.append((utilisateur, input if isinstance(input, str) else "<tar>"))
            if isinstance(input, str) and "wsl.conf.piston" in input:
                change, self.wsl_conf_change = self.wsl_conf_change, False
                return ok("change\n" if change else "")
            if isinstance(input, str) and input.startswith("test -e " + wsl.MARQUE_SYSTEME):
                return subprocess.CompletedProcess(cmd, 0 if self.provisionne else 1, stdout=b"", stderr=b"")
            if isinstance(input, str) and "touch " + wsl.MARQUE_SYSTEME in input:
                self.provisionne = True
            return ok()
        return ok()


@pytest.fixture
def faux(monkeypatch, tmp_path):
    f = FauxWSL()
    monkeypatch.setattr(vm, "EXECUTER", f)
    monkeypatch.setattr(vm, "HYPERVISEUR", "wsl")
    monkeypatch.setattr(vm, "DATA", tmp_path)
    monkeypatch.setattr("jobsearch.travailleur.jeton.DATA", tmp_path)
    monkeypatch.setattr(wsl, "_image", lambda dossier: tmp_path / "ubuntu.rootfs.tar.gz")
    monkeypatch.setattr(wsl, "garder_allumee", lambda: 4242)
    monkeypatch.setattr(vm, "espace_libre_go", lambda: 100)
    return f


def test_absent_puis_cree_durci(faux):
    assert vm.instance() is None
    vm.creer()
    d = wsl.distribution()
    imp = next(c for c in faux.commandes if c[0] == "--import")
    assert imp[1] == d and imp[-2:] == ["--version", "2"]
    assert vm.instance() == {"name": d, "status": "Stopped"}       # wsl.conf a changé : arrêtée pour s'appliquer
    racine, conf = faux.scripts[0]
    assert racine == "root"
    assert "[interop]\nenabled=false\nappendWindowsPath=false" in conf
    assert "[automount]\nenabled=false" in conf and "default=piston" in conf
    assert "gpasswd -d piston sudo" in conf and "useradd" in conf


def test_demarrer_monte_le_partage_installe_isole_puis_lance(faux, monkeypatch, tmp_path):
    monkeypatch.setattr(vm, "travailleur_etat", lambda: {"version": "1", "code": "x"})
    monkeypatch.setattr(vm, "code_installe", lambda: None)
    installes = []
    monkeypatch.setattr(vm, "installer_code", lambda: installes.append(1))
    assert vm.demarrer(attente_s=1)["version"] == "1"
    scripts = faux.scripts
    root = [s for u, s in scripts if u == "root"]
    assert any("mount -t drvfs" in s and str((tmp_path / "partage-vm").resolve()) in s and "umask=077" in s for s in root)
    assert any(s.startswith(invite.PROVISION_SYSTEME[:30]) and "socat nftables" in s for s in root)
    isoler = next(s for s in root if "ip netns add" in s)
    assert "bind=10.200.0.2" in isoler and "setpriv --reuid=piston" in isoler and "0.0.0.0" not in isoler
    assert any('"URLBlocklist"' in s for s in root)                        # stratégies de Chrome, comme root
    lancer = next(s for u, s in scripts if u == "piston" and "jobsearch\" travailleur" in s)
    assert lancer.startswith("export JOBSEARCH_CHROME_HOTE=10.200.0.2\n") and "sudo" not in lancer
    assert installes == [1]
    assert all("sudo" not in s for u, s in scripts if u == "piston")       # le compte de la VM n'a pas sudo


def test_second_demarrage_sans_reinstaller_le_systeme(faux, monkeypatch):
    monkeypatch.setattr(vm, "travailleur_etat", lambda: {"version": "1"})
    monkeypatch.setattr(vm, "code_installe", lambda: vm.empreinte_code())
    monkeypatch.setattr(vm, "installer_moteurs", lambda: None)
    vm.creer()
    faux.provisionne = True
    faux.allumees.clear()
    faux.scripts.clear()
    vm.demarrer(attente_s=1)
    assert not any(s.startswith(invite.PROVISION_SYSTEME[:30]) for _, s in faux.scripts)


def test_wslg_retire_et_reseau_filtre_avant_le_code_du_compte(faux, monkeypatch):
    """Premier démarrage : WSLg est retiré de la distribution (rendu privé avant d'être démonté, pour ne pas
    toucher aux autres distributions), puis le filtre réseau est posé dès nftables installé, avant tout script
    au nom du compte."""
    vm.creer()
    faux.scripts.clear()
    wsl.allumer()
    scripts = faux.scripts
    i_masque = next(i for i, (u, s) in enumerate(scripts) if "/mnt/wslg" in s)
    assert scripts[i_masque][0] == "root"
    masque = scripts[i_masque][1]
    assert masque.index("--make-rprivate") < masque.index("umount -l")
    i_systeme = next(i for i, (_, s) in enumerate(scripts) if s.startswith(invite.PROVISION_SYSTEME[:30]))
    i_filtre = next(i for i, (_, s) in enumerate(scripts) if "table inet piston_filtre" in s)
    i_compte = next(i for i, (u, _) in enumerate(scripts) if u == "piston")
    assert i_systeme < i_filtre < i_compte
    filtre = scripts[i_filtre][1]
    assert scripts[i_filtre][0] == "root"
    assert "meta skuid != $U accept" in filtre and "U=$(id -u piston)" in filtre
    for reseau in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16", "100.64.0.0/10", "fc00::/7"):
        assert reseau in filtre
    assert "ip daddr 10.200.0.0/30 accept" in filtre                     # Chrome (DevTools) reste joignable
    assert "ip saddr 10.200.0.2 ip daddr @prives4 reject" in filtre      # Chrome n'atteint pas le réseau local
    assert "th dport 53 accept" in filtre                                # le DNS de WSL


def test_le_filtre_est_repose_a_chaque_demarrage(faux):
    vm.creer()
    faux.provisionne = True
    faux.scripts.clear()
    wsl.allumer()
    assert any("table inet piston_filtre" in s for _, s in faux.scripts)
    assert any("/mnt/wslg" in s for _, s in faux.scripts)


def test_filtre_en_echec_arrete_le_demarrage_masque_en_echec_non(faux, monkeypatch):
    journal = []
    monkeypatch.setattr(vm, "journal_vm", journal.append)
    reel = faux.__call__

    def wsl_qui_refuse(motif):
        def appel(cmd, input=None, **kw):
            if isinstance(input, bytes) and motif.encode() in input:
                faux.scripts.append(("root", motif))
                return subprocess.CompletedProcess(cmd, 1, stdout=b"wslg encore monte", stderr=b"refus")
            return reel(cmd, input=input, **kw)
        return appel

    vm.creer()
    faux.provisionne = True
    monkeypatch.setattr(vm, "EXECUTER", wsl_qui_refuse("/mnt/wslg"))
    wsl.allumer()                                                        # le démarrage continue…
    assert any("WSLg n'a pas pu être retiré" in j for j in journal)      # … et le journal le dit
    monkeypatch.setattr(vm, "EXECUTER", wsl_qui_refuse("table inet piston_filtre"))
    with pytest.raises(vm.VMImpossible, match="filtre réseau"):
        wsl.allumer()


def test_sans_isolation_chrome_sur_la_boucle_locale(faux, monkeypatch):
    monkeypatch.setattr(vm, "r", lambda: {"isolation_reseau": False})
    assert wsl._hote_chrome() == "127.0.0.1"
    vm.creer()
    faux.scripts.clear()
    wsl.allumer()
    assert not any("ip netns add" in s for _, s in faux.scripts)
    assert any("rm -f /etc/piston/chrome-hote" in s for _, s in faux.scripts)


def test_eteindre_et_supprimer(faux):
    vm.creer()
    faux.allumees.add(wsl.distribution())
    assert "arrêtée" in vm.arreter() and ["--terminate", wsl.distribution()] in faux.commandes
    assert "supprimée" in vm.supprimer() and ["--unregister", wsl.distribution()] in faux.commandes


def test_wsl_absent_demande_la_preparation_sans_commande(monkeypatch, tmp_path):
    def absent(cmd, **kw):
        raise FileNotFoundError("wsl.exe")
    monkeypatch.setattr(vm, "EXECUTER", absent)
    monkeypatch.setattr(vm, "HYPERVISEUR", "wsl")
    with pytest.raises(vm.VMImpossible) as e:
        vm.instance()
    assert e.value.besoin == "activer"
    assert "wsl --install" not in str(e.value) and "PowerShell" not in str(e.value)     # rien à taper


def test_wsl_non_installe_utf16le_avant_telechargement(monkeypatch, tmp_path):
    """Avant installation, le wsl.exe système de Windows 11 ignore WSL_UTF8=1 et écrit en UTF-16LE."""
    msg = ("Le Sous-système Windows pour Linux n\u2019est pas installé. Vous pouvez effectuer "
           "l\u2019installation en exécutant « wsl.exe --install ».\r\n").encode("utf-16-le")
    telecharge = []

    def stub(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 1, stdout=b"", stderr=msg)
    monkeypatch.setattr(vm, "EXECUTER", stub)
    monkeypatch.setattr(vm, "HYPERVISEUR", "wsl")
    monkeypatch.setattr(vm, "DATA", tmp_path)
    monkeypatch.setattr("jobsearch.travailleur.jeton.DATA", tmp_path)
    monkeypatch.setattr(wsl, "_image", lambda dossier: telecharge.append(1))
    monkeypatch.setattr(wsl, "_demarrage_pc", lambda: 1000.0)
    with pytest.raises(vm.VMImpossible, match="activer sa fonction de machine virtuelle"):
        vm.instance()
    with pytest.raises(vm.VMImpossible, match="activer sa fonction de machine virtuelle"):
        wsl.creer()
    with pytest.raises(vm.VMImpossible, match="activer sa fonction de machine virtuelle"):
        vm.demarrer(attente_s=1)
    a = vm.avancement() or {}
    assert "activer sa fonction" in a.get("erreur", "")
    assert a["preparation"] == {"besoin": "activer", "etat": "a_faire", "detail": None, "deja": False}
    assert not telecharge


def test_wsl_sans_distribution_n_est_pas_absent(monkeypatch):
    """WSL activé, aucune distribution : son message propose « wsl.exe --install <Distro> », ce n'est pas l'absence."""
    msg = ("Windows Subsystem for Linux has no installed distributions.\r\nUse 'wsl.exe --list --online' to list "
           "available distributions\r\nand 'wsl.exe --install <Distro>' to install.\r\n").encode()
    monkeypatch.setattr(vm, "EXECUTER", lambda cmd, **kw: subprocess.CompletedProcess(cmd, -1, stdout=msg, stderr=b""))
    monkeypatch.setattr(vm, "HYPERVISEUR", "wsl")
    assert vm.instance() is None


def test_virtualisation_coupee_est_un_besoin(monkeypatch):
    msg = (b"Please enable the Virtual Machine Platform Windows feature and ensure virtualization is enabled in "
           b"the BIOS.\r\nError code: Wsl/Service/RegisterDistro/CreateVm/HCS/HCS_E_HYPERV_NOT_INSTALLED\r\n")
    monkeypatch.setattr(vm, "EXECUTER", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, stdout=msg, stderr=b""))
    monkeypatch.setattr(vm, "HYPERVISEUR", "wsl")
    with pytest.raises(vm.VMImpossible) as e:
        wsl._wsl("--import", "Piston-x", "d", "i", "--version", "2")
    assert e.value.besoin == "virtualisation" and "BIOS" not in str(e.value)


class FauxHote:
    def __init__(self, code=0):
        self.code, self.lances, self.redemarrages = code, [], []

    def en_administrateur(self, programme, parametres=""):
        self.lances.append((programme, parametres))
        if isinstance(self.code, Exception):
            raise self.code
        return self.code

    attente = False

    def redemarrage_en_attente(self):
        return self.attente

    def redemarrer(self, rouvrir=None):
        self.redemarrages.append(rouvrir)


@pytest.fixture
def preparation(monkeypatch, tmp_path):
    """L'activation de WSL sans Windows : l'hôte est faux, le fil d'exécution tourne tout de suite."""
    monkeypatch.setattr(vm, "HYPERVISEUR", "wsl")
    monkeypatch.setattr(vm, "DATA", tmp_path)
    demarrage = {"pc": 1000.0}
    monkeypatch.setattr(wsl, "_demarrage_pc", lambda: demarrage["pc"])
    hote = FauxHote()
    monkeypatch.setattr(wsl, "_hote", lambda: hote)

    class FilImmediat:
        def __init__(self, target, **kw):
            self.target = target

        def start(self):
            self.target()
    monkeypatch.setattr("threading.Thread", FilImmediat)
    return hote, demarrage


def test_preparer_active_wsl_puis_attend_le_redemarrage(preparation, monkeypatch):
    hote, demarrage = preparation
    assert vm.preparation("activer")["etat"] == "a_faire"
    assert vm.preparer()
    assert hote.lances == [("wsl.exe", "--install --no-distribution")]
    assert vm.preparation("activer")["etat"] == "a_redemarrer"
    monkeypatch.setenv("PISTON_APPLICATION", r"C:\Programmes\Piston\piston.exe")
    assert vm.redemarrer_ordinateur()
    assert hote.redemarrages == [r"C:\Programmes\Piston\piston.exe"]
    demarrage["pc"] = 5000.0                       # le PC a redémarré : l'état d'avant est caduc
    p = vm.preparation("activer")
    assert p["etat"] == "a_faire" and p["deja"]    # WSL toujours absent après le redémarrage : on le dit
    assert not vm.redemarrer_ordinateur()


def test_preparer_refusee_ou_en_echec(preparation):
    hote, _ = preparation
    hote.code = None                               # « Non » à la demande de Windows
    vm.preparer()
    assert vm.preparation("activer")["etat"] == "refusee"
    assert not vm.redemarrer_ordinateur() and not hote.redemarrages
    hote.code = 1
    vm.preparer()
    p = vm.preparation("activer")
    assert p["etat"] == "echec" and "code 1" in p["detail"]
    hote.code = OSError("accès refusé")
    vm.preparer()
    assert vm.preparation("activer")["detail"] == "accès refusé"


def test_preparer_une_seule_fois_a_la_fois(preparation, monkeypatch):
    hote, _ = preparation
    wsl._ecrire_preparation(etat="en_cours", pid=__import__("os").getpid())
    assert not vm.preparer() and not hote.lances
    wsl._ecrire_preparation(etat="en_cours", pid=0)            # l'application fermée pendant l'activation
    assert vm.preparation("activer")["etat"] == "a_faire"


def test_lima_n_a_rien_a_preparer(monkeypatch):
    monkeypatch.setattr(vm, "HYPERVISEUR", "lima")
    assert vm.preparation("activer") is None and not vm.preparer() and not vm.redemarrer_ordinateur()


def test_redemarrer_windows_sans_forcer(monkeypatch):
    """Par l'API de Windows (ExitWindowsEx), sans lancer shutdown.exe ; sans forcer la fermeture des
    applications, comme « Redémarrer » du menu Démarrer."""
    import subprocess
    from jobsearch.hote import windows

    def aucun_programme(*a, **k):
        raise AssertionError("le redémarrage ne lance aucun programme")
    monkeypatch.setattr(subprocess, "Popen", aucun_programme)
    appels = []
    windows.redemarrer(api=lambda: appels.append("ExitWindowsEx"))
    assert appels == ["ExitWindowsEx"]
    assert windows.EWX_REBOOT == 0x02 and not windows.EWX_REBOOT & (0x04 | 0x10)   # ni EWX_FORCE ni FORCEIFHUNG
    assert windows.RAISON_REDEMARRAGE & 0x80000000                               # prévu
    # Rouvre les applications inscrites (Piston du Store) ; toujours sans forcer.
    assert windows.EWX_RESTARTAPPS == 0x40 and not windows.EWX_RESTARTAPPS & (0x04 | 0x10)


def test_redemarrer_sans_programme_a_rouvrir_n_ecrit_rien_dans_le_registre(monkeypatch):
    """Dans le paquet du Store, l'enveloppe ne donne pas PISTON_APPLICATION : aucune valeur RunOnce (le Store
    virtualise HKCU), Windows rouvre Piston par EWX_RESTARTAPPS."""
    import sys
    import types
    from jobsearch.hote import windows
    ecrit = []
    faux_registre = types.SimpleNamespace(
        HKEY_CURRENT_USER=1, REG_SZ=1,
        CreateKey=lambda *a: (_ for _ in ()).throw(AssertionError("RunOnce écrit")),
        SetValueEx=lambda *a: ecrit.append(a))
    monkeypatch.setitem(sys.modules, "winreg", faux_registre)
    appels = []
    windows.redemarrer(rouvrir=None, api=lambda: appels.append("ExitWindowsEx"))
    assert appels == ["ExitWindowsEx"] and ecrit == []


def test_copie_du_code_par_tar_sur_l_entree(faux, tmp_path):
    vm.creer()
    d = tmp_path / "code"
    d.mkdir()
    (d / "a.txt").write_text("x", encoding="utf-8")
    wsl.copier(d, invite.CODE)
    assert faux.scripts[-1] == ("piston", "<tar>")
    assert 'tar -xf - -C "$HOME/code-jobsearch"' in faux.commandes[-1][-1]


def test_architecture(monkeypatch):
    monkeypatch.setattr(wsl.platform, "machine", lambda: "AMD64")
    assert wsl.architecture() == "amd64"
    monkeypatch.setattr(wsl.platform, "machine", lambda: "ARM64")
    assert wsl.architecture() == "arm64"


def test_adresse_de_chrome_dans_la_vm(tmp_path):
    f = tmp_path / "chrome-hote"
    assert invite.hote_chrome({}, str(f)) == "127.0.0.1"
    f.write_text("10.200.0.2\n", encoding="utf-8")
    assert invite.hote_chrome({}, str(f)) == "10.200.0.2"
    assert invite.hote_chrome({"JOBSEARCH_CHROME_HOTE": "10.9.9.9"}, str(f)) == "10.9.9.9"


def test_ecran_joint_dans_l_espace_isole():
    s = vm.LANCER % {"donnees": "/donnees", "code": "c", "port": 8776, "ecran": 8777, "vnc": 5901, "devtools": 9222}
    assert '127.0.0.1:8777 "${JOBSEARCH_CHROME_HOTE:-127.0.0.1}":5901' in s


def test_moteurs_installes_selon_l_architecture():
    from jobsearch.moteur import fournisseurs
    s = fournisseurs.installer_vm()
    assert 'case "$(uname -m)" in' in s and "cli_linux_x64.tar.gz" in s and "cli_linux_arm64.tar.gz" in s
    assert "sudo " not in s.replace("n'exige sudo", "")


def test_connexion_sur_l_entree_et_la_sortie_de_ce_processus(monkeypatch):
    """La connexion d'un moteur (wsl.exe sans fenêtre) écrit et lit sur les poignées de ce processus,
    que la page lit et où elle colle le code : sans elles, CREATE_NO_WINDOW donnait à wsl.exe une
    console invisible, et la modale restait sur « Préparation de la connexion… »."""
    import sys
    vus = []
    monkeypatch.setattr(wsl, "distribution", lambda: "Piston-essai")
    monkeypatch.setattr(wsl.subprocess, "call", lambda cmd, **kw: vus.append((cmd, kw)) or 0)
    assert wsl.interactif("exec claude auth login --claudeai") == 0
    cmd, kw = vus[0]
    assert cmd[0] == "wsl.exe" and cmd[-1].endswith("; exec claude auth login --claudeai")
    # sans l'écran WSLg : la page de connexion ne s'ouvre pas dans le Chrome de la VM, sur le bureau
    assert cmd[-1].startswith("unset DISPLAY WAYLAND_DISPLAY XDG_RUNTIME_DIR")
    assert kw["stdin"] is sys.stdin and kw["stdout"] is sys.stdout and kw["stderr"] is sys.stderr
    assert kw["creationflags"] == wsl.CREATE_NO_WINDOW and kw["env"]["WSL_UTF8"] == "1"


# Sur un vrai Windows (CI windows-latest) : la chaîne de la connexion, sans WSL. La page lance
# `jobsearch connexion` (tuyaux, sans fenêtre), qui lance wsl.exe par `interactif` ; wsl.exe est ici
# remplacé par un Python qui affiche une adresse puis lit le code, comme `claude auth login`. Sans les
# poignées (avant le 10.12.2026), la même chaîne restait muette et bloquée : constaté sur windows-latest.
MOTEUR_SIMULE = "print('https://exemple.invalid/connexion', flush=True); print('recu:' + input(), flush=True)"
INTERMEDIAIRE = """import subprocess, sys
from jobsearch.vm import wsl
wsl.distribution = lambda: "Piston-essai"
vraie = subprocess.call
moteur = [sys.executable, "-c", %r]
wsl.subprocess.call = lambda cmd, **kw: vraie(moteur, **kw)
sys.exit(wsl.interactif("exec claude auth login --claudeai"))
""" % MOTEUR_SIMULE


@pytest.mark.skipif(__import__("sys").platform != "win32", reason="poignées et consoles de Windows")
def test_windows_la_page_lit_l_adresse_et_le_code_arrive_au_moteur():
    import sys
    from jobsearch.hote import windows
    p = subprocess.Popen([sys.executable, "-c", INTERMEDIAIRE], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, **windows.options_groupe())
    try:
        sortie, _ = p.communicate(b"code-colle\n", timeout=30)
    except subprocess.TimeoutExpired:
        windows.terminer_groupe(p)
        pytest.fail("la connexion reste muette : l'adresse n'arrive pas à la page")
    sortie = sortie.decode("utf-8", "replace")
    assert "https://exemple.invalid/connexion" in sortie and "recu:code-colle" in sortie, sortie


def test_garde_ouverte_des_l_allumage(faux, monkeypatch):
    """La distribution est gardée allumée dès l'allumage, avant le montage et l'installation : sinon elle
    pouvait s'éteindre entre deux étapes du premier démarrage (essai Windows : il fallait garder un
    terminal WSL ouvert)."""
    ordre = []
    monkeypatch.setattr(wsl, "garder_allumee", lambda: ordre.append(("garde", len(faux.scripts))) or 4242)
    vm.creer()
    faux.scripts.clear()
    wsl.allumer()
    assert ordre and ordre[0][0] == "garde"
    avant = [s for _, s in faux.scripts[:ordre[0][1]]]
    assert any("wsl.conf.piston" in s for s in avant)                       # après _durcir…
    assert not any("mount -t drvfs" in s for s in avant)                    # … et avant le montage


class FauxPopen:
    def __init__(self, code=None):
        self.code, self.appels = code, []

    def __call__(self, cmd, **kw):
        self.appels.append((cmd, kw))
        self.pid = 777
        return self

    def wait(self, timeout=None):
        if self.code is None:
            raise subprocess.TimeoutExpired("wsl.exe", timeout)
        return self.code


def test_garder_allumee_sans_detached_process(monkeypatch, tmp_path):
    monkeypatch.setattr(vm, "DATA", tmp_path)
    monkeypatch.setattr(wsl, "_garde_vivante", lambda pid: False)
    p = FauxPopen()
    assert wsl.garder_allumee(popen=p, attente_s=0) == 777
    cmd, kw = p.appels[0]
    assert cmd[-2:] == ["sleep", "infinity"] and kw["stdin"] == subprocess.DEVNULL
    assert kw["creationflags"] == wsl.CREATE_NEW_PROCESS_GROUP | wsl.CREATE_NO_WINDOW     # pas DETACHED_PROCESS (0x8)
    assert (tmp_path / "vm" / "garde.pid").read_text() == "777"
    assert not (tmp_path / "logs" / "vm.log").exists()
    monkeypatch.setattr(wsl, "_garde_vivante", lambda pid: pid == 777)        # déjà là : pas de seconde session
    p2 = FauxPopen()
    assert wsl.garder_allumee(popen=p2) == 777 and not p2.appels


def test_garde_qui_s_arrete_aussitot_est_journalisee(monkeypatch, tmp_path):
    monkeypatch.setattr(vm, "DATA", tmp_path)
    monkeypatch.setattr(wsl, "_garde_vivante", lambda pid: False)
    wsl.garder_allumee(popen=FauxPopen(code=1), attente_s=0)
    assert "s'est arrêtée aussitôt (code 1)" in (tmp_path / "logs" / "vm.log").read_text(encoding="utf-8")


def test_systeme_a_installer_suit_la_marque(faux):
    vm.creer()
    assert wsl.systeme_a_installer()
    faux.provisionne = True
    assert not wsl.systeme_a_installer()


def test_redemarrage_attendu_demande_a_windows(preparation):
    """Les données effacées après l'activation (ou WSL activé hors de Piston) : WSL ne tourne pas encore et
    Windows attend un redémarrage. C'est Windows qui le dit, pas notre note : l'écran propose de redémarrer."""
    hote, _ = preparation
    assert vm.preparation("virtualisation")["etat"] == "a_faire"
    hote.attente = True
    assert vm.preparation("virtualisation")["etat"] == "a_redemarrer"
    assert vm.preparation("activer")["etat"] == "a_faire"          # WSL absent : une mise à jour en attente n'y change rien
    assert vm.redemarrer_ordinateur() and len(hote.redemarrages) == 1


def test_refus_de_wsl_sans_sortie_brute_a_l_ecran(monkeypatch, tmp_path):
    """Sortie réelle de wsl.exe (Windows en français, redémarrage pas encore fait) : reconnue, et rien de brut
    à l'écran ; la sortie entière va dans le journal."""
    msg = ("La machine virtuelle n\u2019a pas pu être démarrée car une fonctionnalité requise n\u2019est pas installée. "
           "\r\n\r\nCode d\u2019erreur : Wsl/Service/RegisterDistro/CreateVm/HCS/HCS_E_SERVICE_NOT_AVAILABLE\r\n\r\n"
           "Si cette erreur était inattendue, recherchez des problèmes existants ou signalez un nouveau problème sur "
           "https://github.com/microsoft/WSL/issues.\r\n").encode()
    monkeypatch.setattr(vm, "EXECUTER", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, stdout=msg, stderr=b""))
    monkeypatch.setattr(vm, "HYPERVISEUR", "wsl")
    monkeypatch.setattr(vm, "DATA", tmp_path)
    with pytest.raises(vm.VMImpossible) as e:
        wsl._wsl("--import", "Piston-x", "d", "i", "--version", "2")
    assert e.value.besoin == "virtualisation"
    assert "HCS_" not in str(e.value) and "github" not in str(e.value) and "recherchez" not in str(e.value)
    assert "HCS_E_SERVICE_NOT_AVAILABLE" in (tmp_path / "logs" / "vm.log").read_text(encoding="utf-8")
    autre = subprocess.CompletedProcess([], 1, stdout="Erreur inconnue : 0x8000ffff, voir https://aka.ms/x", stderr="")
    r = wsl._refus("Windows a refusé de créer la machine virtuelle", autre)
    assert str(r).startswith("Windows a refusé de créer la machine virtuelle") and "0x8000" not in str(r)
