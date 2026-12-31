"""Windows : gestionnaire d'identification (Credential Manager), notifications toast, %LOCALAPPDATA%.

Importable sur tout système (les tests de chaque système le vérifient) : `msvcrt` et les appels à
l'API Windows (ctypes) ne sont faits qu'à l'appel.
"""

import os
import shutil
import socket
import stat
import subprocess
import time
from pathlib import Path
from urllib.parse import quote

from .commun import code_pays, echapper_xml, region_env

LIBELLES = {
    "ordinateur": "PC", "ton": "ton PC", "le": "le PC", "du": "du PC", "sur": "sur ton PC",
    "coffre": "gestionnaire d'identification", "reglages": "Paramètres Windows",
    "gestionnaire": "Gestionnaire des tâches", "systeme": "Windows", "en": "your PC", "de": "Ihrem PC",
    "de_gen": "Ihres PCs", "cmd": "Ctrl", "courrier": "Outlook",
    "dictee": "Saisie vocale de Windows : touche Windows + H",
    "barre": "la zone de notification",
}

APPLICATION = "app.rechercheemploi.piston"
"""L'AppUserModelID de l'application installée par son installateur : l'identifiant de l'enveloppe
(plateformes/windows/app/tauri.conf.json), posé sur son raccourci ; une notification toast s'affiche à son nom.
Installée par le Microsoft Store, l'application a l'identité de son paquet MSIX (`paquet()`) : c'est elle qui
signe la notification."""
SCHEMA = "piston"
"""Le schéma d'adresse de l'application (piston://ouvrir?page=/dossier/x) : un clic sur une notification la
ramène, à la page du tableau de bord qu'elle désigne (plateformes/windows/app/src/navigation.rs)."""
PREFIXE = "Piston · "             # inutile sous le nom de l'application, qui coiffe la notification

CREATE_NO_WINDOW = 0x08000000
CREATE_NEW_PROCESS_GROUP = 0x00000200


def dossier_application():
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "Recherche emploi"


# --- Verrous -------------------------------------------------------------------------------


def prendre(fichier, attendre=False):
    """Verrou sur le premier octet du fichier (`msvcrt.locking`) ; Windows le libère à la mort du processus."""
    import msvcrt
    while True:
        try:
            fichier.seek(0)
            msvcrt.locking(fichier.fileno(), msvcrt.LK_NBLCK, 1)
            return True
        except OSError:
            if not attendre:
                return False
            time.sleep(0.2)


def lacher(fichier):
    import msvcrt
    try:
        fichier.seek(0)
        msvcrt.locking(fichier.fileno(), msvcrt.LK_UNLCK, 1)
    except OSError:
        pass


# --- Processus -------------------------------------------------------------------------------


def options_sans_console():
    return {"creationflags": CREATE_NO_WINDOW}


def options_groupe():
    return {"creationflags": CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW}


def terminer_groupe(proc, executer=None):
    """Le processus et tout ce qu'il a lancé (`taskkill /T`)."""
    if not getattr(proc, "pid", None):
        proc.terminate()
        return
    try:
        (executer or subprocess.run)(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True,
                                     timeout=15, creationflags=CREATE_NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        proc.terminate()


# --- Gestionnaire d'identification ---------------------------------------------------------


class ApiIdentification:
    """CredReadW / CredWriteW / CredDeleteW (advapi32), identifiants génériques du compte. La clé ne
    passe par aucune ligne de commande ni aucun fichier ; Windows la chiffre pour le compte (DPAPI)."""

    TYPE_GENERIQUE = 1
    PERSISTANCE_LOCALE = 2          # CRED_PERSIST_LOCAL_MACHINE : sur ce PC, pas dans le profil itinérant

    def _api(self):
        import ctypes
        from ctypes import wintypes

        class FILETIME(ctypes.Structure):
            _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]

        class CREDENTIALW(ctypes.Structure):
            _fields_ = [("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
                        ("Comment", wintypes.LPWSTR), ("LastWritten", FILETIME),
                        ("CredentialBlobSize", wintypes.DWORD), ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
                        ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD),
                        ("Attributes", ctypes.c_void_p), ("TargetAlias", wintypes.LPWSTR),
                        ("UserName", wintypes.LPWSTR)]
        advapi = ctypes.WinDLL("advapi32", use_last_error=True)
        advapi.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                     ctypes.POINTER(ctypes.POINTER(CREDENTIALW))]
        advapi.CredReadW.restype = wintypes.BOOL
        advapi.CredWriteW.argtypes = [ctypes.POINTER(CREDENTIALW), wintypes.DWORD]
        advapi.CredWriteW.restype = wintypes.BOOL
        advapi.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
        advapi.CredDeleteW.restype = wintypes.BOOL
        advapi.CredFree.argtypes = [ctypes.c_void_p]
        return ctypes, CREDENTIALW, advapi

    def lire(self, cible):
        ctypes, CREDENTIALW, advapi = self._api()
        p = ctypes.POINTER(CREDENTIALW)()
        if not advapi.CredReadW(cible, self.TYPE_GENERIQUE, 0, ctypes.byref(p)):
            return None
        try:
            c = p.contents
            octets = ctypes.string_at(c.CredentialBlob, c.CredentialBlobSize)
            return octets.decode("utf-16-le")
        finally:
            advapi.CredFree(p)

    def ecrire(self, cible, compte, valeur):
        ctypes, CREDENTIALW, advapi = self._api()
        octets = valeur.encode("utf-16-le")
        tampon = (ctypes.c_ubyte * len(octets)).from_buffer_copy(octets)
        c = CREDENTIALW()
        c.Type = self.TYPE_GENERIQUE
        c.TargetName = cible
        c.UserName = compte
        c.CredentialBlobSize = len(octets)
        c.CredentialBlob = ctypes.cast(tampon, ctypes.POINTER(ctypes.c_ubyte))
        c.Persist = self.PERSISTANCE_LOCALE
        return bool(advapi.CredWriteW(ctypes.byref(c), 0))

    def supprimer(self, cible):
        _, _, advapi = self._api()
        return bool(advapi.CredDeleteW(cible, self.TYPE_GENERIQUE, 0))


class Coffre:
    """Le gestionnaire d'identification de Windows. `api` : l'accès à Windows (les tests en donnent un faux)."""

    def __init__(self, api=None):
        self.api = api or ApiIdentification()

    def lire(self, service):
        v = self.api.lire(service)
        return v.strip() if v and v.strip() else None

    def ecrire(self, service, compte, valeur):
        return self.api.ecrire(service, compte, valeur)

    def retirer(self, service):
        return self.api.supprimer(service)


# --- Notifications toast ---------------------------------------------------------------------

# Par l'API de Windows (WinRT, paquets winrt-*), dans ce processus : aucun programme n'est lancé. Un PowerShell
# caché à chaque notification (`-ExecutionPolicy Bypass`, script sur l'entrée standard) était le geste que
# l'antivirus de Windows soupçonne le plus.


def lien_ouvrir(lien="/"):
    """piston://ouvrir, avec la page à montrer (un chemin du tableau de bord, filtré par notify.lien_local)."""
    if not lien or lien == "/":
        return "%s://ouvrir" % SCHEMA
    return "%s://ouvrir?page=%s" % (SCHEMA, quote(lien, safe=""))


def xml_toast(titre, texte, urgent=False, bouton=None, lien="/"):
    """Le contenu d'une notification toast. Échappé en XML : ni le titre ni le texte ne peuvent y ajouter
    une balise ou un attribut (`'` devient `&apos;`, `<` `&lt;`). Un clic sur la notification, ou sur son
    bouton, ouvre l'application à la page `lien` (piston://ouvrir?page=…) ; jamais Chrome, jamais une
    adresse web."""
    if titre.startswith(PREFIXE):
        titre = titre[len(PREFIXE):]
    ouvrir = echapper_xml(lien_ouvrir(lien))
    attributs = ' launch="%s" activationType="protocol"' % ouvrir
    if bouton:
        attributs += ' scenario="reminder"'                   # reste affichée jusqu'à ce qu'on réponde
    son = '<audio src="ms-winsoundevent:Notification.Reminder"/>' if urgent else ""
    actions = ""
    if bouton:
        actions = ('<actions><action content="Plus tard" arguments="dismiss" activationType="system"/>'
                   '<action content="%s" arguments="%s" activationType="protocol"/></actions>'
                   % (echapper_xml(bouton), ouvrir))
    return ('<toast%s><visual><binding template="ToastGeneric"><text>%s</text><text>%s</text></binding></visual>%s%s</toast>'
            % (attributs, echapper_xml(titre), echapper_xml(texte), son, actions))


def _api_toast():
    """Les classes WinRT des notifications. Le fil courant rejoint l'appartement COM multithread (WinRT n'est
    appelable qu'ainsi) ; s'il est déjà dans un appartement, il y reste."""
    from winrt.runtime import ApartmentType, init_apartment
    from winrt.windows.data.xml.dom import XmlDocument
    from winrt.windows.ui.notifications import ToastNotification, ToastNotificationManager
    try:
        init_apartment(ApartmentType.MULTI_THREADED)
    except OSError:
        pass
    return XmlDocument, ToastNotification, ToastNotificationManager


APPMODEL_ERROR_NO_PACKAGE = 15700
ERROR_INSUFFICIENT_BUFFER = 122


def paquet(api=None):
    """Le nom de famille du paquet MSIX quand l'application vient du Microsoft Store (le superviseur hérite de
    l'identité de l'enveloppe qui le lance), None sinon (installateur, développement)."""
    try:
        famille = api or _famille_du_paquet
        return famille() or None
    except Exception:
        return None


def _famille_du_paquet():
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.GetCurrentPackageFamilyName.argtypes = [ctypes.POINTER(wintypes.UINT), wintypes.LPWSTR]
    kernel32.GetCurrentPackageFamilyName.restype = wintypes.LONG
    longueur = wintypes.UINT(0)
    if kernel32.GetCurrentPackageFamilyName(ctypes.byref(longueur), None) != ERROR_INSUFFICIENT_BUFFER:
        return None                                   # APPMODEL_ERROR_NO_PACKAGE : pas de paquet
    tampon = ctypes.create_unicode_buffer(longueur.value)
    if kernel32.GetCurrentPackageFamilyName(ctypes.byref(longueur), tampon):
        return None
    return tampon.value


def _toast(xml, api=None, dans_un_paquet=None):
    """Affiche la notification au nom de l'application. Faux si Windows la refuse : une notification
    manquée n'arrête jamais ce qui l'a demandée. Dans le paquet du Store, le notifieur est celui de
    l'application du paquet (sans identifiant : Windows refuse un AppUserModelID étranger au paquet)."""
    try:
        XmlDocument, ToastNotification, ToastNotificationManager = (api or _api_toast)()
        document = XmlDocument()
        document.load_xml(xml)
        if paquet() if dans_un_paquet is None else dans_un_paquet:
            notifieur = ToastNotificationManager.create_toast_notifier()
        else:
            notifieur = ToastNotificationManager.create_toast_notifier(APPLICATION)
        notifieur.show(ToastNotification(document))
        return True
    except Exception:
        return False


def notifier(titre, texte, urgent=False, lien="/", bouton=None):
    """Un clic ramène l'application à la page `lien`. Avec `bouton`, la notification reste jusqu'à ce qu'on
    réponde."""
    if bouton:
        return _toast(xml_toast(titre, texte[:400], urgent, bouton=bouton, lien=lien))
    return _toast(xml_toast(titre, texte[:900], urgent, lien=lien))


# --- Région, réseau --------------------------------------------------------------------


def region(env=None, lire_locale=None):
    """Le pays des réglages de région de Windows (GetUserDefaultLocaleName : « fr-CH »)."""
    env = os.environ if env is None else env

    def lire():
        import ctypes
        tampon = ctypes.create_unicode_buffer(85)
        if ctypes.windll.kernel32.GetUserDefaultLocaleName(tampon, 85):
            return tampon.value
        return ""
    try:
        valeur = (lire_locale or lire)()
    except (OSError, AttributeError, ValueError):
        valeur = ""
    return code_pays(valeur) or region_env(env)


def nom_reseau():
    """Le nom du PC sur le réseau local (<nom>.local : Windows 10 et 11 répondent en mDNS)."""
    try:
        nom = socket.gethostname().split(".")[0]
    except OSError:
        return None
    return (nom + ".local") if nom else None


# --- Le dossier partagé avec la VM, sans suivre aucun lien ----------------------------------
#
# La VM écrit dans `partage-vm/` (monté par drvfs) : elle pourrait y poser un lien (un lien symbolique de
# WSL est un point d'analyse NTFS) pour détourner une écriture ou une lecture du PC. Windows n'a pas les
# descripteurs de dossier de POSIX : chaque élément du chemin est vérifié (ni lien, ni jonction, ni point
# d'analyse) juste avant l'opération. La fenêtre entre la vérification et l'opération est courte ; la VM n'a
# pas de compte root qui puisse l'élargir (vm/wsl.py : moteurs et Chrome sans sudo).


def _sans_lien(chemin, dossier=None):
    st = os.lstat(chemin)
    if _est_lien(st):
        raise OSError("lien refusé dans le dossier partagé : %s" % chemin)
    if dossier is True and not stat.S_ISDIR(st.st_mode):
        raise OSError("pas un dossier : %s" % chemin)
    if dossier is False and not stat.S_ISREG(st.st_mode):
        raise OSError("pas un fichier ordinaire : %s" % chemin)
    return st


def partage_deposer(racine, sous, source, nom):
    racine = Path(racine)
    racine.mkdir(parents=True, exist_ok=True)
    d = racine / sous
    try:
        d.mkdir()
    except FileExistsError:
        pass
    _sans_lien(d, dossier=True)
    cible = d / nom
    if os.path.lexists(cible):
        raise FileExistsError(nom)
    os.rename(source, cible)


def _est_lien(st):
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0)
                                             & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))


def partage_purger(racine, sous, nom):
    d = Path(racine) / sous
    try:
        _sans_lien(d, dossier=True)
        st = os.lstat(d / nom)
    except OSError:
        return False
    if _est_lien(st):                     # le lien seul, jamais ce vers quoi il pointe
        try:
            os.unlink(d / nom)
        except OSError:
            os.rmdir(d / nom)             # lien de dossier ou jonction
    elif stat.S_ISDIR(st.st_mode):
        shutil.rmtree(d / nom)            # rmtree ne traverse ni lien ni jonction (Python 3.12 et plus)
    else:
        os.unlink(d / nom)
    return True


def partage_lire(racine, sous, nom, fichier, maximum):
    d = Path(racine) / sous
    try:
        _sans_lien(d, dossier=True)
        _sans_lien(d / nom, dossier=True)
        _sans_lien(d / nom / fichier, dossier=False)
        with open(d / nom / fichier, "rb") as fh:
            return fh.read(maximum)
    except OSError:
        return None


def partage_ecrire(racine, sous, nom, fichier, octets):
    d = Path(racine) / sous
    try:
        _sans_lien(d, dossier=True)
        _sans_lien(d / nom, dossier=True)
        cible = d / nom / fichier
        if os.path.lexists(cible):
            if _est_lien(os.lstat(cible)) or not stat.S_ISREG(os.lstat(cible).st_mode):
                return False
            os.unlink(cible)
        with open(cible, "xb") as fh:
            fh.write(octets)
        return True
    except OSError:
        return False


def partage_lister(racine, sous):
    d = Path(racine) / sous
    try:
        _sans_lien(d, dossier=True)
        return os.listdir(d)
    except OSError:
        return None


def proteger_dossier(chemin, executer=None):
    """ACL du dossier : plus d'héritage du dossier parent ; contrôle total au compte, à SYSTEM et aux
    administrateurs (comme %LOCALAPPDATA% lui-même), rien pour les autres comptes du PC. Par SID : ni le
    nom du compte ni la langue de Windows n'interviennent."""
    os.makedirs(chemin, exist_ok=True)
    try:
        import getpass
        compte = os.environ.get("USERDOMAIN", "") + "\\" + getpass.getuser() if os.environ.get("USERDOMAIN") else getpass.getuser()
        r = (executer or subprocess.run)(
            ["icacls", str(chemin), "/inheritance:r", "/grant:r", "%s:(OI)(CI)F" % compte,
             "*S-1-5-18:(OI)(CI)F", "*S-1-5-32-544:(OI)(CI)F"],
            capture_output=True, text=True, timeout=60, creationflags=CREATE_NO_WINDOW)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def version_systeme():
    import platform
    return platform.version()


# --- Préparer Windows pour la machine virtuelle (vm/wsl.py) ---------------------------------------

ERREUR_ANNULEE = 1223             # ERROR_CANCELLED : la personne a répondu « Non » à Windows


def en_administrateur(programme, parametres=""):
    """Lance `programme` avec les droits d'administrateur et attend sa fin : Windows demande d'abord l'accord
    de la personne (contrôle de compte d'utilisateur). Rend le code de sortie, ou None si elle a refusé.
    La demande est rattachée à la fenêtre au premier plan (celle de Piston, où l'on vient de cliquer) :
    sinon Windows la laisse clignoter dans la barre des tâches. Le programme tourne sans fenêtre : `wsl.exe`
    est un programme de console, et la montrer ouvrirait un terminal noir pendant l'activation. Rien n'est
    caché à la personne pour autant : la demande de Windows nomme le programme et son éditeur (Microsoft)."""
    import ctypes
    from ctypes import wintypes

    class SHELLEXECUTEINFOW(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wintypes.HWND),
                    ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR),
                    ("lpParameters", wintypes.LPCWSTR), ("lpDirectory", wintypes.LPCWSTR),
                    ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE), ("lpIDList", ctypes.c_void_p),
                    ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY), ("dwHotKey", wintypes.DWORD),
                    ("hIconOrMonitor", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]

    SEE_MASK_NOCLOSEPROCESS, SEE_MASK_FLAG_NO_UI, SW_HIDE, INFINI = 0x40, 0x400, 0, 0xFFFFFFFF
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(SHELLEXECUTEINFOW)]
    shell32.ShellExecuteExW.restype = wintypes.BOOL
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    user32.GetForegroundWindow.restype = wintypes.HWND

    info = SHELLEXECUTEINFOW()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = SEE_MASK_NOCLOSEPROCESS | SEE_MASK_FLAG_NO_UI
    info.hwnd = user32.GetForegroundWindow()
    info.lpVerb, info.lpFile, info.lpParameters, info.nShow = "runas", programme, parametres, SW_HIDE
    if not shell32.ShellExecuteExW(ctypes.byref(info)):
        erreur = ctypes.get_last_error()
        if erreur == ERREUR_ANNULEE:
            return None
        raise ctypes.WinError(erreur)
    try:
        kernel32.WaitForSingleObject(info.hProcess, INFINI)
        code = wintypes.DWORD()
        kernel32.GetExitCodeProcess(info.hProcess, ctypes.byref(code))
        return ctypes.c_int32(code.value).value            # wsl.exe rend aussi des codes négatifs
    finally:
        kernel32.CloseHandle(info.hProcess)


def redemarrage_en_attente():
    """Vrai si Windows attend un redémarrage pour finir d'installer ou d'activer une fonction (servicing :
    clé RebootPending, lisible sans droits d'administrateur)."""
    import winreg
    try:
        winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                       r"SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending").Close()
        return True
    except OSError:
        return False


EWX_REBOOT = 0x02
"""ExitWindowsEx : redémarrer, sans EWX_FORCE (0x04) ni EWX_FORCEIFHUNG (0x10) : une application qui a du
travail non enregistré le dit, comme pour « Redémarrer » du menu Démarrer."""
EWX_RESTARTAPPS = 0x40
"""Et rouvrir après la connexion les applications inscrites par RegisterApplicationRestart : Piston du Microsoft
Store s'y inscrit (plateformes/windows/app/src/paquet.rs), car ses écritures dans HKCU, donc dans RunOnce, sont
virtualisées et invisibles de Windows."""
RAISON_REDEMARRAGE = 0x80000000 | 0x00040000 | 0x00000002
"""Prévu (SHTDN_REASON_FLAG_PLANNED), par une application (MAJOR_APPLICATION), pour une installation
(MINOR_INSTALLATION) : ce que le journal des événements de Windows retient."""


def redemarrer(rouvrir=None, api=None):
    """Redémarre le PC. `rouvrir` : le programme à lancer une fois, à la session suivante (RunOnce du compte,
    sans droits d'administrateur), donné par l'installation sans le Store ; dans le paquet du Store, l'enveloppe
    ne le donne pas et Windows rouvre Piston lui-même (EWX_RESTARTAPPS). Par l'API de Windows, sans lancer
    `shutdown.exe` ni aucun autre programme."""
    if rouvrir:
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER,
                              r"Software\Microsoft\Windows\CurrentVersion\RunOnce") as cle:
            winreg.SetValueEx(cle, "Piston", 0, winreg.REG_SZ, '"%s"' % rouvrir)
    (api or _redemarrer_api)()


def _redemarrer_api():
    """ExitWindowsEx demande le droit d'arrêter l'ordinateur (SeShutdownPrivilege) : tout compte l'a, mais il
    est désactivé tant que le processus ne l'active pas."""
    import ctypes
    from ctypes import wintypes

    class LUID(ctypes.Structure):
        _fields_ = [("LowPart", wintypes.DWORD), ("HighPart", wintypes.LONG)]

    class LUID_AND_ATTRIBUTES(ctypes.Structure):
        _fields_ = [("Luid", LUID), ("Attributes", wintypes.DWORD)]

    class TOKEN_PRIVILEGES(ctypes.Structure):
        _fields_ = [("PrivilegeCount", wintypes.DWORD), ("Privileges", LUID_AND_ATTRIBUTES * 1)]

    TOKEN_ADJUST_PRIVILEGES, TOKEN_QUERY, SE_PRIVILEGE_ENABLED = 0x20, 0x08, 0x02
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi32.LookupPrivilegeValueW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.POINTER(LUID)]
    advapi32.AdjustTokenPrivileges.argtypes = [wintypes.HANDLE, wintypes.BOOL, ctypes.POINTER(TOKEN_PRIVILEGES),
                                               wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p]
    user32.ExitWindowsEx.argtypes = [wintypes.UINT, wintypes.DWORD]

    jeton = wintypes.HANDLE()
    if not advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), TOKEN_ADJUST_PRIVILEGES | TOKEN_QUERY,
                                     ctypes.byref(jeton)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        droit = TOKEN_PRIVILEGES(1)
        droit.Privileges[0].Attributes = SE_PRIVILEGE_ENABLED
        if not advapi32.LookupPrivilegeValueW(None, "SeShutdownPrivilege", ctypes.byref(droit.Privileges[0].Luid)):
            raise ctypes.WinError(ctypes.get_last_error())
        advapi32.AdjustTokenPrivileges(jeton, False, ctypes.byref(droit), 0, None, None)
        erreur = ctypes.get_last_error()             # ERROR_NOT_ALL_ASSIGNED (1300) : le droit manque au compte
        if erreur:
            raise ctypes.WinError(erreur)
    finally:
        kernel32.CloseHandle(jeton)
    if not user32.ExitWindowsEx(EWX_REBOOT | EWX_RESTARTAPPS, RAISON_REDEMARRAGE):
        raise ctypes.WinError(ctypes.get_last_error())
