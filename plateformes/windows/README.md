# Piston pour Windows

La même application que sur Mac, sur Windows 11 (x64 d'abord, ARM64 ensuite). Tout ce qui est commun vit
à la racine du dépôt (`src/jobsearch`) ; ici, seulement ce qui est propre à Windows :

| Où | Quoi |
|---|---|
| `app/` | L'enveloppe (Tauri v2, Rust) : fenêtre WebView2, icône de la zone de notification, dictée (whisper.cpp), mises à jour, ouverture à la connexion. |
| `construire.ps1` | Construit l'installateur `dist\windows\Piston-<version>-installation.exe`. |
| `RECETTE.md` | La liste de parité avec le Mac, à dérouler sur un Windows neuf. |
| `src/jobsearch/hote/windows.py` | (commun au dépôt) Gestionnaire d'identification, notifications, ACL du dossier, verrous. |
| `src/jobsearch/vm/wsl.py` | (commun au dépôt) La machine virtuelle : une distribution WSL2 dédiée, durcie. |

## Ce qui change par rapport au Mac

- **Machine virtuelle** : une distribution WSL2 « Piston-<nom> », importée d'une image Ubuntu de Canonical
  (somme vérifiée) dans `%LOCALAPPDATA%\Recherche emploi\wsl\`. WSL isole moins que Virtualization.framework :
  root y pourrait monter les disques de Windows. D'où le durcissement de `vm/wsl.py` : ni montage automatique,
  ni interopérabilité (aucun `.exe` lancé depuis la VM), compte `piston` sans sudo pour le travailleur, les
  moteurs et Chrome (ce qui demande root vient de Windows, `wsl -u root`), seul `partage-vm` monté, Chrome et
  l'écran dans un espace de noms réseau à part (WSL relaierait sinon DevTools et VNC vers Windows), WSLg (écran,
  presse-papiers, son et micro du bureau de Windows) retiré de la distribution, et un filtre nftables : le compte
  `piston` et Chrome n'atteignent qu'Internet, ni le PC par la passerelle de WSL, ni le réseau local. Les risques
  qui restent : la boucle locale est commune à toutes les distributions WSL2 du compte (et, en réseau
  « mirrored », à Windows) ; une faille du noyau Linux donnerait accès au compte Windows.
- **WSL s'active une fois, depuis l'application** : rien à taper. Si WSL manque, l'écran de démarrage
  l'explique et propose « Préparer mon PC ». Piston lance alors `wsl.exe --install --no-distribution` avec les
  droits d'administrateur, et Windows demande son accord (contrôle de compte d'utilisateur) ; `wsl.exe` tourne
  sans fenêtre, sinon un terminal noir s'ouvrirait. Un bouton redémarre ensuite le PC (API `ExitWindowsEx`,
  sans forcer, comme « Redémarrer » du menu Démarrer ; aucun programme lancé), et Piston se rouvre à la session suivante (clé
  `RunOnce` du compte, chemin donné par l'enveloppe dans `PISTON_APPLICATION` ; dans le paquet du Store,
  `RegisterApplicationRestart` et `EWX_RESTARTAPPS`, voir « Par le Microsoft Store »). Si la virtualisation est
  coupée dans le PC, l'écran le dit en clair. Voir `vm/wsl.py` (`preparer`) et `hote/windows.py`.
- **Processeurs et mémoire** de la VM : WSL les règle pour toutes les distributions à la fois
  (`%USERPROFILE%\.wslconfig`), que l'application ne touche pas ; `vm.cpus` et `vm.memoire` n'ont pas d'effet.
- **Dictée** : whisper.cpp sur le PC (modèle « small » multilingue, 190 Mo, téléchargé à la première dictée,
  empreinte vérifiée). La reconnaissance de Windows enverrait la voix à Microsoft. whisper.cpp est compilé pour
  un socle d'instructions fixe, pas pour la machine qui construit (`app/ggml-portable.cmake` : AVX2, BMI2, FMA et
  F16C sur x64, comme tout PC sous Windows 11) ; sur un processeur plus ancien, le bouton du micro n'apparaît pas.
  **Pas encore sur ARM64** : whisper.cpp s'y compile, mais les liaisons Rust que bindgen en tire ont une
  disposition fausse ; le paquet ARM64 sort sans dictée, et sans bouton du micro.
- **Courrier** : Outlook (classique) en lecture seule, en plus d'iCloud Mail (IMAP, comme sur Mac) ; Gmail par le connecteur Claude.
- **Coffre à clés** : le gestionnaire d'identification de Windows (jeton Apify).
- **Notifications** : toasts Windows, au nom de Piston, par l'API de Windows (WinRT, paquets `winrt-*`) dans le
  processus Python : aucun PowerShell n'est lancé (l'antivirus de Windows le soupçonnait) ; un clic ramène l'application à la page de la notification
  (`piston://ouvrir?page=/dossier/…`, lu par `navigation.rs` ; seul un chemin du tableau de bord est suivi).

## Construire (développeur)

Tout se fait dans PowerShell, depuis la racine du dépôt. La construction ne demande pas WSL ; lancer
l'application, si (la machine virtuelle de Piston est une distribution WSL2).

### 1. Les outils, une fois

Sur Windows 11, avec `winget` (les mêmes outils que la CI, `.github/workflows/windows.yml`) :

```powershell
winget install --id Git.Git
winget install --id astral-sh.uv
winget install --id OpenJS.NodeJS.LTS          # Node.js 22 en CI : l'outil de Tauri passe par npx
winget install --id Rustlang.Rustup            # puis : rustup default stable-msvc
winget install --id Microsoft.VisualStudio.2022.BuildTools --override "--quiet --wait --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended"
winget install --id Kitware.CMake              # dictée (whisper.cpp)
winget install --id LLVM.LLVM                  # dictée (bindgen de whisper-rs)
# Sur un PC ARM64, la construction se fait sans la dictée (voir « Dictée » plus haut). Pour l'essayer quand même
# (PISTON_DICTEE_ARM64=1) : les outils C++ ARM64 et le composant CMake de Visual Studio (Ninja) ; whisper.cpp
# refuse le compilateur de Microsoft sur ARM, construire.ps1 le construit alors avec Ninja et clang-cl (LLVM).
[Environment]::SetEnvironmentVariable("LIBCLANG_PATH", "C:\Program Files\LLVM\bin", "User")
```

Rouvrir PowerShell (pour le `PATH` et `LIBCLANG_PATH`), puis vérifier :
`git --version; uv --version; node --version; cargo --version; cmake --version; clang --version`.
WebView2 est déjà dans Windows 11, et Tauri télécharge NSIS lui-même à la première construction. Sans
CMake ni LLVM, construire sans la dictée : `$env:PISTON_SANS_DICTEE = "1"` (ou `cargo build
--no-default-features`).

Pour lancer l'application, activer WSL une fois, en administrateur, puis redémarrer :
`wsl --install --no-distribution`. Si PowerShell refuse les scripts :
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

### 2. Le code et ses tests

```powershell
git clone https://github.com/greyfold/piston.git; cd piston
git checkout develop                           # git flow : le travail part de develop (README racine)
uv sync --frozen                               # .venv, aux versions de uv.lock
uv run pytest -q                               # les tests du code commun, dont ceux qui ne tournent que sous Windows
```

Les tests de l'enveloppe (Rust) demandent des ressources et des icônes, même vides :

```powershell
cd plateformes\windows\app
New-Item -ItemType Directory -Force ressources\python, ressources\racine | Out-Null
npx --yes @tauri-apps/cli@2 icon ..\..\..\ressources\icone.png -o icons
cargo test --release
cd ..\..\..
```

### 3. Essayer l'application sans installateur (boucle de développement)

L'enveloppe tourne sur le code du dépôt et sur le Python de `.venv` : une modification de `src/jobsearch`
se voit en relançant l'application, sans rien reconstruire. Après l'étape précédente (icônes, ressources) :

```powershell
cd plateformes\windows\app
cargo build                                    # debug : une console s'ouvre avec la fenêtre (journal Rust)
                                               # cargo build --no-default-features : sans la dictée
$env:PISTON_PYTHON  = (Resolve-Path ..\..\..\.venv\Scripts\python.exe).Path
$env:PISTON_RACINE  = (Resolve-Path ..\..\..).Path
$env:PISTON_DONNEES = "$env:TEMP\piston-essai"  # données d'essai, à part de celles de la personne
$env:PISTON_PORT    = "8791"
.\target\debug\piston.exe
```

Les variables sont lues par `src/chemins.rs` ; sans elles, l'enveloppe cherche le Python et le code dans ses
ressources (application installée).

Ce qu'il faut regarder, dans `$env:PISTON_DONNEES\logs\` : `superviseur.log` (processus lancés, délais),
`superviseur-erreurs.log` (sortie d'erreur du Python du superviseur, vidée à chaque lancement : la trace quand
l'écran dit « le superviseur s'est arrêté (code 1) »),
`vm.log` (étapes du démarrage de la VM et leur durée, garde de la distribution), `vm-demarrage.log` (sortie d'un
démarrage relancé) et `connexion.log` (connexion aux moteurs d'IA, étapes de chaque tentative, sans code ni
jeton). Le dernier démarrage est décrit dans `vm\demarrage.json` ; « Signaler » en joint le résumé anonymisé.
Le journal du **travailleur** est écrit par la VM dans le dossier partagé :
`$env:PISTON_DONNEES\partage-vm\logs\travailleur.log` (avec `ecran.log` et `chrome.log`), pas dans `logs\`.
Quand le lancement échoue, `vm.log` note ce que la VM en voit (processus, écoute du port, réponse HTTP sans
jeton) et la fin de ce journal, nettoyée.

**La machine virtuelle n'a qu'un nom par PC** : `Piston-<vm.nom>` (`config/settings.yaml`, « emploi »), et
ses ports (8776, 8777) sont fixes. Une version de développement et une version installée sur le même PC
utilisent donc la même distribution : ne jamais lancer les deux à la fois. Pour une VM de développement à
part, pointer `PISTON_RACINE` vers une copie du dépôt où `vm.nom` (et `vm.port`) sont changés.

### 4. L'installateur

```powershell
plateformes\windows\construire.ps1
```

Le script repart de zéro à chaque fois (`plateformes\windows\app\ressources` est effacé) :
1. télécharge le Python de python.org (paquet NuGet `python`, ou `pythonarm64`), à la version et à la somme
   SHA-256 épinglées dans le script, vérifie que `python.exe` et ses DLL sont signés par la Python Software
   Foundation, et le copie dans les ressources. Un Python signé par un éditeur connu est ce que l'antivirus de
   Windows soupçonne le moins ; celui de python-build-standalone, utilisé jusqu'à la 0.7.3, ne l'est pas ;
2. copie `pyproject.toml`, `uv.lock`, `src` et `config` ;
3. installe les dépendances aux versions et sommes de `uv.lock`, relie le code par un `.pth` relatif, et
   vérifie que `jobsearch` se charge avec `hote.SYSTEME == "windows"` ;
4. tire les icônes de `ressources\icone.png` ;
5. construit l'enveloppe et l'installateur NSIS (par utilisateur, sans droits d'administrateur) ;
6. vérifie qu'aucun programme livré ne dépend du « Microsoft Visual C++ Redistributable », absent d'un Windows
   neuf (`verifier_runtime.py`) : piston.exe lie le runtime en statique (`app/.cargo/config.toml`), le Python de
   python.org livre son `vcruntime140.dll`, et les parties de pywin32 qui demandent MSVCP140 ou MFC (Pythonwin,
   MAPI), inutilisées, sont retirées. La construction échoue sinon.

Résultat : `dist\windows\Piston-<version>-installation.exe` (la version vient de `pyproject.toml`). La
construction prend plusieurs minutes la première fois (Rust compile tout, avec `lto`).

Variables facultatives (détail en tête de `construire.ps1`) :

| Variable | Effet |
|---|---|
| `PISTON_SANS_DICTEE=1` | Sans la dictée : ni CMake ni LLVM. |
| `PISTON_CLE_MAJ` | Clé publique des mises à jour. Sans elle, l'application ne cherche pas de mise à jour. Avec elle, la configuration du greffon est écrite même sans clé privée (sinon il panique au démarrage). |
| `TAURI_SIGNING_PRIVATE_KEY` (+ `_PASSWORD`) | Signe l'installateur pour le flux des mises à jour (`.sig`, `latest.json`). Publication seulement. |
| `PISTON_SIGNATURE` | Commande de signature Authenticode (`%1` = fichier). Publication seulement. |
| `-Publier` | Exige les clés des mises à jour et produit `latest.json` : voir « Publier ». |

Un installateur de développement s'installe par-dessus une version publiée (même identifiant
`app.rechercheemploi.piston`) : sur un PC qui sert vraiment, préférer la boucle du point 3, ou une VM Windows.

### 5. Sans Windows

Chaque envoi sur GitHub construit l'installateur (`.github/workflows/windows.yml`, artefact
`piston-windows` de l'exécution). Les tests du code commun tournent aussi sous Windows (`tests.yml`) et l'invité
de la VM est éprouvé sur Ubuntu amd64 et arm64 (`invite.yml`).

### Problèmes fréquents

- **`link.exe` introuvable** ou erreur de l'éditeur de liens : les Build Tools de Visual Studio (charge de
  travail C++) manquent, ou Rust n'est pas sur `stable-msvc`.
- **`Unable to find libclang`** : LLVM manque ou `LIBCLANG_PATH` n'est pas réglé (rouvrir PowerShell), ou
  construire sans la dictée.
- **`plugins > updater doesn't exist`** : `TAURI_SIGNING_PRIVATE_KEY` est réglée sans `PISTON_CLE_MAJ`.
- **« Python embarqué introuvable »** au lancement de `piston.exe` : `PISTON_PYTHON` n'est pas réglé (boucle de
  développement) ou les ressources sont vides (refaire `construire.ps1`).
- **La modale de connexion à l'IA reste sur « Préparation… »** : regarder `logs\connexion.log` (les étapes de
  chaque tentative) et `wsl -l -v` (la distribution tourne-t-elle ?).

## Essayer l'enveloppe sans Windows

L'enveloppe tourne aussi sur Mac (sans la dictée, qui demande CMake), sur un dossier de données d'essai :

```bash
cd plateformes/windows/app
mkdir -p ressources/python ressources/racine
npx --yes @tauri-apps/cli@2 icon ../../../ressources/icone.png -o icons
cargo build --no-default-features
PISTON_PYTHON=$PWD/../../../.venv/bin/python PISTON_RACINE=<copie de la racine, config/ en mode local> \
  PISTON_DONNEES=/tmp/piston-essai PISTON_PORT=8791 ./target/debug/piston
```

## Essayer dans une VM Windows sur Mac

Une VM Windows 11 ARM (Parallels, VMware Fusion, UTM) suffit pour l'enveloppe, le superviseur, le coffre, les
notifications, la dictée et l'installateur. **WSL2 dans cette VM demande la virtualisation imbriquée** : puce
M3 ou plus récente, macOS 15 ou plus, et un hyperviseur qui la transmet à Windows. Sans elle, WSL2 ne démarre
pas : la machine virtuelle de Piston se teste alors sur un vrai PC ou une VM Windows dans le cloud avec
virtualisation imbriquée. La VM ARM teste la version arm64 ; la version x64 demande un PC x64.

## Publier

Une fois pour toutes (déjà fait pour le dépôt GitHub) :
- la clé des mises à jour : `npx @tauri-apps/cli signer generate -w ~/.config/piston/piston-maj.key`, **hors
  du dépôt** (`.gitignore` refuse `*.key`) ; la clé publique va dans la variable `PISTON_CLE_MAJ` (dépôt GitHub
  › Settings › Variables, et pour une construction locale), la clé privée et son mot de passe dans les secrets
  `TAURI_SIGNING_PRIVATE_KEY` et `TAURI_SIGNING_PRIVATE_KEY_PASSWORD`. La perdre, c'est ne plus pouvoir mettre
  à jour les installations existantes : à sauvegarder ;
- un certificat Authenticode (Azure Trusted Signing, ou un certificat OV) et sa commande dans la variable
  `PISTON_SIGNATURE` : sans signature, SmartScreen avertit à l'installation.

Pour chaque version :
1. Mettre la version dans `pyproject.toml` et renommer « Prochaine version » de `CHANGELOG.md` en
   `## X.Y.Z (date)` ; committer.
2. `git tag vX.Y.Z && git push origin vX.Y.Z` (ou Actions › publier-windows › Run workflow). Le flux
   `.github/workflows/publier-windows.yml` vérifie la version et le journal, passe les tests, construit avec
   `construire.ps1 -Publier` et range l'installateur, sa `.sig` et `latest.json` dans un **brouillon** de
   version GitHub.
3. Essayer l'installateur du brouillon (`RECETTE.md`), puis déposer dans
   `https://greyfold.ch/downloads/piston/windows/` l'installateur, puis `latest.json` en dernier (c'est lui
   qui annonce la version aux installations) ; publier le brouillon.

Sans GitHub : `plateformes\windows\construire.ps1 -Publier`, avec les mêmes variables, puis l'étape 3.

### Par le Microsoft Store

Le Store distribue un paquet MSIX qu'il signe lui-même : ni SmartScreen ni l'antivirus de Windows n'avertissent,
sans certificat à acheter. Le produit « Piston Emploi » (Store ID `9PH0G8W0TB5W`, compte développeur individuel,
éditeur affiché « Greyfold ») est dans Partner Center ; son identité est écrite dans `construire.ps1`.

- `plateformes\windows\construire.ps1 -Store` construit `dist\windows\Piston-<version>-<arch>.msix`
  (`store/AppxManifest.xml`), pour l'architecture de la machine (x64 ou arm64). La CI (`windows.yml`, tâche
  `store`, sur x64 et sur ARM64) le construit, le signe pour essai, l'installe et lance Piston par son alias : le
  tableau de bord doit répondre, les données être dans LocalState, et aucun runtime Visual C++ ne doit être pris
  au système. Artefacts `piston-windows-store-x64` et `piston-windows-store-arm64`.
- Une seule capacité restreinte, `runFullTrust`. Le Store a refusé `unvirtualizedResources` le 23.12.2026 (réservée
  à certains jeux) : Windows virtualise donc les écritures du paquet dans AppData et HKCU, et Piston fait sans.
  - **Données** dans le dossier du paquet, `%LOCALAPPDATA%\Packages\<famille du paquet>\LocalState\Recherche
    emploi` : un vrai dossier, que la VM WSL voit (`partage-vm`, disque de la distribution). Windows l'efface à la
    désinstallation. Au premier lancement, les données d'une installation sans le Store
    (`%LOCALAPPDATA%\Recherche emploi`) y sont **copiées** une fois, sauf le disque de la VM, qui reste où il est
    (la distribution garde son nom) ; l'ancien dossier n'est pas touché (`app/src/paquet.rs`, `migrer`).
  - **Ouvrir à la connexion** : la tâche de démarrage du manifeste (`PistonDemarrage`, éteinte au départ), que
    la personne voit aussi dans Paramètres › Applications › Démarrage (`app/src/ouverture.rs`).
  - **Réouverture après le redémarrage qui active WSL** : `RegisterApplicationRestart` (l'enveloppe s'inscrit au
    lancement, ni après un plantage ni après un blocage), et le redémarrage passe `EWX_RESTARTAPPS`. Effet de
    bord : si Piston est ouvert, Windows le rouvre aussi après un redémarrage de Windows Update.
- Dans le paquet, l'application ne cherche pas ses mises à jour (le Store s'en charge) ; ses notifications
  portent l'identité du paquet ; `piston://` et l'alias `piston-emploi.exe` sont déclarés par le manifeste.
- Pour chaque version : Partner Center › Piston Emploi › nouvelle soumission › Packages, déposer les deux paquets
  `Piston-<version>-x64.msix` et `Piston-<version>-arm64.msix` des artefacts (pas les copies `-essai`, signées
  pour essai), puis soumettre. La soumission ne se publie qu'au clic sur « Publish now » (options de
  soumission). La réponse aux questions de la certification, la description et les notes pour les testeurs
  sont dans `docs/store/`.
- Le téléchargement direct (installateur NSIS) reste possible ; le site peut renvoyer vers
  `https://apps.microsoft.com/detail/9PH0G8W0TB5W`.

## Désinstaller

Le guide pour la personne, version du Store et installateur : `docs/store/desinstaller.md`. En bref, pour
l'installateur : quitter Piston (la VM s'éteint), puis Paramètres › Applications › Piston › Désinstaller. Les
données restent dans `%LOCALAPPDATA%\Recherche emploi` ; pour tout effacer, données et VM comprises :

```powershell
wsl --unregister Piston-emploi
Remove-Item -Recurse "$env:LOCALAPPDATA\Recherche emploi"
```
