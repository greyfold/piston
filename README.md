# Piston — application de recherche d'emploi (Mac, Windows)

Une application autoportante, pour Mac et pour Windows (Linux ensuite), qui aide une personne, quelle qu'elle soit, à chercher un
emploi en Suisse : sourcing quotidien (Job-Room, jobup, jobs.ch, pages carrière, Indeed,
LinkedIn par Apify), registre local, pré-tri, note d'adéquation et dossiers de candidature
écrits avec l'IA de la personne (Claude, Codex, Antigravity ou Grok), suivi des relances.
Les preuves Job-Room (pour l'ORP) sont au choix, proposées à l'accueil avec l'objectif de postulations : dès
qu'une candidature est marquée envoyée, Job-Room s'ouvre sur sa page de connexion dans le navigateur intégré ;
la personne s'y connecte, puis l'application saisit la preuve en arrière-plan et l'invite à la contrôler. Les changements de chaque version sont dans `CHANGELOG.md`.

Tout tourne dans l'application. Elle embarque son Python, ses dépendances et son code ; le moteur
d'IA et Google Chrome tournent dans sa machine virtuelle (Lima sur Mac, une distribution WSL2 dédiée
sous Windows), jamais sur l'ordinateur lui-même. Ses données vivent dans un dossier réservé au compte :
`~/Library/Application Support/Recherche emploi` sur Mac, `%LOCALAPPDATA%\Recherche emploi` sous
Windows. Rien n'est installé à côté : pas d'agent launchd ni de tâche planifiée, pas de dossier de
projet, pas de coffre externe.

## Le dépôt : un monorepo

Un seul dépôt pour tous les systèmes. Le code commun est à la racine ; ce qui est propre à un système
est dans `plateformes/<os>/` et, côté Python, dans `src/jobsearch/hote/<os>.py` et
`src/jobsearch/vm/<hyperviseur>.py` seulement (`tests/test_plateformes.py` le vérifie).

| Où | Quoi |
|---|---|
| `src/jobsearch/` | Le commun : métier, base, sources, IA, tableau de bord, CLI, superviseur. |
| `src/jobsearch/hote/` | Ce qui touche l'ordinateur hôte, par système : dossier des données, verrous, coffre à clés, notifications, région, processus, courrier local (Outlook). |
| `src/jobsearch/superviseur.py` | Ce que l'enveloppe native lance : tableau de bord unique, échéances, VM, fermeture (lignes JSON). |
| `src/jobsearch/vm/` | La machine virtuelle : le commun, l'invité Ubuntu (`invite.py`), Lima (`lima.py`), WSL (`wsl.py`). |
| `plateformes/macos/` | L'enveloppe SwiftUI et `construire.sh` (signature, notarisation, Sparkle). |
| `plateformes/windows/` | L'enveloppe Tauri, `construire.ps1`, la recette de parité (`RECETTE.md`). |
| `plateformes/linux/` | À venir : Lima sur QEMU/KVM et l'enveloppe Tauri de Windows sont déjà prêts. |
| `ressources/` | L'icône maîtresse, d'où chaque système tire la sienne. |
| `.github/workflows/` | Tests sur Mac, Windows et Linux ; l'invité éprouvé en amd64 et arm64 ; l'installateur Windows. |

## Télécharger

Piston se télécharge gratuitement sur [greyfold.ch](https://greyfold.ch/product/piston/).

- **Mac** : Apple silicon (M1 ou plus récent) et macOS 14 ou plus.
- **Windows** : Windows 11 (x64 d'abord). Au premier lancement, Piston active WSL lui-même : la personne
  dit oui à Windows, puis le PC redémarre et Piston se rouvre ; voir `plateformes/windows/README.md`.
- **IA** : un abonnement de la personne à l'un des moteurs proposés (Claude Pro ou Max, ChatGPT,
  Google AI Pro ou Ultra, SuperGrok). Aucune clé API, aucun compte chez Greyfold.
- **Installer** : ouvrir l'image disque et glisser Piston dans Applications. Une version publiée est
  signée Developer ID et notarisée : macOS l'ouvre sans détour. (Jusqu'à la 0.3.1, l'application
  n'était pas notarisée ; macOS la bloquait une première fois, à autoriser dans Réglages Système ›
  Confidentialité et sécurité.)
- **Mises à jour** : Piston vérifie une fois par jour s'il existe une nouvelle version et propose de
  l'installer (Sparkle) ; voir « Mises à jour » plus bas.
- **Premier démarrage** : l'application crée sa machine virtuelle et y installe Ubuntu, Chrome,
  Node.js et les moteurs d'IA. Compter plusieurs minutes et quelques gigaoctets ; l'assistant
  d'accueil se remplit pendant ce temps.

## Architecture

Trois couches, chacune avec un rôle et des droits précis :

```
┌──────────────────────── Mac ─────────────────────────────────────────────┐
│  Piston.app (SwiftUI, plateformes/macos/app/)                                            │
│   fenêtre WebKit · barre des menus · dictée · minuteries                 │
│        │ lance                                                           │
│        ▼                                                                 │
│  Python embarqué : python -m jobsearch …                                 │
│   web        tableau de bord FastAPI, 127.0.0.1:8775, jeton exigé        │
│   echeances  toutes les 5 min : passage, alerte, rattrapage, lettres     │
│   vm …       crée, démarre, arrête la machine virtuelle (Lima)           │
│        │                                                                 │
│   données : jobsearch.db, profil.yaml, dossiers/, sauvegardes/, logs/    │
└────────┼─────────────────────────────────────────────────────────────────┘
         │ HTTP 127.0.0.1:8776 (jeton) · écran 127.0.0.1:8777 (mot de passe)
         │ un seul dossier partagé : partage-vm/  →  /donnees
┌────────▼──────── Machine virtuelle (Ubuntu, Virtualization.framework) ───┐
│  travailleur (jobsearch travailleur)                                     │
│   moteurs d'IA : Claude Code · Codex · Antigravity CLI · Grok Build      │
│   Google Chrome + chrome-devtools-mcp, derrière le filtre de mcp_vm.py   │
│   écran : TigerVNC, Openbox, noVNC                                       │
└──────────────────────────────────────────────────────────────────────────┘
```

### Les processus

L'enveloppe native (SwiftUI sur Mac, `plateformes/macos/app/Sources/RechercheEmploi/Etat.swift` ; Tauri
sous Windows, `plateformes/windows/app/src/`) ne contient aucune logique métier : elle ne lance qu'un
processus Python embarqué, le **superviseur** (`python -m jobsearch superviseur`, `superviseur.py`), avec
les variables `JOBSEARCH_HOME` (le code), `JOBSEARCH_DATA` (les données), `JOBSEARCH_PORT` (et
`JOBSEARCH_LIMACTL` sur Mac). Il lui parle par lignes JSON : ses événements (tableau de bord prêt, état,
étapes de la VM, arrêt, fin) sur sa sortie, les ordres du menu (passage, VM, quitter) sur son entrée. La
vue web reçoit le cookie du jeton par une adresse à usage unique (`/entree`). Le superviseur lance :

| Quand | Commande | Rôle |
|---|---|---|
| Ouverture | `jobsearch vm demarrer` | Crée ou rallume la VM ; ses lignes « étape : … » nourrissent `/demarrage`. |
| Ouverture | `jobsearch web --hote 127.0.0.1 --port 8775` | Le tableau de bord, montré dans la fenêtre. |
| Toutes les 30 s | lecture de `/api/etat` | Barre des menus ; relève des événements des tâches Chrome. |
| Toutes les 5 min | `jobsearch echeances` | Ce qui est dû : passage, alerte, rattrapage de l'IA, surveillance. |
| Fermeture | `jobsearch vm arreter` | Éteint la VM avant de quitter. |

Un seul tableau de bord par port : au lancement, le superviseur vérifie qui écoute sur 8775, adopte
celui de cette installation, remplace un ancien et refuse celui d'une autre. Un seul passage à la fois :
il tient un verrou (`hote.prendre` : `flock`, ou `msvcrt.locking` sous Windows) sur `passage.lock` ;
un passage resté « démarré » sans verrou est clos « interrompu ».

### La frontière Mac / VM

Le **Mac** garde tout ce qui est à la personne et tout ce qui écrit : la base, le profil, les
dossiers de candidature, les sauvegardes, le trousseau (clé Apify, mot de passe pour app d'iCloud), la lecture du courrier, le tableau de bord
et l'orchestration du passage. Une base SQLite ne se partage pas entre le Mac et la VM (les verrous
ne traversent pas le dossier partagé) : seul le Mac l'ouvre.

La **VM** exécute ce qui doit être isolé : les moteurs d'IA, Chrome et les sources qui passent par
eux (Indeed, pages carrière lues par l'IA). Elle ne voit que `partage-vm/` et répond au Mac par le
**travailleur** (`travailleur/serveur.py`), derrière un jeton partagé :

- `GET /etat` : version, empreinte du code installé, connexion de chaque moteur ;
- `POST /moteur` : une tâche du moteur ;
- `POST /sources/{nom}/tester|offres|detail` : une source confiée à la VM ;
- `POST /connecteurs/{nom}/tester`, courrier Gmail, connexion des moteurs ;
- `POST /chrome/rendre`, `/chrome/pdf` : rendu d'une page, impression d'un PDF ;
- `POST /preremplir` et les sessions Chrome de l'IA.

Côté Mac, `travailleur/client.py` donne à ces services la même interface que leur version locale :
`Distant` se comporte comme un moteur (`executer(tache, message)`), `SourceDistante` comme une
source (`tester`, `offres`, `detail`). L'évaluation, les dossiers et le passage ne savent pas où
tourne ce qu'ils appellent.

### Le chemin d'une tâche d'IA

1. Le module métier (`evaluation.py`, `dossier.py`, `parcours.py`…) construit une `Tache`
   (`moteur/__init__.py`) : consigne fixe, contexte, schéma JSON de la réponse, outils permis,
   modèle, effort, délai.
2. `moteur.ouvrir()` rend un moteur `Protege` : nom, adresse, téléphone, e-mail, date de naissance
   et numéro AVS deviennent des balises (`confidentialite.py`).
3. `Distant` envoie la tâche au travailleur (`POST /moteur`), qui lance la commande du fournisseur
   choisi sans tête (`moteur/fournisseurs.py`) ; la consigne passe par un fichier lisible du seul
   compte, la demande par l'entrée standard, pour que rien n'apparaisse dans la liste des processus.
4. La réponse revient au Mac, les balises reprennent leur valeur, Python valide la réponse contre
   son schéma et ses propres règles (une offre dont le lien n'est pas dans la page tombe, un accès
   « permis » sans conditions lues aussi), puis seulement écrit dans la base.

Le contexte (profil, parcours, méthode) est identique d'une annonce à l'autre : le moteur le garde
en cache pendant un passage.

### Le chemin d'une session Chrome

Une session (formulaire d'employeur, pré-remplissage sans IA) n'a ni la base ni le profil :

1. Le Mac prépare `partage-vm/taches/<id>/donnees.json` (valeurs du formulaire, chemins des
   documents) et copie le CV et la lettre dans `taches/<id>/documents/`.
2. Le travailleur lance la session dans le Chrome de la VM. Une session d'IA n'a que les deux
   serveurs MCP de l'application (`mcp_vm.py`) : un filtre devant chrome-devtools-mcp (ni exécution
   de script, ni réseau au-delà de la page) et les commandes de sa tâche (`session_vm.py`).
3. La session note ce qu'elle a fait dans `taches/<id>/evenements.jsonl`.
4. Le Mac relève ces lignes (`agent_claude.relever`, à chaque `/api/etat`), vérifie chacune et
   n'applique que ce qui est permis. Une page de confirmation vue par la session ne vaut jamais
   envoi : c'est la personne qui note l'envoi.

### Le passage du matin

`pipeline.py` enchaîne des étages indépendants ; chacun écrit sa ligne dans `run_etapes` dès
qu'il démarre, une panne est notée et les suivants tournent quand même :

`sauvegarde` → `test_routes` → `courrier` → `sourcing` → `details` → `ingestion` → `doublons` →
`pre_tri` → `originaux` → `evaluation` → `dossiers` → `echeances`

- **Courrier des employeurs**. Lors d'un passage complet, les connecteurs actifs lisent les réponses
  aux candidatures déjà marquées envoyées. Un accusé de réception ouvre **Suivi → Préparation**
  sans déplacer la relance. Une simple transmission par un portail ne suffit pas. Les notes de
  préparation restent dans le registre local, indépendamment de la fiche Markdown. Une invitation
  sans date reste à confirmer. Si le mail confirme explicitement un créneau unique avec date et
  heure, le rendez-vous devient l'échéance. Les messages ambigus restent à trancher sur Aujourd'hui.
- **Sourcing** : chaque source a la même interface (`sources/base.py`) et `sources/catalogue.py`
  construit la liste du passage ; celles que les réglages confient à la VM sont remplacées par leur
  double distant. Familles : routes publiques des plateformes (`jobroom.py`, `jobup.py` pour jobup
  et jobs.ch), pages carrière servies par un logiciel connu (`logiciels.py` : Workday, Greenhouse,
  Lever, SmartRecruiters, Recruitee, Personio), page quelconque lue par l'IA (`page_ia.py`),
  Indeed par le connecteur du compte Claude, LinkedIn par Apify, alertes e-mail (`alertes.py`).
- **Ingestion** (`ingest.py`) : une annonce vue ne revient jamais. Rapprochement par l'identifiant
  de la plateforme, puis par l'empreinte employeur + intitulé (`fingerprint.py`) ; `doublons.py`
  fusionne ensuite les doublons sûrs écrits autrement d'une plateforme à l'autre.
- **Sorties** : `runs/<date>-<n>/` garde ce que chaque passage a lu (`sourcing.json`), `logs/latest`
  le journal du dernier passage.

### Les données

Tout vit dans `~/Library/Application Support/Recherche emploi` (`config.DATA`, ou
`JOBSEARCH_DATA`), en 0700, fichiers en 0600 :

| Chemin | Contenu |
|---|---|
| `jobsearch.db` | Le registre SQLite, seule source de vérité (voir plus bas). |
| `profil.yaml` | Le profil : identité, recherche, critères, dossier, objectifs, moteur choisi. |
| `dossiers/` | Les dossiers de candidature (analyse, CV, lettre, fiche d'envoi ; Markdown et Word). |
| `entretiens/` | Une préparation d'entretien par annonce (rendez-vous en YAML, puis Markdown). |
| `sauvegardes/` | Les copies de la base faites au début de chaque passage. |
| `runs/`, `logs/` | Ce que chaque passage a lu, et les journaux. |
| `jeton` | Le jeton du tableau de bord. |
| `lima/`, `vm/` | La machine virtuelle (`LIMA_HOME`) et l'état de son démarrage (`vm/demarrage.json`). |
| `partage-vm/` | Le seul dossier que voit la VM : jeton du travailleur, mot de passe de l'écran, journaux, `taches/<id>/`. |

La base (`db.py` et les modules qui la complètent) tient : `annonces` et `ids_source` (le
registre), `journal` (en ajout seul), `actions` (les clics de la personne, appliqués dans la même
transaction par `actions.py`), `runs` et `run_etapes` (les passages, battement de cœur de la
surveillance), `evaluations`, `dossiers`, `parcours*` (la base d'expérience), `repertoire` (les
sources ajoutées), `courriers`, `doublons_verdicts`, `taches_claude`, `ce_qui_compte`,
`postes_proposes`, `veilles`, `meta`. Seul le code de `jobsearch` l'écrit.

### Configuration et profil

`config/` (`settings.yaml`, `criteres.yaml`, `sources.yaml`) donne les valeurs par défaut, neutres
pour tout le monde. `profil.yaml` ne garde que ce qui en diffère ; `config.reglages()` et
`config.criteres()` rendent la superposition des deux. Aucune valeur personnelle n'est dans le
code, `config/` ou les gabarits (`tests/test_echeances.py` le vérifie).

### Le tableau de bord

FastAPI et Jinja (`web/app.py`), pages rendues par le serveur ; un peu de JavaScript sans
bibliothèque (`web/static/*.js`) pour le tri, l'entretien et les champs. L'interface suit le design
system Nexus traduit dans `web/static/style.css` et `web/templates/_macros.html` ; les polices sont
servies par l'application. L'état de la VM et des moteurs, coûteux à lire, est gardé en mémoire et
relu en arrière-plan (`web/etat_distant.py`) : aucune page n'attend la VM.

## Construire et lancer

Windows : `plateformes\windows\construire.ps1` (voir `plateformes/windows/README.md`). Mac :

```bash
plateformes/macos/construire.sh --ouvrir
```

Le script construit `dist/Piston.app` :

- l'enveloppe SwiftUI (`plateformes/macos/app/`) : une fenêtre sur le tableau de bord, une icône dans la barre
  des menus (état du passage, annonces à trancher, connexion à l'IA, machine virtuelle) ;
- un Python autonome (python-build-standalone, installé par uv) dans `Contents/Resources/python`,
  avec les dépendances aux versions de `uv.lock` ;
- le code dans `Contents/Resources/racine` (`src/`, `config/`, `pyproject.toml`), trouvé par un
  `.pth` relatif : l'application peut être déplacée ;
- Lima 2.3.0 (`limactl` et l'agent de la VM seulement), somme de contrôle vérifiée, signé avec
  le droit `com.apple.security.virtualization`.

Sans option, la signature est locale : de quoi lancer l'application sur ce Mac. Rien à installer sur le Mac.

## Publier une version

```bash
plateformes/macos/construire.sh --publier
```

construit la même application, puis :

1. signe chaque binaire (Python, ses bibliothèques, `limactl`, Sparkle, l'application) avec le
   certificat « Developer ID Application » du trousseau (ou `PISTON_IDENTITE`), runtime renforcé et
   horodatage ; l'application reçoit le droit `com.apple.security.device.audio-input` (la dictée) ;
2. la fait notariser par Apple et agrafe le ticket ;
3. fait l'image disque `Piston-<version>.dmg` (l'application et un raccourci vers Applications), la
   signe, la fait notariser et l'agrafe ;
4. l'ajoute à `dist/versions/` et y réécrit `appcast.xml` avec `generate_appcast` de Sparkle : signature
   EdDSA de l'image, deltas depuis les versions précédentes, notes tirées de la section de
   `CHANGELOG.md` pour cette version ;
5. copie l'image en `dist/Piston.dmg`, le lien fixe de la page produit.

Puis, dans le dépôt du site (`~/Projets/greyfold`) :

```bash
npm run deploy:piston
```

envoie dans `https://greyfold.ch/downloads/piston/` (`ADRESSE_MAJ` du script ; pas `/piston/`, qui redirige vers
la page produit) les images, les deltas, `Piston.dmg`, et **`appcast.xml` en dernier**, puisque c'est lui qui
annonce la version aux applications installées ; vérifie les fichiers en ligne et met à jour
`src/data/releases.json`. Committer ce fichier et `npm run deploy` : le bouton « Download Piston » et la ligne de
version de la page produit suivent. Le déploiement du site ne touche jamais `/downloads/`.

Avant la première publication, une fois pour toutes :

- **Clé des mises à jour** : `plateformes/macos/app/.build/artifacts/sparkle/Sparkle/bin/generate_keys` crée la clé EdDSA
  dans le trousseau et affiche la clé publique, à poser dans `CLE_PUBLIQUE_MAJ` du script. La clé
  privée ne quitte pas le trousseau ; l'exporter (`generate_keys -x <fichier>`) et ranger ce fichier en lieu sûr : sans elle,
  plus aucune mise à jour n'atteint les installations existantes.
- **Notarisation** : `xcrun notarytool store-credentials piston-notarisation` (identifiant Apple, équipe,
  mot de passe pour application) range les identifiants dans le trousseau.
- **Garder `dist/versions/`** : les deltas se calculent depuis les images déjà publiées.

Chaque publication demande une version nouvelle dans `pyproject.toml` (elle devient `CFBundleVersion`,
que Sparkle compare) et sa section `## <version> — <date>` dans `CHANGELOG.md`.

## Mises à jour

Sparkle (`plateformes/macos/app/Sources/RechercheEmploi/MisesAJour.swift`) interroge `appcast.xml` une fois par jour et, si
une version plus récente existe, montre ses nouveautés et propose de l'installer. Il n'accepte qu'une image
signée par la clé de publication et une application de la même équipe Developer ID. L'installation quitte
Piston par le chemin habituel (la machine virtuelle s'éteint d'abord), remplace l'application et la
relance. Le menu Piston et celui de la barre des menus ont « Rechercher les mises à jour… » ; la barre des
menus permet de couper la vérification quotidienne.

Ce qui suit la nouvelle version sans rien faire :

- les données, hors du paquet, ne bougent pas ; la base ajoute ses colonnes au lancement (`db.py`) ;
- le code de la machine virtuelle est réinstallé dès que son empreinte diffère (`vm.empreinte_code`) ;
- un tableau de bord resté sur l'ancien code est arrêté et remplacé (`Etat.swift`).

Ce qui ne suit pas : la VM elle-même n'est jamais recréée. Un changement de `PROVISION_SYSTEME` (paquets,
Chrome) n'atteint pas une VM déjà créée ; seuls les moteurs manquants sont installés au démarrage.

L'application doit être dans Applications : lancée depuis Téléchargements ou depuis l'image disque, macOS
l'exécute d'un emplacement temporaire que Sparkle ne peut pas remplacer. Les personnes qui ont la 0.3.1
(sans Sparkle) téléchargent une fois la version suivante à la main.

## Désinstaller

Mettre `Piston.app` à la corbeille ne retire que l'application. Quitter Piston d'abord (elle éteint
sa machine virtuelle), puis, selon ce qu'on veut effacer :

```bash
rm -rf ~/Library/Application\ Support/Recherche\ emploi/lima   # la VM seule (plusieurs Go), recréée au lancement
rm -rf ~/Library/Caches/lima                                    # l'image Ubuntu en cache (si Lima ne sert à rien d'autre)
rm -rf ~/Library/Application\ Support/Recherche\ emploi        # tout, données comprises
```

## La machine virtuelle : le moteur d'IA et Chrome

`vm.py` crée la VM (Ubuntu, Virtualization.framework d'Apple) au premier démarrage, dans
`LIMA_HOME` = dossier des données, à part de tout autre Lima. Elle installe depuis leurs sources
officielles Python, uv, Claude Code, Google Chrome (arm64), Node.js 22 (somme vérifiée) et le
serveur MCP de Chrome (`chrome-devtools-mcp`, version figée), puis à chaque démarrage, s'ils
manquent, Codex, Antigravity CLI et Grok Build (versions figées, `moteur/fournisseurs.py`), plus un écran : TigerVNC, Openbox,
noVNC. Le **travailleur** (`travailleur/`) y répond sur 127.0.0.1:8776 (jeton) ; l'écran sur
127.0.0.1:8777 (mot de passe), montré par la page **Navigateur** de l'application.

La VM ne tourne que pendant que l'application est ouverte. Quitter l'éteint d'abord (`vm arreter`,
écran « Fermeture de l'application » ; un passage en cours est interrompu et reprend au lancement
suivant). À l'ouverture, `vm demarrer` la rallume ; dès sa première étape (lignes « étape : … »), la
fenêtre montre la page `/demarrage` : les étapes, une barre d'avancement et le temps qui reste
(`vm.avancement`, d'après `vm/demarrage.json` et la durée de chaque étape la dernière fois). La toute
première fois, cette page est aussi l'écran de bienvenue, avant l'assistant. « Continuer sans
attendre » ouvre l'application : la VM finit de démarrer en arrière-plan, un bandeau des pages suit
l'avancement, les échéances attendent la fin, et ce qui demande l'IA (tâches, connexion) répond que
la machine démarre encore (`vm.en_demarrage`, verrou de `vm demarrer`) au lieu d'échouer. Le code n'est réinstallé que s'il a changé : son empreinte (`vm.empreinte_code`) est
posée dans la VM à la fin de l'installation (`vm.code_installe`) et rendue par le travailleur dans
`/etat` ; le passage vérifie aussi avant de confier une source (`vm.assurer_a_jour`).

- **Ce que la VM voit** : le seul sous-dossier `partage-vm/` des données (jeton, mot de passe de
  l'écran, journaux du travailleur, et pour chaque tâche Chrome `taches/<id>/` : ce que le Mac lui
  confie). Ni la base, ni le profil, ni les sauvegardes, ni les dossiers de candidature.
- **L'IA** : toutes les tâches du moteur (masquées par `Protege` avant de partir), Indeed, Gmail.
- **Chrome** : les sessions de l'IA (formulaires, `agent_claude.py`) et le
  pré-remplissage sans IA (`navigateur.py`, `preremplir_vm.py`) utilisent le Chrome de la VM
  et son profil : la personne s'y connecte une fois aux sites, dans **Navigateur**. Quel que soit
  le moteur, une session n'a que les deux serveurs MCP de l'application (`mcp_vm.py`) : un filtre
  devant celui de Chrome (sans exécution de script ni réseau) et les commandes de la tâche ; ni
  terminal, ni fichiers. Elle lit ce que le Mac a préparé et note ses événements ; le Mac les relève (`agent_claude.relever`, à chaque `/api/etat`), les vérifie et les applique.
- Le rendu des pages en JavaScript et l'impression des PDF passent aussi par ce Chrome
  (`POST /chrome/rendre`, `/chrome/pdf`), dans un contexte isolé sans les cookies du profil.

**Preuves Job-Room** (option éteinte d'office, cochée à l'accueil ou dans Réglages › Job-Room ; elle demande un
objectif de postulations, et s'éteint s'il est retiré) : « Marquer envoyée » (`agent_claude.apres_envoi`) lance
la tâche `pre-jobroom` et mène à la page Navigateur ; Chrome occupé, elle attend en file. « Saisir dans
Job-Room » relance une saisie manquée. La tâche, sans IA (`navigateur.saisir_lot`, dans la VM par `preremplir_vm.py`). Elle ouvre Job-Room
dans le Chrome de la VM, clique son bouton « Connexion » et mène à la page **Navigateur**, où la personne se
connecte elle-même (eIAM, AGOV : 20 minutes au plus ; le mot de passe ne passe jamais par l'application). La
suite tourne en arrière-plan, pour chaque preuve en attente : anti-doublon sur la liste « Recherches d'emploi »
(même employeur et même poste), remplissage, un seul clic sur « Sauvegarder », puis la ligne doit apparaître une
seule fois dans la liste (sinon tout s'arrête). Une preuve incomplète ou refusée par Job-Room n'est pas
sauvegardée : elle reste à saisir par la personne, la suivante est tentée. La VM note `jobroom_connecte`,
`jobroom_fait`, `jobroom_doublon` et `jobroom_a_completer` ; le Mac les vérifie (annonces confiées à la tâche
seulement) avant de toucher la base, garde ce qui a été tapé (`extra.jobroom_controle`) et, à la fin, envoie un
seul message qui ouvre Réglages › Job-Room : la liste à contrôler, avec le détail de chaque preuve saisie, où la
personne compare avec Job-Room et clique « C'est bon ». L'envoi du formulaire du mois à l'ORP reste à la personne.

« Se connecter » (page IA) lance la connexion du moteur dans la VM (`claude auth login`,
`codex login --device-auth`, Antigravity, `grok login --device-code`) : les identifiants y restent.
Codex, Antigravity et Grok ont chacun leur dossier personnel dans la VM (`~/moteurs/<id>`).

Session expirée : `auth status` ne lit que les identifiants enregistrés, et dit « connecté » même quand le
fournisseur refuse la session (jeton expiré ou révoqué). Le moteur le dit à l'appel suivant (« not logged in »,
« OAuth token has expired »…) : `moteur.SessionExpiree` traverse le travailleur, et le Mac le note
(`reconnexion.py`, `reconnexion.json` du dossier de données). L'IA passe alors en « session expirée » : une
notification la première fois, un bandeau sur chaque page et la modale de connexion, ouverte d'elle-même une
fois par expiration, qui mène à la page du fournisseur dans le navigateur. La marque s'en va à la reconnexion,
à la déconnexion, ou dès qu'un appel au moteur réussit de nouveau.

## Ce que fait l'application

- **Accueil** : un assistant pour une personne qui part de zéro (identité, recherche, pré-tri,
  critères, dossier, objectifs). Rien de personnel n'est livré : `config/` est neutre, tout vient
  du profil (`profil.yaml` dans le dossier de données), qui prime sur `config/`.
- **Ton parcours** : import du CV, puis un entretien avec l'IA poste après poste ; la base
  d'expérience qui en sort est ce que l'IA reçoit pour noter les annonces et écrire les dossiers.
- **Passage du matin** : sauvegarde, test des routes, sourcing, lecture des annonces nouvelles,
  ingestion sans doublon, fusion des doublons, pré-tri, note et pré-sélection par l'IA, échéances.
  Une étape en panne n'arrête pas les suivantes.
- **Pré-tri en trois passes** : les passes 0 et 1 sont des règles (`prefilter.py`, `config/criteres.yaml`,
  postes et exclusions du profil) ; l'intitulé doit porter un mot du métier des postes visés, pas
  seulement un mot de fonction (« chef », « responsable », « manager »). La passe 2 est l'IA
  (`evaluation.py`) : en notant chaque annonce à trancher, elle dit si le métier est dans, à la limite
  ou hors des postes visés ; « hors » écarte l'annonce en « limite », visible et réversible dans
  « Écartées limites ». Le doute profite à l'annonce.
- **Oui, peut-être, non** (`evaluation.avis`) : l'avis sur une annonce se calcule sur la moyenne de la
  note globale et de l'adéquation du profil : oui dès 50 % ; peut-être un peu en dessous, ou quand les
  deux chiffres divergent (le profil couvre, la note est basse, ou l'inverse) ; non sinon. L'IA donne les
  raisons pour, contre, et ce qui doit faire trancher. Une annonce nouvelle dont l'avis est non n'est plus
  proposée : elle reste dans Offres (filtre « Non »), d'où elle se remet à trancher d'un clic. Les
  statuts A, B, C se lisent oui, peut-être, non ; les boutons du tri sont Oui, Peut-être, Non. Si l'IA n'a pas répondu pendant le passage, le
  bilan le dit et `echeances.py` rattrape les annonces sans note dès qu'elle répond.
- **Adéquation par catégorie** (`adequation.py`) : dans la même tâche que la note, l'IA analyse
  l'adéquation au poste en compétences, expérience, formation et langues : une note sur 100 par
  catégorie, les atouts du profil et les écarts, chaque exigence rangée dans sa catégorie. Une
  catégorie où l'annonce n'exige rien n'a pas de note. La page de l'annonce le montre ; le dossier
  de candidature le reçoit avec l'évaluation.
- **Examen d'une source** (page Sources, ou `jobsearch source examiner <id>`) : l'IA lit sur le web
  les conditions générales et le robots.txt de la source, et cherche une API publique, un serveur MCP
  ou des alertes e-mail. Elle conseille un accès, que Python vérifie (`sources/examen.py`) : sans
  conditions lues, rien n'est « permis ». L'examen ne branche rien ; la personne décide.
- **Planification** : l'application appelle `jobsearch echeances` toutes les cinq minutes
  (`src/jobsearch/echeances.py`) : le passage part une fois par jour dès l'heure du réglage
  `passage.heure` (Mac en veille ou application fermée : au réveil ou à l'ouverture), l'alerte du
  matin une fois le passage terminé, la surveillance au plus une fois par heure. « Ouvrir à la
  connexion » (barre des menus) lance l'application avec la session.
- **Dictée** des entretiens : reconnaissance vocale d'Apple sur l'appareil ; la voix ne quitte
  pas le Mac.

## Le moteur IA : Claude, Codex, Antigravity ou Grok

Tout ce qui demande l'IA passe par la commande de code du fournisseur choisi, dans la VM,
connectée au compte de la personne (son abonnement, aucune clé API) : Claude Code (Claude Pro ou
Max), Codex (ChatGPT), Antigravity CLI (Google AI Pro ou Ultra) ou Grok Build (SuperGrok) ;
`src/jobsearch/moteur/`. Un seul est connecté à la fois ; le dernier connecté devient celui de
l'application (profil : `ia.fournisseur`). Gmail et Indeed sont des connecteurs du compte Claude :
ils ne servent qu'avec Claude. Indeed est une source : il s'active et se teste sur sa page de
source (`/sources/indeed`), pas sur la page Connecteurs. LinkedIn passe par l'API Apify : le jeton
(trousseau du Mac), l'activation et le plafond par recherche se règlent sur `/sources/linkedin`,
qui lit le compte Apify (offre, crédit du mois, coût des dernières recherches) pour proposer ce
plafond (`linkedin.compte`, `linkedin.conseil`). Une `Tache` fixe la consigne,
le contexte, le schéma de la réponse, les outils permis et le délai ; Python valide la réponse
avant d'écrire quoi que ce soit.

**Confidentialité** : nom, adresse, téléphone, e-mail, date de naissance, numéro AVS sont
remplacés par des balises avant chaque tâche (`confidentialite.py`) et rétablis sur le Mac.

Exception, que la personne déclenche : pour remplir un formulaire, la
session de l'IA reçoit les vraies coordonnées (elle doit les taper). Le pré-remplissage sans IA
les saisit sans l'IA.

**Sécurité des données** : dossier des données en 0700 et fichiers créés en 0600 (`umask` posé à
l'import du paquet) ; tableau de bord sur 127.0.0.1, qui exige son jeton pour toute
requête, même locale ; l'application le pose elle-même dans sa fenêtre (`web/auth.py`) ;
l'écran de la VM ne s'ouvre que depuis le Mac. Une clé (Apify) ne vit que dans le trousseau, jamais
dans un fichier, un journal ou une ligne de commande (`cles.py`).

## Ce que l'application ne fait pas

Elle n'envoie rien, ne soumet aucun formulaire, n'utilise aucun compte LinkedIn personnel et ne
supprime rien. Les notes d'adéquation et les dossiers sont des aides : la personne tranche, relit
et envoie.

## Développer

```bash
uv sync
uv run pytest                    # -m live : les vrais sites ; -m navigateur : Chrome
uv run jobsearch web             # tableau de bord sur http://localhost:8775, données dans data/
uv run jobsearch jeton           # le jeton à coller une fois sur /connexion
```

Dans le dépôt, les données vont dans `data/` (hors git). Les tests tournent sur une installation
d'exemple (`tests/fixtures/config`, valeurs fictives), jamais sur `config/` ni sur `data/`.

| Où | Quoi |
|---|---|
| `plateformes/macos/` | L'enveloppe SwiftUI (`Etat.swift` : Python embarqué, tableau de bord, échéances). |
| `plateformes/macos/construire.sh` | Construit l'application autoportante. |
| `config/` | Valeurs par défaut, neutres (vérifié par `tests/test_echeances.py`). |
| `src/jobsearch/echeances.py` | Ce qui est dû maintenant : passage, alerte, surveillance, date des lettres. |
| `src/jobsearch/cli.py` | La commande `jobsearch` : tout ce que l'enveloppe et le développement lancent. |
| `src/jobsearch/pipeline.py` | Le passage du matin, étage par étage. |
| `src/jobsearch/db.py`, `actions.py` | Le registre SQLite et les décisions de la personne. |
| `src/jobsearch/ingest.py`, `fingerprint.py`, `doublons.py` | Ingestion sans doublon, empreinte, fusion des doublons. |
| `src/jobsearch/prefilter.py` | Les passes 0 et 1 du pré-tri (règles de `config/criteres.yaml`). |
| `src/jobsearch/confidentialite.py` | Le masque des coordonnées avant chaque tâche d'IA. |
| `src/jobsearch/dossier.py`, `lettre.py`, `modeles/` | Le dossier de candidature, la date de la lettre, les modèles Word et la méthode. |
| `src/jobsearch/courrier.py`, `icloud.py`, `gmail.py` | Les réponses des employeurs (iCloud Mail par IMAP, Outlook, Gmail), en lecture seule. |
| `src/jobsearch/followups.py`, `matin.py` | Relances, rythme, alerte du matin. |
| `src/jobsearch/moteur/` | Le moteur IA : Claude Code, Codex, Antigravity CLI, Grok Build (`fournisseurs.py`). |
| `src/jobsearch/mcp_vm.py` | Les deux serveurs MCP des sessions Chrome, dans la VM. |
| `src/jobsearch/sources/` | Les sources ; `catalogue.py` construit la liste du passage. |
| `src/jobsearch/evaluation.py`, `adequation.py` | La note d'adéquation et son analyse par catégorie. |
| `src/jobsearch/profil.py` | Le profil, qui prime sur `config/`. |
| `src/jobsearch/parcours.py` | La base d'expérience et ses entretiens. |
| `src/jobsearch/vm/`, `travailleur/` | La machine virtuelle (Lima sur Mac, WSL sous Windows), son écran et son travailleur. |
| `src/jobsearch/hote/`, `superviseur.py` | Ce qui dépend du système hôte ; ce que l'enveloppe native lance. |
| `src/jobsearch/agent_claude.py`, `session_vm.py`, `preremplir_vm.py` | Les tâches dans le Chrome de la VM et leur relève. |
| `src/jobsearch/web/` | Le tableau de bord (FastAPI, Jinja). |

### Les branches : git flow

Le dépôt suit git flow, avec [git-flow-next](https://git-flow.sh/) (`brew install git-flow-next`).
La configuration est dans `.gitflow`, versionné : sur un nouveau poste ou un nouveau clone,
`git flow init --shared` la recopie dans `.git/config`.

| Branche | Rôle |
|---|---|
| `main` | Ce qui est publié, et rien d'autre. Chaque fusion y porte un tag `vX.Y.Z`. |
| `develop` | L'intégration ; branche par défaut sur GitHub, cible des PR. |
| `feature/<sujet>`, `bugfix/<sujet>` | Le travail, parti de `develop`, refusionné dans `develop`. |
| `version-X.Y.Z` | La préparation d'une publication, partie de `develop` (numéro publié). |
| `hotfix/X.Y.Z` | Une correction urgente de la version publiée, partie de `main`. |

```bash
git flow feature start <sujet>      # feature/<sujet> depuis develop
git flow feature update             # reprendre les nouveautés de develop
git flow feature finish             # fusion dans develop, branche supprimée

git flow release start 0.8.0        # version-0.8.0 depuis develop : numéro dans pyproject.toml, CHANGELOG.md
git flow release finish 0.8.0       # fusion dans main, tag v0.8.0, retour dans develop, branche supprimée
git push origin main develop v0.8.0 # le tag déclenche publier-windows.yml

git flow hotfix start 0.8.1         # hotfix/0.8.1 depuis main ; finish : main, tag, develop
```

Pour garder l'environnement propre : une branche par sujet, supprimée dès qu'elle est fusionnée
(`finish` le fait) ; un worktree (`git worktree add ../ai-job-search-app-<sujet> feature/<sujet>`)
retiré avec sa branche (`git worktree remove`) ; `git fetch --prune` pour oublier les branches
distantes disparues.


## Licence

Piston est publié sous la licence [PolyForm Noncommercial 1.0.0](LICENSE.md) : gratuit pour un usage personnel et non commercial, interdit pour un usage commercial sans accord écrit.

- **Permis** : l'usage personnel (chercher un emploi pour soi, étudier, tester, bricoler) et l'usage par une association, une école, un organisme public ou de recherche. Lire le code, le modifier et le partager est permis dans ces mêmes cadres, en gardant la licence et la ligne « Required Notice » qui l'ouvre.
- **Interdit sans accord** : tout usage commercial, par exemple revendre l'application ou une version modifiée, l'intégrer à un produit ou un service payant, ou s'en servir dans une activité commerciale (agence de placement ou de recrutement, conseil en carrière, service rendu à des clients).
- **Usage commercial** : écrire à Greyfold par [greyfold.ch](https://greyfold.ch).

Le logiciel est fourni tel quel, sans garantie.

> **License (English):** free for personal and non-commercial use under the [PolyForm Noncommercial License 1.0.0](LICENSE.md). Commercial use is not allowed without written permission; contact Greyfold via [greyfold.ch](https://greyfold.ch).

© 2026 Jeremy Matter, Greyfold.
