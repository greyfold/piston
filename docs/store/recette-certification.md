# Recette avant de soumettre au Microsoft Store

À dérouler sur les paquets des artefacts de la CI (`piston-windows-store-x64`, `piston-windows-store-arm64`) :
installer la copie `-essai.msix` après avoir importé `Piston-essai.cer` dans « Personnes autorisées » de
l'ordinateur local (comme la CI), et soumettre la copie sans `-essai`. Chaque case cochée dit sur quelle machine
elle a été vue. Ce que la CI vérifie déjà est marqué **[CI]** : à refaire à la main seulement sur une machine
différente du runner.

## 1. PC Windows 11 neuf, sans le Visual C++ Redistributable

Une VM Windows 11 tout juste installée convient (Hyper-V, Parallels ou VMware, avec la virtualisation imbriquée
pour la partie WSL), avant toute autre installation.

- [ ] Vérifier que le Redistributable manque : Paramètres › Applications, aucune ligne « Microsoft Visual C++
      2015-2022 Redistributable », et `Test-Path C:\Windows\System32\msvcp140.dll` répond `False`.
- [ ] Installer le paquet d'essai, lancer **Piston Emploi** depuis le menu Démarrer : aucune fenêtre « MSVCP140.dll
      was not found » ni « VCRUNTIME140.dll ». L'écran de démarrage s'affiche.
- [ ] **[CI]** `piston.exe` ne charge aucune DLL du runtime Visual C++, et Python seulement celle du paquet.
      Contrôle manuel : `(Get-Process piston).Modules | ? ModuleName -match 'msvcp|vcruntime'` ne rend rien.
- [ ] Dire une phrase avec la dictée (le modèle se télécharge la première fois) : le texte apparaît.
      La dictée est la partie qui demandait MSVCP140.
- [ ] Même chose sur un PC ou une VM **ARM64** (Windows 11 ARM) avec le paquet `-arm64`. Ce paquet sort sans la
      dictée : le bouton du micro n'apparaît pas dans les entretiens (attendu, voir `README` de Windows).
- [ ] Sur un PC Windows 10 au processeur antérieur à 2013 (sans AVX2), si on en a un : la dictée dit « la dictée
      demande un processeur plus récent que celui de ce PC », et l'application ne plante pas.

## 2. Windows 10 (22H2, build 19045)

Le manifeste accepte Windows 10 2004 (19041) et plus.

- [ ] Installation et premier lancement.
- [ ] WebView2 présent ? Sinon, noter l'erreur affichée. Le paquet ne l'installe pas ; il faudrait peut-être
      monter la version minimale.
- [ ] « Préparer ton PC » : `wsl --install --no-distribution` aboutit-il avec le WSL de cette version de Windows ?
- [ ] Données dans `%LOCALAPPDATA%\Packages\Greyfold.PistonEmploi_…\LocalState\Recherche emploi`, la VM
      démarre (le service WSL voit le dossier).
- Si l'un de ces points échoue : monter `MinVersion` dans `store/AppxManifest.xml` à une version de Windows 11
  (10.0.22000.0), plutôt que de laisser le Store le proposer à des PC où il ne marche pas.

## 3. Premier lancement

- [ ] **[CI]** Les données sont dans LocalState ; aucun dossier `%LOCALAPPDATA%\Recherche emploi` n'est créé.
- [ ] L'accueil se déroule, le tableau de bord s'ouvre, l'icône est dans la zone de notification.
- [ ] Une notification de Piston, cliquée, ramène la fenêtre à la bonne page (lien `piston://`).
- [ ] Ouvrir une lettre ou un CV d'un dossier depuis Piston : Word (ou l'application choisie) l'ouvre. C'est la
      preuve qu'une application hors du paquet voit les fichiers de LocalState.

## 4. Ouvrir à la connexion

- [ ] Menu de l'icône › « Ouvrir à la connexion » : la coche s'allume, sans fenêtre de Windows.
- [ ] Paramètres › Applications › Démarrage : « Piston Emploi » y est, activé.
- [ ] Fermer la session et la rouvrir : Piston démarre avec **l'icône seule**, sans fenêtre. Si la fenêtre
      s'ouvre, l'argument `--cache` n'est pas passé : le noter, l'enveloppe se rabat sur le mode de lancement
      `StartupTask`.
- [ ] Couper Piston dans Paramètres › Applications › Démarrage, puis cliquer la coche dans Piston : le message
      dit de le rallumer dans les Paramètres ; la coche reste éteinte.
- [ ] Recliquer la coche après l'avoir rallumé dans les Paramètres : elle s'éteint, la tâche aussi.

## 5. Accord pour activer WSL

Sur un PC où WSL n'est pas activé (`wsl --status` répond qu'il ne l'est pas).

**Accord refusé**
- [ ] L'écran de démarrage dit qu'il s'agit d'un réglage de Windows pour tout le PC, qui demande les droits
      d'administrateur et un redémarrage, **avant** le bouton.
- [ ] « Préparer ton PC » : la demande de Windows (contrôle de compte d'utilisateur) nomme « Sous-système
      Windows pour Linux », éditeur Microsoft. Répondre **Non**.
- [ ] L'écran dit « Tu as répondu Non… Rien n'a changé ». `wsl --status` : toujours rien. Aucun redémarrage.

**Accord donné**
- [ ] Recommencer, répondre **Oui** : aucun terminal noir ; après quelques minutes, « Redémarrer maintenant ».
- [ ] Laisser un document non enregistré ouvert dans le Bloc-notes, cliquer « Redémarrer maintenant » : Windows
      demande quoi faire du document (rien n'est fermé de force).
- [ ] Après le redémarrage et la connexion : **Piston se rouvre seul**, icône seule (RegisterApplicationRestart).
      Sinon, le noter : le texte de l'écran dit déjà de le rouvrir soi-même. Piston doit avoir été ouvert depuis
      plus de 60 secondes avant le redémarrage, condition de Windows.
- [ ] Rouvert, Piston télécharge Ubuntu et prépare sa machine ; la machine démarre.

**Ce que voit la VM** (après le démarrage, dans Terminal ; `wsl -d Piston-emploi` ouvre une session au nom du
compte `piston`)
- [ ] `ls /mnt` : ni `c` ni `wslg`. `mountpoint /mnt/wslg` : « is not a mountpoint ».
- [ ] `cmd.exe /c ver` : refusé (interopérabilité coupée). `sudo true` : refusé.
- [ ] `curl -m 5 http://$(ip route show default | awk '{print $3}'):445` : refus immédiat (« No route to host »).
      `curl -sI https://github.com` : répond. **[CI]** sur le runner WSL2 (`travailleur-wsl.yml`).
- [ ] Une autre distribution WSL de la personne, si elle en a une, fonctionne toujours, WSLg compris (fenêtre
      d'une application Linux). Le masquage de WSLg ne doit toucher que la distribution de Piston.

## 6. Mise à jour depuis la version précédente

**Depuis l'installateur téléchargé (greyfold.ch), avec une recherche en cours**
- [ ] Noter le nombre d'offres et de candidatures dans la version téléchargée, puis la quitter.
- [ ] Installer le paquet du Store, le lancer : les offres, candidatures, profil et dossiers sont là ; un
      fichier `copie-depuis-l-installation-precedente.txt` est dans les données du paquet.
- [ ] La machine virtuelle démarre sans être réinstallée (même distribution `Piston-emploi`) ; l'IA reste
      connectée.
- [ ] `%LOCALAPPDATA%\Recherche emploi` est intact.
- [ ] Relancer le Store : pas de nouvelle copie (une seule fois).

**Depuis un paquet d'essai précédent (0.7.4, avec `unvirtualizedResources`)**
- [ ] Mettre à jour par-dessus : les données de `%LOCALAPPDATA%\Recherche emploi` sont copiées comme ci-dessus.
- [ ] Une ancienne valeur `HKCU\…\Run` « Piston » écrite par ce paquet reste dans le registre : la retirer à la
      main (`reg delete HKCU\Software\Microsoft\Windows\CurrentVersion\Run /v Piston /f`) si Piston n'est plus
      installé autrement, sinon il s'ouvrirait deux fois.

**Mise à jour du Store sur le Store** (soumission suivante)
- [ ] Les données restent : LocalState est gardé par Windows d'une version à l'autre.

## 7. Désinstallation

Suivre `desinstaller.md` à la lettre, puis vérifier :
- [ ] Le dossier `%LOCALAPPDATA%\Packages\Greyfold.PistonEmploi_…` a disparu.
- [ ] Paramètres › Applications › Démarrage : plus de Piston.
- [ ] Avant `wsl --unregister` : `wsl -l` montre encore `Piston-emploi` ; après : plus rien.
- [ ] Gestionnaire d'identification : plus de `jobsearch-apify` ni `jobsearch-icloud`.
- [ ] Redémarrer : Piston ne se rouvre pas.

## 8. Kit de certification des applications Windows

- [ ] **[CI]** x64 : résultat global « PASS » ; seul le test facultatif « Blocked executables » peut échouer
      (chaînes `cmd`, `bash` dans les bibliothèques). Le rapport est `certification.xml` dans l'artefact.
- [ ] À la main, sur un PC Windows 11 avec le SDK : `appcert.exe test -appxpackagepath <paquet>.msix
      -reportoutputpath rapport.xml`, pour le paquet x64 **et** le paquet ARM64 (sur une machine ARM64).

## 9. Partner Center (rien n'est soumis par l'équipe de développement)

- [ ] Les deux paquets `Piston-<version>-x64.msix` et `-arm64.msix` déposés (pas les `-essai`).
- [ ] Début de la description en FR, EN et DE : `description.md`.
- [ ] Notes pour la certification et justification de `runFullTrust` : `certification-response.md`, partie 1.
- [ ] URL de la règle de confidentialité (https://greyfold.ch/product/piston/privacy/, FR : `/fr/product/piston/privacy/`), questionnaire IA
  générative, classification IARC.
