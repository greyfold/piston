# Piston web (en construction)

Piston dans le navigateur, sans rien installer : chaque personne crée un compte (un pseudonyme),
met sa propre clé d'IA (Claude, ChatGPT, Gemini, Grok) et retrouve ses données sur tous ses
appareils. Aucun abonnement à la plateforme : l'IA est payée par chaque personne, directement chez
son fournisseur.

Hébergement visé : PHP 8.2 ou plus et MariaDB 10.6 ou plus, sur un mutualisé (Apache), sans Composer
ni dépendance.

## Architecture

```
Navigateur de la personne                          Hébergement PHP + MariaDB
 ├─ mot de passe ─► dérivation (sel, itérations)    ├─ comptes : pseudonyme, empreinte de la clé d'accès
 │    ├─ clé d'accès  ───────────────────────────►  │            (Argon2id), clé du coffre chiffrée
 │    └─ clé du coffre (ne sort jamais)             ├─ coffres : un bloc chiffré par compte, versionné
 ├─ coffre déchiffré en mémoire : profil, CV,       └─ relais : lit Job-Room, jobup, jobs.ch, pages
 │   annonces, dossiers, clés d'IA                        carrière connues pour le navigateur (CORS)
 └─ IA appelée directement, avec SA clé
```

Le serveur ne peut lire ni le mot de passe, ni le coffre, ni les clés d'IA : il n'a que des blocs
chiffrés dans le navigateur. Une fuite de la base ne livre rien d'exploitable, hors mot de passe faible
(d'où une longueur minimale imposée par l'application).

### Le protocole (`public/js/crypto.js`, `public/js/coffre.js`)

1. **Création** : le navigateur tire un sel, dérive du mot de passe (`derivation` : PBKDF2-SHA256
   600 000 itérations par défaut, WebCrypto natif) une clé maîtresse, puis par HKDF une **clé d'accès**
   (envoyée) et une **clé de chiffrement** (gardée). Il tire la clé du coffre (AES-GCM 256), la chiffre
   avec la clé de chiffrement (`cle_mdp`), tire une **clé de récupération** affichée une seule fois, et
   en dérive de même `acces_recup` et `cle_recup`.
2. **Connexion** : `POST /api/derivation` rend les paramètres (un leurre crédible et stable pour un
   pseudonyme inconnu), le navigateur recalcule la clé d'accès, `POST /api/session` rend `cle_mdp`.
3. **Mot de passe oublié** : la clé de récupération ouvre une session de 15 minutes qui ne sert qu'à
   choisir un nouveau mot de passe. Sans elle, les données sont perdues : personne ne peut les
   déchiffrer, c'est voulu.

### L'interface (`public/index.html`, `public/js/`)

Une seule page : les cartes du compte, puis, coffre ouvert, le menu latéral et les vues choisies par
l'adresse (`#/`, `#/reglages`, `#/recherche/<étape>`, `#/cles-ia`, `#/compte`), dessinées par `vues.js`
avec les composants Nexus de l'app de bureau (mêmes classes, même structure que ses gabarits). Les champs
pilotés (téléphone, listes déroulantes, lignes répétables) sont ceux de `champs.js`, servi lui aussi sous
`/nexus/` et appelé sur chaque formulaire dessiné (`window.PistonChamps.preparer`).

- **Ma recherche** (`profil.js`) : les étapes et champs de `src/jobsearch/profil.py`, exportés dans
  `public/js/definitions.js` par `outils/exporter_profil.py` (avec les icônes Lucide de `_macros.html`).
  Mêmes clés, mêmes formes, mêmes contrôles que `profil.enregistrer` : un profil passe de la version web à
  l'app de bureau tel quel. Le profil est rangé chiffré dans le coffre, sous `profil`. Sans le pré-tri
  (avec les annonces), ni la nationalité et la date de naissance (elles ne servent qu'au pré-remplissage
  des formulaires par Chrome). Aucun montant de salaire n'est gardé dans les textes libres.
- **Clés d'IA** (`ia.js`) : une clé par fournisseur (Claude, ChatGPT, Gemini, Grok), testée par le
  navigateur directement chez le fournisseur (liste des modèles, gratuite ; la CSP n'autorise que ces
  adresses), puis rangée chiffrée sous `cles_ia` ; seule sa fin s'affiche. Le serveur de Piston ne la
  voit jamais. Le test garde aussi la liste des modèles du fournisseur et en choisit un (le plus capable ;
  la personne peut en prendre un autre) : rien n'est figé ici qui vieillirait avec leurs sorties.
- **Le moteur** (`moteur.js`, comme `moteur.Protege`) : le seul passage vers l'IA. Chaque tâche part
  avec la clé de la personne, depuis son navigateur, chez son fournisseur (`ia.appeler` : Messages
  d'Anthropic, Chat Completions d'OpenAI et de xAI, generateContent de Gemini), réponse JSON imposée par
  un schéma. Avant l'envoi, les coordonnées sont remplacées par des balises (`masque.js`, portage de
  `confidentialite.py`) ; elles reprennent leur valeur au retour. Les jetons de chaque appel sont notés
  dans le coffre (Réglages › Consommation de l'IA).
- **Ton parcours** (`parcours.js`, portage de `parcours.py`) : import du CV (PDF lu par pdf.js, Word
  ouvert dans le navigateur, ou texte collé : `lecture.js` ; le CV ne passe pas par le serveur), puis
  entretien, une question à la fois. Chaque élément porte la citation exacte dont il vient, vérifiée
  ici ; un chiffre absent du texte de la personne fait écarter l'élément. L'import complète aussi la
  formation, les certifications, les langues et le niveau visé de « Ma recherche ». Rangé chiffré sous
  `parcours` ; export et import d'un fichier JSON.
- **Offres** (`annonces.js`, portage de `sources/jobroom.py`, `sources/jobup.py`, `fingerprint.py`, `ingest.py`
  et `prefilter.py` ; écrans dans `vues_annonces.js`) : « Chercher des annonces » interroge Job-Room, jobup.ch
  et jobs.ch pour chaque intitulé visé, dans les cantons choisis, par le relais du serveur (une requête toutes
  les 0,8 s au plus), lit le texte complet des annonces qui passent le pré-tri, les range sans doublon (même
  empreinte employeur + intitulé que l'app de bureau) et applique le pré-tri de `config/criteres.yaml`, réglé
  par l'étape « Pré-tri » de Ma recherche. Puis oui, peut-être, non, candidature envoyée, avec les raisons et
  une note ; ajout à la main d'une annonce vue ailleurs. Rangé chiffré sous `annonces` (au plus 2000 ; le
  texte d'une annonce écartée n'est pas gardé). Les règles et les listes de mots sont exportées avec le
  profil dans `definitions.js`.
- **Note d'une annonce** (`evaluation.js`, portage d'`evaluation.py` et d'`adequation.py`) : même consigne, même
  schéma, même avis calculé (oui, peut-être, non), analyse par catégorie, alertes citées mot pour mot ; une
  annonce à trancher hors de la recherche ou notée non passe dans les non (passe 2, « limite »). Sans
  l'estimation de salaire du bureau. « Évaluer avec l'IA » dans Offres note toutes les annonces à trancher,
  « Évaluer » sur la page d'une annonce la note seule.
- **Dossier de candidature** (`dossier.js`, `word.js`) : analyse, CV adapté et lettre, écrits avec les consignes
  de `dossier.py` (règles, accords, règles de Harvard, méthode « Candidature ciblée »), exportées dans
  `definitions.js`. Le Word est fabriqué dans le navigateur à partir des modèles du bureau
  (`public/modeles/CV.docx`, `Lettre.docx`, copiés de `src/jobsearch/modeles/`). Sans la fiche d'envoi
  (formulaire rempli par Chrome, prétentions) ni les contrôles automatiques du bureau.

`public/vendor/pdfjs/` : pdf.js de Mozilla (Apache 2.0), tel que publié sur npm (`VERSION.txt`), servi
par le site lui-même : la CSP n'autorise aucun script d'ailleurs.

Après une modification de `profil.py` ou des icônes de `_macros.html` :

```bash
uv run python plateformes/web/outils/exporter_profil.py             # régénère definitions.js
uv run python plateformes/web/outils/exporter_profil.py --verifier  # échoue s'il n'est plus à jour
```

## L'API (`/api/…`, JSON)

Toute requête porte `X-Piston: 1` (protection CSRF) ; une en-tête `Origin` étrangère est refusée.

| Route | Rôle |
|---|---|
| `POST /api/derivation` | Paramètres de dérivation d'un pseudonyme. |
| `POST /api/comptes` | Créer un compte ; ouvre la session. |
| `GET /api/session` | Une session est-elle ouverte ? (toujours 200) |
| `POST /api/session` · `DELETE /api/session` | Se connecter, se déconnecter. |
| `POST /api/session/recuperation` | Session de récupération (clé de récupération). |
| `GET /api/compte` | Pseudonyme et nature de la session. |
| `PUT /api/compte/acces` | Nouveau mot de passe (avec l'ancien, ou en récupération) ; ferme les autres sessions. |
| `PUT /api/compte/recuperation` | Nouvelle clé de récupération. |
| `DELETE /api/compte` | Effacer le compte et tout son contenu, après confirmation. |
| `GET /api/coffre` · `PUT /api/coffre` | Lire, écrire le coffre (`version` attendue ; 409 si dépassée). |
| `POST /api/relais` | `{methode, url, json?}` → `{statut, entetes, corps}` d'un hôte permis. |

Limites de débit (par IP hachée, pseudonyme ou compte) sur la connexion, la création, la
récupération, le coffre et le relais.

## Données et RGPD (et nLPD suisse)

Le serveur enregistre, et rien d'autre :

| Donnée | Pourquoi |
|---|---|
| Pseudonyme | Se connecter (pas d'e-mail, pas de nom). |
| Empreinte Argon2id de la clé d'accès et de récupération | Vérifier une connexion. |
| Paramètres de dérivation, clés du coffre chiffrées | Que le navigateur rouvre le coffre. |
| Coffre chiffré et sa version | Retrouver ses données sur un autre appareil. |
| Date (sans heure) de dernière connexion | Effacer les comptes inactifs après `inactivite_mois` (12). |
| Compteurs de débit (HMAC de l'IP, effacés après un jour) | Freiner les abus. |
| Sessions (empreinte du jeton, expiration) | Rester connecté 12 h au plus. |

- Un seul cookie, de session, strictement nécessaire : pas de bandeau de consentement.
- Aucun script tiers, aucune statistique, aucune police externe (CSP stricte dans `.htaccess`).
- Effacement immédiat (« Supprimer mon compte ») ; export de tout le coffre en clair, en JSON (« Exporter mes données »).
- La clé du coffre ne vit qu'en mémoire : fermer l'onglet, se déconnecter ou 30 minutes d'inactivité la font oublier.
  Pour qu'un rechargement ne redemande pas le mot de passe, elle est rangée dans `sessionStorage` chiffrée par une clé
  d'onglet non exportable (IndexedDB), et seulement tant que la session du serveur est ouverte (`reprise.js`).
- Le journal d'erreurs ne reçoit que le type et le lieu d'une erreur, jamais une requête.
- Pages publiques `conditions.html` et `confidentialite.html`, liées depuis l'accueil et « Ton compte ». L'identité
  de l'exploitant (nom, contact, hébergement) vient de `config.php` (`exploitant`) par `GET /api/exploitant` ;
  tant qu'elle manque, les pages affichent « à compléter ». Accepter les conditions est une case obligatoire à la
  création du compte, enregistrée nulle part.
- **À faire par l'exploitant** : remplir `exploitant` ; héberger en Suisse ou dans l'UE ; couper ou raccourcir
  les journaux d'accès d'Apache (ils contiennent les IP) ; `expose_php = Off` ; tenir le registre des
  traitements (les deux pages en donnent la matière) ; faire relire les deux textes par un juriste.

## Installer (mise en ligne)

Il faut un hébergement PHP 8.2 ou plus récent (extensions `pdo_mysql`, `sodium` ou Argon2id, `curl`, `mbstring`),
avec Apache (`mod_rewrite`, `mod_headers`), MariaDB 10.6 ou plus récent, HTTPS et une tâche cron. Un mutualisé
suisse ou européen suffit : le serveur ne fait que garder des coffres chiffrés et relayer les sites d'annonces ;
l'IA est payée par chaque personne avec sa clé.

1. Créer une base MariaDB `piston` (utf8mb4) et un utilisateur qui n'a des droits que sur elle.
2. `php plateformes/web/outils/preparer.php` (copie la feuille Nexus, ses polices et `champs.js` dans `public/nexus/`), puis
   déposer `plateformes/web/` sur l'hébergement ; faire pointer la racine du site sur `public/` (`config.php`,
   `serveur/`, `outils/` et `sql/` restent hors de la racine).
3. Copier `config.exemple.php` en `config.php` et le remplir : `base`, `secret` (`openssl rand -hex 32`),
   `origine` (l'adresse publique, `https://…`), `exploitant` (nom, contact, hébergement).
4. `php outils/installer.php` (crée les tables, n'efface rien).
5. Tâche cron quotidienne : `php outils/purger.php`.
6. Vérifier : `https://…/api/exploitant` rend l'exploitant ; l'accueil s'ouvre en HTTPS (le HTTP y renvoie) ;
   les en-têtes de sécurité de `.htaccess` sont présents (`curl -sI https://…/`) ; créer un compte d'essai,
   ajouter une clé d'IA, faire une recherche, puis supprimer le compte.

Mettre à jour : redéposer `public/`, `serveur/` et `sql/`, relancer `outils/preparer.php` si le design system a
changé, puis `php outils/installer.php` (il n'ajoute que ce qui manque).

## Développer et tester

### Avec Docker (PHP 8.3 + Apache + MariaDB 11.4, comme un hébergement)

Depuis `plateformes/web/` :

```bash
docker compose up -d --build                 # http://localhost:8790 ; les tables se créent seules
powershell -File outils/essayer.ps1          # essai de bout en bout de l'API (compte jetable, effacé à la fin)
docker compose exec web php tests/lancer.php # tests du serveur dans le conteneur
node --test tests/js/*.test.mjs              # tests du chiffrement, du coffre, du profil et des clés d'IA (Node 22)
docker compose logs -f web                   # journaux d'Apache et de PHP
docker compose down                          # arrêter (garder la base) ; « down -v » efface aussi la base
```

Ouvrir http://localhost:8790 : création de compte, clé de récupération, puis Aujourd'hui, Ma recherche, Clés d'IA et Ton compte. Le code de
`serveur/`, `public/`, `outils/`, `sql/` et `tests/` est monté dans le conteneur (une modification se voit
sans reconstruire), ainsi que `src/jobsearch/web/static` sous `/nexus/` : la feuille du design system Nexus
de l'application de bureau, seule source de vérité, jamais copiée dans le dépôt. Valeurs d'essai seulement (`docker-compose.yml`) : jamais en ligne.
`essayer.ps1 -Adresse https://…` éprouve de même une installation en ligne.

### Sans Docker

```bash
php plateformes/web/tests/lancer.php        # tests du serveur, SQLite en mémoire, sans réseau
```

Pour essayer en local : un `config.php` avec `'dsn' => 'sqlite:/chemin/piston.db'`,
`'cookie_securise' => false`, `'origine' => 'http://127.0.0.1:8790'`, puis
`php outils/installer.php` et `php -S 127.0.0.1:8790 -t public public/index.php`.

## Étapes

1. **Serveur** : comptes, sessions, coffre, relais, limites, tests. ✔
2. **Coffre côté navigateur** : dérivation, chiffrement, clé de récupération, synchronisation (fusion à trois voies entre appareils), export ; écrans du compte. ✔
3. **Interface** (design system Nexus) : menu latéral (réglages groupés dans le menu, sans page Réglages), Aujourd'hui (« Bien démarrer »), Ma recherche (profil compatible avec l'app de bureau), Clés d'IA (test direct chez le fournisseur), Ton compte. ✔
4. **IA et Ton parcours** : moteur dans le navigateur (quatre fournisseurs, coordonnées masquées,
   consommation), import du CV (PDF, Word, texte), entretien, base d'expérience, export et import. ✔
5. **Sources et offres** : Job-Room, jobup.ch et jobs.ch par le relais ; ingestion, doublons, pré-tri (et son
   étape de « Ma recherche ») ; Offres, page d'une annonce, décisions, ajout à la main. ✔
   Pas encore : les pages carrière des employeurs (Greenhouse, Lever…).
6. **Notes et dossiers** : évaluation, adéquation, CV et lettre adaptés (Word). ✔
7. **Conformité et mise en ligne** : conditions d'utilisation et confidentialité (nLPD, RGPD), exploitant
   configurable, case d'acceptation, guide de mise en ligne. ✔

Hors de la version web (ils demandent un vrai Chrome ou l'ordinateur) : pré-remplissage des
formulaires, Indeed par le connecteur Claude, écran Navigateur, Apple Mail et Outlook.
