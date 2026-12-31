"""L'hyperviseur de Windows : une distribution WSL2 dédiée, rangée dans le dossier des données.

La distribution (« Piston-<nom> ») est importée d'une image Ubuntu 24.04 de Canonical, somme SHA-256
vérifiée, dans `DATA/wsl/` : son disque (ext4.vhdx) vit avec les données de l'application, et
`wsl --unregister` l'efface. Rien d'autre n'est installé ni modifié : le `.wslconfig` de la personne
(réglages communs à toutes ses distributions) n'est jamais touché.

WSL isole moins que Virtualization.framework : root dans la distribution peut monter les disques de
Windows (drvfs) et, si l'interopérabilité est permise, lancer des programmes Windows. D'où ce durcissement,
reposé à chaque démarrage :
- `/etc/wsl.conf` : pas de montage automatique des disques, pas d'interopérabilité (aucun .exe), pas de
  PATH de Windows ; le compte par défaut est `piston` ;
- le compte `piston`, qui fait tourner le travailleur, les moteurs d'IA et Chrome, n'a pas sudo : ce qui
  demande root est lancé depuis Windows (`wsl -u root`), jamais depuis la VM ;
- seul `partage-vm/` est monté (drvfs, fichiers du seul compte), sur /donnees ;
- WSLg (l'écran du bureau de Windows, son presse-papiers, son micro et ses haut-parleurs, par /mnt/wslg) est
  retiré de l'espace de montage de la distribution, sans toucher aux autres distributions (`MASQUER_BUREAU`) ;
- le compte `piston` et Chrome ne joignent aucune adresse privée ou locale du réseau (le PC Windows par sa
  passerelle, le réseau local, 169.254.0.0/16, 100.64.0.0/10), hors du serveur DNS de WSL (`FILTRER`) ;
- WSL relaie vers Windows tous les ports qu'une distribution ouvre sur sa boucle locale : Chrome (DevTools)
  et l'écran (VNC) tournent donc dans un espace de noms réseau à part (`piston-isole`), joint depuis la
  distribution par 10.200.0.2 seulement ; seuls le travailleur et noVNC (mot de passe exigé) écoutent sur
  la boucle locale, donc sur celle de Windows.

Une distribution sans session ouverte s'éteint au bout de quelques secondes : une session `sleep infinity`
la garde allumée tant que l'application tourne (`garder_allumee`), et `eteindre` l'arrête. Elle est ouverte
dès l'allumage, pas seulement à la fin du démarrage : sinon la distribution pouvait s'éteindre entre deux
étapes (montage du dossier partagé et espace réseau isolé perdus), et il fallait garder un terminal WSL
ouvert pour que le premier démarrage aboutisse.

Ce que la VM lance pour durer (travailleur, écran, Chrome, relais socat) part dans sa propre session
(`setsid -f`, entrée sur /dev/null), jamais en `nohup … &` : WSL arrête les processus d'arrière-plan d'une
session `wsl.exe` quand elle se termine, même distribution allumée (microsoft/WSL#5143). Constaté sur un PC
le 12.12.2026 : le travailleur lancé ainsi disparaissait aussitôt, et le lancement échouait sur « le
travailleur ne répond pas sur le port 8776 ».

Limites connues, propres à WSL : le nombre de processeurs et la mémoire se règlent pour toutes les
distributions à la fois (`.wslconfig`), pas pour celle-ci ; `vm.cpus` et `vm.memoire` n'ont pas d'effet.
Toutes les distributions WSL2 d'un compte tournent dans la même VM, sur le même noyau et le même réseau : la
boucle locale (127.0.0.1) leur est commune, et en mode réseau « mirrored » (`.wslconfig` de la personne) elle
mène aussi aux services de Windows. Le filtre ne peut pas distinguer ces services de ceux de la distribution :
la boucle locale reste ouverte au compte (le tableau de bord de Piston exige son jeton, web/auth.py). Root dans
la distribution pourrait monter un disque de Windows ou rallumer l'interopérabilité : le compte n'a pas sudo, et
root n'est jamais lancé que depuis Windows (`wsl -u root`), par Piston.
"""

import hashlib
import io
import os
import platform
import subprocess
import tarfile
from pathlib import Path

from . import invite

COMPTE = "piston"
NETNS = "piston-isole"
ADRESSE_HOTE, ADRESSE_ISOLEE = "10.200.0.1", "10.200.0.2"
RESEAU_ISOLE = "10.200.0.0/30"                   # la paire veth vers l'espace de Chrome (ISOLER)
MARQUE_SYSTEME = "/var/lib/piston/systeme-installe"
IMAGES = "https://cloud-images.ubuntu.com/wsl/releases/24.04/current/"
CREATE_NO_WINDOW = 0x08000000
CREATE_NEW_PROCESS_GROUP = 0x00000200

# WSLg (Windows 11) donne à toute distribution un écran sur le bureau de Windows : DISPLAY=:0,
# WAYLAND_DISPLAY et XDG_RUNTIME_DIR vers /mnt/wslg. Tout script de la VM les retire d'abord. Sinon
# Chrome (en Wayland dès que WAYLAND_DISPLAY existe) s'ouvrait en fenêtre sur le bureau de la personne
# au lieu de l'écran Xvnc de la VM, et la connexion d'un moteur y ouvrait sa page au lieu d'en donner
# l'adresse à la modale, pour le navigateur de la personne.
SANS_BUREAU = "unset DISPLAY WAYLAND_DISPLAY XDG_RUNTIME_DIR PULSE_SERVER\n"

CONFIGURER = """set -e
# Sans UID imposé : l'image d'Ubuntu a déjà un compte « ubuntu » (UID 1000).
id -u %(compte)s >/dev/null 2>&1 || useradd -m -s /bin/bash %(compte)s
# Le compte de la VM n'a pas sudo : ce qui demande root vient de Windows (wsl -u root).
gpasswd -d %(compte)s sudo >/dev/null 2>&1 || true
rm -f /etc/sudoers.d/%(compte)s
cat > /etc/wsl.conf.piston <<'WSL'
[boot]
systemd=false

[automount]
enabled=false
mountFsTab=false

[interop]
enabled=false
appendWindowsPath=false

[user]
default=%(compte)s
WSL
# wsl.conf ne vaut qu'au démarrage de la distribution : « change » demande de l'arrêter.
if cmp -s /etc/wsl.conf.piston /etc/wsl.conf; then rm -f /etc/wsl.conf.piston; else mv /etc/wsl.conf.piston /etc/wsl.conf; echo change; fi
mkdir -p %(donnees)s /var/lib/piston /etc/piston
"""

# Le dossier partagé, seul dossier de Windows que voit la VM ; fichiers du seul compte de la VM.
MONTER = """set -e
mkdir -p %(donnees)s
U=$(id -u %(compte)s); G=$(id -g %(compte)s)
mountpoint -q %(donnees)s || mount -t drvfs '%(source)s' %(donnees)s -o metadata,uid=$U,gid=$G,umask=077,fmask=077
# Les journaux de la VM sont au compte, qui les écrit (travailleur, écran, Chrome). Créés par root, ils lui
# restaient (drvfs garde le propriétaire, droits 700/600) : le compte ne pouvait plus y écrire, et le
# travailleur ne démarrait pas (constaté le 12.12.2026). Rien n'y est suivi : un lien posé par la VM
# détournerait root ailleurs.
if [ -L %(donnees)s/logs ]; then rm -f %(donnees)s/logs; fi
mkdir -p %(donnees)s/logs
chown -h $U:$G %(donnees)s/logs && chmod 700 %(donnees)s/logs
find %(donnees)s/logs -maxdepth 1 -type f ! -user $U -exec chown -h $U:$G {} +
"""

# WSLg monte dans chaque distribution /mnt/wslg (sockets de l'écran Wayland/X du bureau de Windows, du son et
# du micro, presse-papiers partagé avec Windows) et y relie /tmp/.X11-unix. Retirés de l'espace de montage de
# cette distribution seulement : rendus privés d'abord (sinon le démontage se propagerait aux autres
# distributions de la personne), puis détachés. Reposé à chaque démarrage. Xvnc (l'écran de la VM) crée ensuite
# son propre /tmp/.X11-unix.
MASQUER_BUREAU = """for m in /tmp/.X11-unix /mnt/wslg; do
  if mountpoint -q "$m"; then mount --make-rprivate "$m" 2>/dev/null || true; umount -l "$m" 2>/dev/null || true; fi
done
if [ -L /tmp/.X11-unix ]; then rm -f /tmp/.X11-unix; fi
mkdir -p /tmp/.X11-unix && chmod 1777 /tmp/.X11-unix
if mountpoint -q /mnt/wslg; then echo "wslg encore monté"; exit 1; fi
"""

# Le réseau du compte de la VM (travailleur, moteurs d'IA) et de Chrome (espace isolé, 10.200.0.2) : Internet
# seulement. Ni le PC Windows par la passerelle de WSL, ni le réseau local, ni les adresses de lien local
# (169.254.0.0/16, dont les services de métadonnées des nuages), ni l'espace partagé des réseaux privés
# (100.64.0.0/10, celui de Tailscale) ; le serveur DNS de WSL (/etc/resolv.conf) reste permis. La boucle locale
# reste ouverte (voir la docstring). Le refus est « interdit par l'administrateur » (EHOSTUNREACH), distinct d'un
# port fermé. Reposé à chaque démarrage : nftables ne garde rien d'un démarrage à l'autre.
FILTRER = """set -e
U=$(id -u %(compte)s)
DNS=$(awk '/^nameserver/ {print $2}' /etc/resolv.conf | grep -E '^[0-9]+([.][0-9]+){3}$' | paste -sd, - || true)
REGLE_DNS=""; REGLE_DNS_ISOLE=""
if [ -n "$DNS" ]; then
  REGLE_DNS="ip daddr { $DNS } meta l4proto { tcp, udp } th dport 53 accept"
  REGLE_DNS_ISOLE="ip saddr %(isolee)s ip daddr { $DNS } meta l4proto { tcp, udp } th dport 53 accept"
fi
nft delete table inet piston_filtre 2>/dev/null || true
nft -f - <<NFT
table inet piston_filtre {
  set prives4 { type ipv4_addr; flags interval; elements = { 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16, 169.254.0.0/16, 100.64.0.0/10 } }
  set prives6 { type ipv6_addr; flags interval; elements = { fc00::/7, fe80::/10 } }
  chain sortie {
    type filter hook output priority 0; policy accept;
    meta skuid != $U accept
    ct state established,related accept
    oif lo accept
    ip daddr %(reseau_isole)s accept
    $REGLE_DNS
    ip daddr @prives4 reject with icmpx type admin-prohibited
    ip6 daddr @prives6 reject with icmpx type admin-prohibited
  }
  chain relais {
    type filter hook forward priority 0; policy accept;
    ct state established,related accept
    $REGLE_DNS_ISOLE
    ip saddr %(isolee)s ip daddr @prives4 reject with icmpx type admin-prohibited
  }
}
NFT
"""

# L'espace de noms réseau de Chrome et de l'écran : une paire veth vers la distribution, la sortie vers
# Internet par NAT ; DevTools et VNC restent sur la boucle locale de l'espace isolé, relayés (socat) sur
# 10.200.0.2 seulement, que Windows ne voit pas. Puis l'écran, Openbox et Chrome, au nom du compte.
ISOLER = """set -e
if ! ip netns list | grep -qw %(netns)s; then
  ip netns add %(netns)s
  ip link add pi-hote type veth peer name pi-isole
  ip link set pi-isole netns %(netns)s
  ip addr add %(hote)s/30 dev pi-hote && ip link set pi-hote up
  ip netns exec %(netns)s ip addr add %(isolee)s/30 dev pi-isole
  ip netns exec %(netns)s ip link set pi-isole up
  ip netns exec %(netns)s ip link set lo up
  ip netns exec %(netns)s ip route add default via %(hote)s
  sysctl -qw net.ipv4.ip_forward=1
  nft add table ip piston
  nft add chain ip piston sortie '{ type nat hook postrouting priority 100 ; }'
  nft add rule ip piston sortie ip saddr %(isolee)s masquerade
  mkdir -p /etc/netns/%(netns)s
  cp -L /etc/resolv.conf /etc/netns/%(netns)s/resolv.conf
fi
echo %(isolee)s > /etc/piston/chrome-hote
U() { ip netns exec %(netns)s setpriv --reuid=%(compte)s --regid=%(compte)s --init-groups \\
      env HOME=/home/%(compte)s DISPLAY=:1 PATH=/usr/local/bin:/usr/bin:/bin "$@"; }
# D journal commande… : au nom du compte, dans sa propre session ; le journal est ouvert par le compte, jamais
# par root (dossier que la VM peut modifier, voir MONTER).
D() { j=$1; shift; U setsid -f sh -c 'exec "$@" >> "$0" 2>&1' "$j" "$@" < /dev/null > /dev/null 2>&1; }
U bash -c 'mkdir -p "$HOME/.vnc" && chmod 700 "$HOME/.vnc" && vncpasswd -f < %(donnees)s/ecran.motdepasse > "$HOME/.vnc/passwd" && chmod 600 "$HOME/.vnc/passwd"'
pgrep -x Xvnc >/dev/null || { D %(donnees)s/logs/ecran.log Xvnc :1 -geometry 1440x900 -depth 24 -localhost yes \\
  -rfbport %(vnc)d -SecurityTypes VncAuth -rfbauth /home/%(compte)s/.vnc/passwd; sleep 2; }
pgrep -x openbox >/dev/null || D %(donnees)s/logs/ecran.log openbox
pgrep -x chrome >/dev/null || D %(donnees)s/logs/chrome.log google-chrome --remote-debugging-port=%(devtools)d \\
  --remote-debugging-address=127.0.0.1 --user-data-dir=/home/%(compte)s/chrome-profil --no-first-run \\
  --no-default-browser-check --hide-crash-restore-bubble --start-maximized --lang=fr-CH about:blank
pkill -f "[s]ocat TCP-LISTEN" || true
U setsid -f socat TCP-LISTEN:%(devtools)d,bind=%(isolee)s,fork,reuseaddr TCP:127.0.0.1:%(devtools)d >/dev/null 2>&1 < /dev/null
U setsid -f socat TCP-LISTEN:%(vnc)d,bind=%(isolee)s,fork,reuseaddr TCP:127.0.0.1:%(vnc)d >/dev/null 2>&1 < /dev/null
"""


def _vm():
    from .. import vm
    return vm


def distribution():
    return "Piston-%s" % _vm().nom()


def architecture():
    """amd64 (PC) ou arm64 (PC ARM), d'après le processeur de Windows."""
    m = (platform.machine() or "").lower()
    return "arm64" if m in ("arm64", "aarch64") else "amd64"


def _env():
    return dict(os.environ, WSL_UTF8="1")       # wsl.exe écrit ses propres messages en UTF-8, pas UTF-16


def _decoder(octets):
    """Sortie de wsl.exe en texte : avant l'installation de WSL, le programme système ignore WSL_UTF8=1
    et écrit en UTF-16LE ; une fois WSL installé, c'est de l'UTF-8."""
    if not isinstance(octets, (bytes, bytearray)):
        return octets or ""
    if octets.startswith(b"\xff\xfe") or (
        len(octets) >= 2 and len(octets) % 2 == 0 and octets[1::2].count(0) >= len(octets) // 4
    ):
        return octets.decode("utf-16-le", "replace").lstrip("\ufeff")
    return octets.decode("utf-8", "replace")


def _wsl(*args, input=None, **kw):
    """wsl.exe, en octets : en mode texte, Python traduirait sous Windows les fins de ligne de l'entrée en
    CRLF, et bash refuserait le script (« $'\\r': command not found »). Les sorties reviennent en texte."""
    v = _vm()
    kw.setdefault("capture_output", True)
    kw.setdefault("env", _env())
    kw.setdefault("creationflags", CREATE_NO_WINDOW)
    kw.pop("text", None)
    if isinstance(input, str):
        input = input.encode("utf-8")
    try:
        r = v.EXECUTER(["wsl.exe", *args], input=input, **kw)
    except FileNotFoundError:
        raise v.VMImpossible(PAS_DE_WSL, besoin="activer")
    res = subprocess.CompletedProcess(r.args, r.returncode, stdout=_decoder(r.stdout), stderr=_decoder(r.stderr))
    if res.returncode != 0 and _sans_virtualisation((res.stdout or "") + (res.stderr or "")):
        v.journal_vm("wsl.exe %s : %s" % (args[0] if args else "", ((res.stderr or "") + (res.stdout or "")).replace("\r", "").strip()))
        raise v.VMImpossible(SANS_VIRTUALISATION, besoin="virtualisation")
    return res


# Aucun de ces messages ne demande de taper une commande : l'écran de démarrage fait la préparation
# lui-même (bouton, accord de Windows, redémarrage), voir `preparer`.
PAS_DE_WSL = ("Windows doit d'abord activer sa fonction de machine virtuelle (WSL). Cela se fait une seule "
              "fois, depuis l'application, avec ton accord et un redémarrage du PC")
SANS_VIRTUALISATION = ("Windows ne peut pas encore faire tourner de machine virtuelle sur ce PC : sa fonction "
                       "« Plateforme de machine virtuelle » ou la virtualisation du processeur est désactivée")

# Ce que wsl.exe écrit quand la virtualisation manque (HCS_E_HYPERV_NOT_INSTALLED, 0x80370102) : la
# Plateforme de machine virtuelle n'est pas activée, ou la virtualisation est coupée dans le BIOS du PC.
_SIGNES_SANS_VIRTUALISATION = ("hcs_e_hyperv_not_installed", "0x80370102", "hcs_e_service_not_available",
                               "virtual machine platform", "plateforme de machine virtuelle",
                               "required feature is not installed", "fonctionnalité requise n'est pas installée")


def _refus(quoi, r):
    """Windows ou la VM a refusé : la sortie entière va dans le journal (logs/vm.log), l'écran ne montre qu'une
    phrase simple. Jamais la sortie brute de wsl.exe à l'écran : codes d'erreur, liens, vouvoiement de Microsoft."""
    v = _vm()
    sortie = ((r.stderr or "") + "\n" + (r.stdout or "")).replace("\r", "").strip()
    v.journal_vm("%s : %s" % (quoi, sortie))
    return v.VMImpossible("%s (le détail est dans le journal de la machine virtuelle)" % quoi)


def _sans_virtualisation(texte):
    t = (texte or "").lower()
    return any(m in t for m in _SIGNES_SANS_VIRTUALISATION)


def _noms(*options):
    r = _wsl("--list", "--quiet", *options, timeout=60)
    if r.returncode != 0:
        if not options:
            texte = ((r.stdout or "") + (r.stderr or "")).replace("\u2019", "'").lower()
            # WSL activé mais sans distribution : son message propose aussi « wsl.exe --install <Distro> ».
            if "no installed distributions" in texte or "aucune distribution" in texte:
                return []
            if "--install" in texte or "not installed" in texte or "n'est pas installé" in texte:
                raise _vm().VMImpossible(PAS_DE_WSL, besoin="activer")
        return []
    return [l.strip().strip("\x00") for l in (r.stdout or "").replace("\x00", "").splitlines() if l.strip()]


def _hote_chrome():
    return ADRESSE_ISOLEE if isolation() else "127.0.0.1"


def isolation():
    """Chrome et l'écran dans leur espace de noms réseau (réglage vm.isolation_reseau, vrai par défaut)."""
    return bool(_vm().r().get("isolation_reseau", True))


# --- L'interface d'un hyperviseur (vm/__init__.py) ------------------------------------------


def instance():
    """{"name", "status": Running|Stopped}, ou None si la distribution n'existe pas. Les noms seuls
    (`--quiet`) : l'état écrit en clair par wsl.exe est traduit dans la langue de Windows."""
    d = distribution()
    if d not in _noms():
        return None
    return {"name": d, "status": "Running" if d in _noms("--running") else "Stopped"}


def shell(script, timeout=600, root=False, **kw):
    """Un script bash dans la distribution, par l'entrée standard (aucune limite de ligne de commande,
    aucun guillemet à échapper), au nom de `piston` ou de root."""
    entete = SANS_BUREAU + ("export JOBSEARCH_CHROME_HOTE=%s\n" % _hote_chrome() if not root else "")
    return _wsl("-d", distribution(), "-u", "root" if root else COMPTE, "--cd", "~", "-e", "bash", "-s",
                input=entete + script, timeout=timeout, **kw)


def _image(dossier):
    """L'image Ubuntu de Canonical pour WSL, somme SHA-256 vérifiée contre SHA256SUMS (HTTPS)."""
    v = _vm()
    nom = "ubuntu-noble-wsl-%s-wsl.rootfs.tar.gz" % architecture()
    dossier.mkdir(parents=True, exist_ok=True)
    cible = dossier / nom
    from .. import reseau
    with reseau.externe(timeout=60, follow_redirects=True) as http:
        sommes = http.get(IMAGES + "SHA256SUMS").text
        attendue = next((l.split()[0] for l in sommes.splitlines() if l.strip().endswith(nom)), None)
        if not attendue:
            raise v.VMImpossible("image Ubuntu introuvable dans SHA256SUMS (%s)" % nom)
        if not cible.exists() or hashlib.sha256(cible.read_bytes()).hexdigest() != attendue:
            h = hashlib.sha256()
            partiel = cible.with_suffix(".part")
            with http.stream("GET", IMAGES + nom, timeout=600) as r, open(partiel, "wb") as f:
                r.raise_for_status()
                for bloc in r.iter_bytes(1 << 20):
                    h.update(bloc)
                    f.write(bloc)
            if h.hexdigest() != attendue:
                partiel.unlink(missing_ok=True)
                raise v.VMImpossible("image Ubuntu : somme de contrôle fausse, téléchargement rejeté")
            partiel.replace(cible)
    return cible


def creer(timeout=1800):
    v = _vm()
    _noms()                                          # WSL absent : message clair avant tout téléchargement
    image = _image(v.DATA / "vm" / "images")
    dossier = v.DATA / "wsl" / distribution()
    dossier.mkdir(parents=True, exist_ok=True)
    r = _wsl("--import", distribution(), str(dossier), str(image), "--version", "2", timeout=timeout)
    if r.returncode != 0:
        raise _refus("Windows a refusé de créer la machine virtuelle", r)
    _durcir()
    return "Machine virtuelle « %s » créée (%s)." % (distribution(), dossier)


def _durcir():
    """Le compte sans sudo et /etc/wsl.conf ; s'il a changé, la distribution est arrêtée pour qu'il s'applique."""
    v = _vm()
    r = shell(CONFIGURER % {"compte": COMPTE, "donnees": invite.DONNEES}, root=True, timeout=120)
    if r.returncode != 0:
        raise _refus("la configuration de la machine virtuelle a échoué", r)
    if "change" in (r.stdout or ""):
        _wsl("--terminate", distribution(), timeout=60)


def masquer_bureau():
    """Retire WSLg de la distribution (MASQUER_BUREAU). Un échec n'empêche pas le démarrage : il est noté dans le
    journal de la VM (logs/vm.log), avec ce qui reste monté."""
    r = shell(MASQUER_BUREAU, root=True, timeout=60)
    if r.returncode != 0:
        _vm().journal_vm("WSLg n'a pas pu être retiré de la distribution : %s"
                         % ((r.stdout or "") + (r.stderr or "")).strip()[-300:])
        return False
    return True


def filtrer():
    """Le filtre réseau du compte et de Chrome (FILTRER). Son échec arrête le démarrage : l'IA ne travaille pas
    sans lui."""
    r = shell(FILTRER % {"compte": COMPTE, "isolee": ADRESSE_ISOLEE, "reseau_isole": RESEAU_ISOLE}, root=True,
              timeout=60)
    if r.returncode != 0:
        raise _refus("le filtre réseau de la machine virtuelle n'a pas pu être posé", r)


def allumer():
    """Démarre la distribution, monte le dossier partagé ; la première fois, installe le système."""
    from ..travailleur import jeton as jeton_vm
    v = _vm()
    _durcir()                                        # reposé à chaque démarrage (une VM modifiée est remise)
    garder_allumee()                                 # après _durcir, qui peut arrêter la distribution
    source = str(Path(jeton_vm.partage()).resolve()).replace("'", "'\\''")
    v._shell(MONTER % {"donnees": invite.DONNEES, "source": source, "compte": COMPTE}, root=True, timeout=120)
    masquer_bureau()
    if shell("test -e %s" % MARQUE_SYSTEME, root=True, timeout=60).returncode != 0:
        v._shell(invite.PROVISION_SYSTEME + "\napt-get install -y --no-install-recommends socat nftables\n",
                 root=True, timeout=3600)
        filtrer()                                    # nftables vient d'être installé ; avant tout code du compte
        v._shell(invite.PROVISION_UTILISATEUR, timeout=1800)
        v._shell("mkdir -p /var/lib/piston && touch %s" % MARQUE_SYSTEME, root=True, timeout=60)
    else:
        filtrer()
    if isolation():
        v.ecran_motdepasse()
        v._shell(ISOLER % {"netns": NETNS, "hote": ADRESSE_HOTE, "isolee": ADRESSE_ISOLEE, "compte": COMPTE,
                           "donnees": invite.DONNEES, "vnc": invite.PORT_VNC, "devtools": invite.PORT_DEVTOOLS},
                 root=True, timeout=120)
    else:
        v._shell("rm -f /etc/piston/chrome-hote", root=True, timeout=30)


def systeme_a_installer():
    """Vrai si le système de la VM n'est pas (entièrement) installé : première installation interrompue.
    Le démarrage suivant le montre alors comme l'étape « Système », qui prend 15 à 30 minutes, au lieu
    d'un simple démarrage."""
    try:
        return shell("test -e %s" % MARQUE_SYSTEME, root=True, timeout=120).returncode != 0
    except subprocess.TimeoutExpired:
        return False


def copier(dossier, destination):
    """Le dossier local vers `~/destination` de la VM, en archive tar sur l'entrée standard."""
    v = _vm()
    tampon = io.BytesIO()
    with tarfile.open(fileobj=tampon, mode="w") as t:
        t.add(str(dossier), arcname=".")
    r = _wsl("-d", distribution(), "-u", COMPTE, "--cd", "~", "-e", "bash", "-c",
             'rm -rf "$HOME/%s" && mkdir -p "$HOME/%s" && tar -xf - -C "$HOME/%s"' % ((destination,) * 3),
             input=tampon.getvalue(), timeout=300)
    if r.returncode != 0:
        raise _refus("la copie de l'application dans la machine virtuelle a échoué", r)


def ports_a_jour(i):
    """WSL relaie les ports de la boucle locale de la distribution : rien à régler."""
    return True


def mettre_les_ports_a_jour():
    return None


def _fichier_garde():
    return _vm().DATA / "vm" / "garde.pid"


def _garde_vivante(pid):
    try:
        import psutil
        return psutil.pid_exists(pid) and "wsl" in psutil.Process(pid).name().lower()
    except Exception:
        return False


def garder_allumee(popen=subprocess.Popen, attente_s=3):
    """Une session `sleep infinity`, sans fenêtre et dans son propre groupe : la distribution reste allumée
    pendant tout le démarrage et après lui, tant que l'application ne l'arrête pas. Mêmes options que les
    autres appels à wsl.exe (CREATE_NO_WINDOW) : DETACHED_PROCESS lui retirait toute console, et
    CREATE_NO_WINDOW est ignoré avec lui. Une session qui s'arrête aussitôt est notée dans logs/vm.log."""
    f = _fichier_garde()
    try:
        pid = int(f.read_text())
        if _garde_vivante(pid):
            return pid
    except (OSError, ValueError):
        pass
    p = popen(["wsl.exe", "-d", distribution(), "-u", COMPTE, "-e", "sleep", "infinity"],
              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
              env=_env(), close_fds=True, creationflags=CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(str(p.pid))
    try:
        code = p.wait(timeout=attente_s)
    except subprocess.TimeoutExpired:
        return p.pid                                 # elle tient : la distribution reste allumée
    _vm().journal_vm("WSL : la session qui garde la distribution allumée s'est arrêtée aussitôt (code %s)" % code)
    return p.pid


def eteindre(attente_s=60):
    """`wsl --terminate` : la distribution s'arrête aussitôt (rien de la personne n'y est gardé hors du
    profil de Chrome et de la connexion aux moteurs), la session de garde avec elle."""
    _wsl("--terminate", distribution(), timeout=max(attente_s, 30))
    try:
        pid = int(_fichier_garde().read_text())
        import psutil
        p = psutil.Process(pid)
        if "wsl" in p.name().lower():
            p.kill()
    except Exception:
        pass
    _fichier_garde().unlink(missing_ok=True)


def agents():
    return []


def nettoyer():
    return None


def tuer(motif):
    shell("pkill -f %s || true" % _guillemets(motif), timeout=30)


def _guillemets(s):
    return "'" + s.replace("'", "'\\''") + "'"


def interactif(script):
    """Un script dans la VM sur l'entrée et la sortie de ce processus (la connexion d'un moteur) ; son code.

    Les trois poignées sont passées à wsl.exe explicitement : sans elles, CREATE_NO_WINDOW lui donne sa
    propre console (invisible) pour entrée et sortie. L'adresse de connexion s'y affichait sans que la
    page la lise jamais, et le moteur y attendait un code que personne ne pouvait coller : la modale
    restait sur « Préparation de la connexion… »."""
    import sys
    for flux in (sys.stdout, sys.stderr):
        if flux is not None:
            flux.flush()
    return subprocess.call(["wsl.exe", "-d", distribution(), "-u", COMPTE, "--cd", "~", "-e", "bash", "-lc",
                            SANS_BUREAU.replace("\n", "; ") + script],
                           stdin=sys.stdin, stdout=sys.stdout, stderr=sys.stderr,
                           env=_env(), creationflags=CREATE_NO_WINDOW)


def supprimer():
    """Désinscrit la distribution : WSL efface son disque (DATA/wsl/…)."""
    v = _vm()
    eteindre()
    _wsl("--unregister", distribution(), timeout=300)
    import shutil
    shutil.rmtree(v.DATA / "wsl" / distribution(), ignore_errors=True)


# --- Préparer Windows, une fois : activer WSL, puis redémarrer -----------------------------------
#
# La personne n'a rien à taper : l'écran de démarrage lance `wsl.exe --install --no-distribution` avec les
# droits d'administrateur (Windows demande son accord), puis redémarre le PC et Piston se rouvre à la
# session suivante. L'état est noté dans `vm/preparation.json`, avec l'heure de démarrage du PC : un
# redémarrage le rend caduc.

PREPARER = ("--install", "--no-distribution")
MEME_SESSION_S = 120          # écart toléré sur l'heure de démarrage du PC (horloge ajustée)


def _hote():
    from ..hote import windows
    return windows


def _fichier_preparation():
    return _vm().DATA / "vm" / "preparation.json"


def _demarrage_pc():
    import psutil
    return psutil.boot_time()


def _vivant(pid):
    import psutil
    try:
        return bool(pid) and psutil.pid_exists(pid)
    except psutil.Error:
        return False


def _ecrire_preparation(**etat):
    import json
    import time
    f = _fichier_preparation()
    f.parent.mkdir(parents=True, exist_ok=True)
    etat.setdefault("quand", time.time())
    etat.setdefault("demarrage_pc", _demarrage_pc())
    f.write_text(json.dumps(etat, ensure_ascii=False), encoding="utf-8")


def _lire_preparation():
    import json
    try:
        return json.loads(_fichier_preparation().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def preparation(besoin):
    """{"besoin", "etat", "detail", "deja"} : `etat` vaut a_faire, en_cours (Windows attend l'accord ou active
    WSL), refusee (la personne a dit non), echec, a_redemarrer ; `deja` : WSL a été activé et le PC
    redémarré, mais Windows ne fait toujours pas tourner la VM."""
    e = _lire_preparation()
    meme_session = bool(e) and abs((e.get("demarrage_pc") or 0) - _demarrage_pc()) < MEME_SESSION_S
    etat = e.get("etat") if meme_session else None
    if etat == "en_cours" and not _vivant(e.get("pid")):
        etat = None                                  # l'application a été fermée pendant l'activation
    if besoin == "virtualisation" and etat != "en_cours" and _redemarrage_attendu():
        # WSL est là mais ne tourne pas encore : Windows attend un redémarrage pour finir de l'activer. Demandé à
        # Windows, pas à notre note, que l'effacement des données (ou une activation hors de Piston) fait perdre.
        etat = "a_redemarrer"
    return {"besoin": besoin, "etat": etat or "a_faire", "detail": e.get("detail") if etat else None,
            "deja": bool(e) and not meme_session and e.get("etat") == "a_redemarrer"}


def preparer():
    """Lance l'activation de WSL en arrière-plan ; faux si elle est déjà en cours."""
    import threading
    if preparation(None)["etat"] == "en_cours":
        return False
    _ecrire_preparation(etat="en_cours", pid=os.getpid())
    _vm().journal_vm("préparation de Windows : activation de WSL demandée")
    threading.Thread(target=_activer, name="activer-wsl", daemon=True).start()
    return True


def _activer():
    v = _vm()
    try:
        code = _hote().en_administrateur("wsl.exe", " ".join(PREPARER))
    except Exception as ex:
        _ecrire_preparation(etat="echec", detail=str(ex) or type(ex).__name__)
        v.journal_vm("préparation de Windows : échec (%s)" % ex)
        return
    if code is None:
        _ecrire_preparation(etat="refusee")
        v.journal_vm("préparation de Windows : accord refusé")
    elif code == 0:
        _ecrire_preparation(etat="a_redemarrer")
        v.journal_vm("préparation de Windows : WSL activé, redémarrage du PC à faire")
    else:
        _ecrire_preparation(etat="echec", detail="Windows a répondu par le code %d" % code)
        v.journal_vm("préparation de Windows : échec, code %d" % code)


def _redemarrage_attendu():
    try:
        return bool(_hote().redemarrage_en_attente())
    except Exception:
        return False


def redemarrer_ordinateur():
    """Redémarre le PC si l'activation l'attend ; Piston se rouvre à la session suivante (l'enveloppe donne
    son chemin dans PISTON_APPLICATION)."""
    if preparation(None)["etat"] != "a_redemarrer" and not _redemarrage_attendu():
        return False
    _vm().journal_vm("préparation de Windows : redémarrage du PC")
    _hote().redemarrer(rouvrir=os.environ.get("PISTON_APPLICATION"))
    return True
