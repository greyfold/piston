# Piston Emploi : réponse au rapport de certification du 23.12.2026

Produit 9PH0G8W0TB5W, éditeur Greyfold. Deux motifs de refus : politique 10.2.4.1 (dépendance non déclarée au
Microsoft C++ Redistributable) et politique 10.6.3 (capacité restreinte refusée, nom laissé vide dans le rapport :
c'était `unvirtualizedResources`, seule capacité restreinte du paquet avec `runFullTrust`).

La partie 1 se colle dans Partner Center (« Notes for certification » de la soumission, et justification de
`runFullTrust` dans « Submission options › Restricted capabilities »). La partie 2 est pour nous : où le code
prouve chaque phrase. Ne rien coller de la partie 2.

---

## Partie 1. À coller dans Partner Center (anglais)

### Notes for certification

Version courte réellement collée (la limite de Partner Center est de 6000 caractères) :
`partner-center/notes-for-certification.txt`. Version longue :

> **What changed since the 12/23/2026 report**
>
> **1. Policy 10.2.4.1, Microsoft C++ Redistributable (MSVCP140.dll).** Fixed: the app no longer depends on the
> Visual C++ Redistributable. `piston.exe` now links the Visual C++ runtime statically (`/MT`), including the
> speech-recognition library that pulled in MSVCP140.dll. The embedded Python ships its own `vcruntime140.dll`
> inside the package, and the unused Python modules that required MSVCP140 or MFC were removed. Every build now
> reads the import table of each .exe, .dll and .pyd in the package and fails if a Visual C++ runtime DLL is
> neither shipped nor covered by a declared dependency. Our automated test installs the package on x64 and ARM64
> Windows and checks that `piston.exe` loads no Visual C++ runtime DLL and that Python loads only the one inside
> the package.
>
> **2. Policy 10.6.3, restricted capability.** The denied capability, `unvirtualizedResources`, has been removed,
> together with the `desktop6:FileSystemWriteVirtualization` and `desktop6:RegistryWriteVirtualization`
> declarations. The package keeps standard MSIX file-system and registry virtualization. Its only restricted
> capability is `runFullTrust`:
>
> ```xml
> <Capabilities>
>   <rescap:Capability Name="runFullTrust" />
>   <DeviceCapability Name="microphone" />
> </Capabilities>
> ```
>
> What used the capability, and what replaces it:
> - User data, previously in `%LOCALAPPDATA%\Recherche emploi`, now lives in the package's own `LocalState`
>   folder. Windows removes it when the app is uninstalled.
> - "Open at sign-in", previously an HKCU `Run` value, now uses a declared startup task. It is off by default,
>   the user turns it on from the app's menu, and it appears in Settings > Apps > Startup:
>
>   ```xml
>   <desktop:Extension Category="windows.startupTask" Executable="piston.exe"
>       EntryPoint="Windows.FullTrustApplication" uap10:Parameters="--cache">
>     <desktop:StartupTask TaskId="PistonDemarrage" Enabled="false" DisplayName="Piston Emploi" />
>   </desktop:Extension>
>   ```
> - Reopening the app after the restart that finishes enabling WSL, previously an HKCU `RunOnce` value, now uses
>   `RegisterApplicationRestart` (not after a crash or a hang). The restart, requested only when the user clicks
>   "Restart now", uses `ExitWindowsEx(EWX_REBOOT | EWX_RESTARTAPPS)` without forcing applications to close.
>
> The package writes no value under `Run` or `RunOnce` and needs no virtualization exclusion.
>
> **3. Remaining external dependency: Windows Subsystem for Linux (disclosed at the start of the description).**
> The AI assistants and the browser the app drives run inside a dedicated WSL 2 distribution, never on the
> Windows host. If WSL is not enabled, the app explains this on its start screen and offers a "Prepare my PC"
> button. That button runs `wsl.exe --install --no-distribution` through the standard UAC prompt. This is the
> only elevation, and it needs explicit consent. It enables Windows optional components for the whole PC and
> needs a restart. The app writes nothing to HKLM itself. If the user declines the UAC prompt, nothing changes and
> the screen says so. The app also tells the user, before the prompt, that this is a PC-wide Windows setting that
> needs administrator approval and a restart.
>
> Inside the distribution, the app's account has no sudo. Automatic mounting of Windows drives (`/mnt/c`) and
> Windows interop (launching .exe files) are disabled in `/etc/wsl.conf`. The only Windows folder mounted is the
> app's own exchange folder. WSLg (the Windows desktop display, clipboard and audio) is unmounted from the
> distribution. A firewall rule (nftables) blocks the app's account and its browser from private and link-local
> addresses: the Windows host through the WSL gateway, the local network, and cloud metadata endpoints. Only DNS
> is allowed. Known limits, documented for users: all WSL 2 distributions of a Windows account share one Linux
> kernel and one loopback interface, so services that the user runs on localhost in another distribution (or on
> Windows, in WSL's optional "mirrored" networking mode) stay reachable on loopback. The app's own dashboard
> requires a per-install token.
>
> **What stays after uninstalling.** Windows deletes the package and its LocalState folder, which holds the app
> data, the virtual disk of the WSL distribution and the AI assistants' sign-ins (stored inside that disk). Three
> things stay, and the Store description explains how to remove them:
> - the WSL registration of the distribution `Piston-emploi`: `wsl --unregister Piston-emploi`;
> - up to two generic credentials in Windows Credential Manager (`jobsearch-apify`, `jobsearch-icloud`), which
>   only exist if the user stored those optional keys. In-app "Erase my data" removes them;
> - WSL itself, which can be uninstalled from Settings > Apps if nothing else uses it.
>
> **How to test.** The app is in French. On first launch, if WSL is not enabled, click "Préparer ton PC", accept
> the UAC prompt, then "Redémarrer maintenant". After the restart the app downloads Ubuntu from Canonical and
> prepares its virtual machine, which takes 15 to 30 minutes and needs an internet connection and hardware
> virtualization. The AI features need the tester's own account with one of the supported AI assistants (Claude
> Code, Codex, Antigravity CLI or Grok Build). No API key or payment information is required by the app itself.
> Without an AI account, the dashboard, profile, job list, application tracking and document editor remain
> testable.
>
> **Generative AI (policy 11.16).** The app uses live generative AI through the user's own AI assistant to
> analyse job ads and draft application documents. Users can report inappropriate content to us from any page
> with the "Signaler" (Report) button.
>
> **Privacy (policy 10.5.1).** The privacy policy is at https://greyfold.ch/product/piston/privacy/ (French: https://greyfold.ch/fr/product/piston/privacy/).
> It lists what the app stores on the PC, what it sends to the user's own AI provider (contact details replaced by
> tags first), the other services it contacts, the optional reports, the microphone (local dictation only) and how
> to delete the data.
>
> **Consent (policy 10.5.2).** Before anything else, the first screen asks the user to accept the terms of use.
> Section 6 names what is sent to the AI provider the user chooses, what is masked first, and how to withdraw the
> consent (sign out under "Réglages > Fournisseur d'IA"). Nothing is sent until the user connects their own account.
> The terms can be read in French, English and German.

### Justification de `runFullTrust` (Submission options › Restricted capabilities)

> Piston Emploi is a desktop (Win32) application: a Tauri/WebView2 window and an embedded Python process that
> serves its local dashboard and manages a WSL 2 virtual machine through `wsl.exe`. It needs to run at medium
> integrity to start these processes, to use the Windows Credential Manager for optional API keys, and to read
> Outlook (classic) mail read-only through COM when the user enables it. It declares no other restricted
> capability.

---

## Partie 2. Preuves dans le code (ne pas coller)

Branche `bugfix/certification-store` : runtime (`7d4e9a9`), capacité retirée (`3a1fde5`), WSL (`a17f3c1`),
ARM64 (`b0f9b71`, `7bdd5a0`), dictée portable (`f207395`), ARM64 sans dictée et bouton caché quand elle n'est
pas possible (`addaaa4`).

Constaté par la CI (`windows.yml`, exécution 51321185998, tâches `store (x64)` et `store (arm64)` vertes) sur le
paquet installé :
« Capacités : runFullTrust, microphone », données dans
`…\Packages\Greyfold.PistonEmploi_sw0hcam2ng2b4\LocalState\Recherche emploi`, « Aucun runtime Visual C++ pris
au système », kit de certification « Résultat : PASS » (seul « Blocked executables », facultatif, échoue).
Constaté par `travailleur-wsl.yml` (exécution 51310419952, vrai WSL2) : VM neuve puis existante « prête »,
WSLg non monté, filtre chargé, passerelle Windows et adresses privées refusées, DNS et Internet joignables.

### 10.2.4.1, runtime Visual C++

| Affirmation | Où |
|---|---|
| Binaires qui importaient le runtime (paquet 0.7.4 de la CI) : `piston.exe` → MSVCP140 (95 symboles `std::`, whisper.cpp) ; `win32comext/mapi/{mapi,exchange}.pyd` → MSVCP140 ; `pythonwin/*` → mfc140u.dll ; le reste → VCRUNTIME140 seulement | analyse des tables d'import du MSIX de la CI `51056634879` et des roues x64/ARM64 de `uv.lock` |
| Liaison statique pour x64 et ARM64 | `plateformes/windows/app/.cargo/config.toml` ; tauri-build lie déjà vcruntime en statique (crate `static_vcruntime`), cmake-rs passe `/MT` à whisper.cpp dès `crt-static` |
| Python livre `vcruntime140.dll` et `vcruntime140_1.dll` | paquet NuGet `python`/`pythonarm64` 3.14.11, dossier `tools/` (sommes épinglées dans `construire.ps1`) |
| Modules inutilisés retirés | `plateformes/windows/construire.ps1`, étape 3 ; Outlook n'utilise que `win32com.client` (`src/jobsearch/hote/outlook.py:35`) |
| Contrôle à la construction | `plateformes/windows/verifier_runtime.py`, appelé deux fois par `construire.ps1` (paquet Store avec son manifeste, installateur) ; tests `tests/test_verifier_runtime.py` |
| Contrôle après installation | `.github/workflows/windows.yml`, tâche `store` (x64 et ARM64) : modules chargés par `piston.exe` et `python.exe` |
| La dictée ne plante pas sur un autre processeur que celui du runner | `plateformes/windows/app/ggml-portable.cmake` (GGML_NATIVE coupé, socle AVX2/BMI2/FMA/F16C ou armv8.2 + dotprod), `app/src/dictee.rs` (`processeur_compatible`, vérifié avant de dicter) |

### 10.6.3, capacité retirée

| Affirmation | Où |
|---|---|
| Seule capacité restreinte : `runFullTrust` | `plateformes/windows/store/AppxManifest.xml` ; `tests/test_paquet_store.py` |
| Données dans LocalState, copie unique d'une installation précédente, l'ancien dossier intact | `plateformes/windows/app/src/paquet.rs:77` (`donnees`), `:93` (`migrer`), appelés par `chemins.rs:33` |
| Tâche de démarrage, éteinte au départ | manifeste ; `plateformes/windows/app/src/ouverture.rs:16,40` |
| Réouverture après redémarrage | `paquet.rs:168` (`RegisterApplicationRestart`, `RESTART_NO_CRASH \| RESTART_NO_HANG`), `src/jobsearch/hote/windows.py:496,560` (`EWX_RESTARTAPPS`, sans `EWX_FORCE`) |
| Aucune écriture Run/RunOnce dans le paquet | `paquet.rs:158` (`programme()` vaut None dans le paquet, donc pas de `PISTON_APPLICATION`), `hote/windows.py:505` (RunOnce seulement si `rouvrir` est donné) |

### Les six points de Microsoft (si un testeur les repose)

1. **Exclusions de virtualisation** : il n'y en a plus aucune (ni `unvirtualizedResources`, ni `desktop6`, ni
   `virtualization:ExcludedDirectories`). Avant : `desktop6:*WriteVirtualization=disabled` coupait la
   virtualisation pour **tout** AppData et **tout** HKCU, pas seulement `Recherche emploi`. C'est pour cela qu'une
   exclusion limitée n'était pas démontrable.
2. **Windows 10** : MinVersion 10.0.19041.0. Les mécanismes utilisés (LocalState, StartupTask depuis 1607,
   `uap10:Parameters` depuis 2004, RegisterApplicationRestart) existent sur Windows 10 2004 et plus. La
   virtualisation d'AppData s'y comporte comme sur Windows 11 (1903 et plus). **Pas essayé sur Windows 10** : voir
   la recette. WebView2 n'y est pas garanti, et `wsl --install --no-distribution` demande un WSL à jour.
3. **Activation de WSL** : élévation par UAC (`runas`, `hote/windows.py:433-466`), lancée seulement par le bouton
   (`vm/wsl.py:618-652`, route `POST /demarrage/preparer`). C'est `wsl.exe` qui modifie la machine (composants
   facultatifs de Windows, HKLM), pas Piston. Piston lit seulement `RebootPending` (`hote/windows.py:481`). Textes
   de l'écran : `_macros.html:778-781` (réglage pour tout le PC, droits d'administrateur, redémarrage), refus
   à `:768`.
4. **Run / RunOnce** : plus aucune écriture dans le paquet. L'installateur direct (hors Store) garde la valeur
   `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`, nom `Piston` (greffon autostart de Tauri), et
   `...\RunOnce`, nom `Piston` (`hote/windows.py:505`).
5. **Ce que WSL et l'IA peuvent atteindre** :
   - compte `piston` sans sudo, pas de montage automatique, pas d'interopérabilité (`vm/wsl.py:73-96`) ;
   - seul `partage-vm` monté (`vm/wsl.py:100`) ;
   - WSLg retiré (`:119`, `:378`) et filtre nftables (`:133`, `:389`), posés à chaque démarrage, avant tout code du
     compte au premier démarrage ;
   - Chrome dans un espace réseau à part (`:169`) ;
   - l'outil web de l'IA refuse les adresses non publiques (`src/jobsearch/mcp_vm.py:405`) ;
   - l'hôte ne lance jamais de moteur d'IA ni Chrome (règle du dépôt, `tests/test_frontiere_vm.py`).

   **Limites réelles** :
   - boucle locale commune à toutes les distributions WSL2 du compte (et à Windows en mode « mirrored ») ;
   - root dans la distribution pourrait monter un disque de Windows : la protection est l'absence de sudo, et root
     n'est lancé que depuis Windows ;
   - une faille du noyau Linux reste un risque ;
   - le masquage de WSLg, s'il échoue, est seulement noté dans `vm.log` (le démarrage continue).
6. **Ce qui reste après désinstallation** : voir la note ci-dessus et `docs/store/desinstaller.md`. L'application
   n'a pas encore de bouton pour supprimer la machine virtuelle : « Effacer mes données » la garde
   (`src/jobsearch/effacement.py:7`). C'est une amélioration à prévoir, avec une maquette avant le code.

### Autres politiques relues (Store Policies 7.20) : à faire dans Partner Center, pas dans le code

- **10.5.1** : une URL de règle de confidentialité est obligatoire pour une application Win32. Publiée le
  23.12.2026 : https://greyfold.ch/product/piston/privacy/ (anglais), https://greyfold.ch/fr/product/piston/privacy/ (français ; pas de version
  allemande, la fiche DE prend l'adresse anglaise). Elle couvre le CV, les candidatures, le courrier lu, le micro
  (dictée locale), l'envoi au fournisseur d'IA choisi, les autres services contactés et les signalements. Source :
  `src/views/PistonPrivacy.astro` du dépôt du site ; à relire dès que l'app change ce qu'elle envoie.
- **10.5.2** : l'accord explicite est dans les conditions d'utilisation, à accepter avant toute page
  (`_conditions_fr.html`, point 6, et ses traductions ; `VERSION_CONDITIONS` dans `src/jobsearch/profil.py`). Il se
  retire en se déconnectant du fournisseur d'IA. Test : `tests/test_conditions.py`.
- **11.16** : déclarer l'IA générative dans Partner Center (questionnaire) et dans la description (fait, voir
  `description.md`) ; le bouton « Signaler » sert de canal de signalement (il n'apparaît que si le relais des
  signalements est configuré).
- **10.3.1** : pas de compte de démonstration possible pour les moteurs d'IA (comptes personnels). Les notes
  ci-dessus expliquent quoi tester sans.
- **10.2.2** : les moteurs d'IA et Chrome sont installés dans la VM au premier démarrage. C'est la fonction
  décrite et annoncée en tête de la description.
- **11.11** : questionnaire IARC à remplir en tenant compte du contenu généré.
- Kit de certification : la CI l'exécute sur le paquet x64. Seul le test facultatif « Blocked executables »
  échoue, sur des chaînes comme `cmd` ou `bash` dans les bibliothèques standard de Python et de Node.
