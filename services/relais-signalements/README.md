# Relais des signalements

Le volet « Signaler » de l'application remet chaque signalement, déjà anonymisé, à ce relais (adresse dans
`config/settings.yaml`, clé `signalements.relais`). Le relais publie l'issue dans le dépôt du projet avec son
propre jeton GitHub : la personne qui signale n'a pas besoin de compte, et l'application n'a aucun jeton.

Un script PHP seul (`index.php`), sans dépendance : PHP 8.1 ou plus, de préférence avec `curl` et `gd` (`gd`
redessine la capture pour n'en garder que les pixels ; sans lui, l'image est seulement vérifiée ; sans `curl`, le
relais joint GitHub par les flux de PHP, qui demandent alors `openssl` pour le https).

## Ce qu'il fait

1. Il n'accepte qu'un POST en JSON portant l'en-tête `X-Piston: signalement`, 12 Mo au plus.
2. Il borne le titre (200 caractères), le texte (60 000) et l'étiquette (`bug`, `enhancement`, `question`).
3. Il vérifie que la capture est une image PNG, la garde dans `captures/` sous un nom tiré au sort et la cite dans
   le texte, à la place de la ligne `![Capture anonymisée](capture.png)`.
4. Il neutralise les mentions `@quelqu'un`, pour qu'un signalement ne serve pas à interpeller qui que ce soit.
5. Il limite les envois par adresse IP (5 par heure, 20 par jour) et en tout (200 par jour). L'adresse n'est
   jamais écrite : seulement son empreinte salée, oubliée après 24 heures (`donnees/limites.json`).
6. Il publie l'issue (`POST /repos/{dépôt}/issues`) et rend `{"numero", "url"}` (201). Si GitHub refuse, la
   capture est effacée et il rend 502 ; trop d'envois : 429.
7. Il pose l'étiquette ensuite (`POST /repos/{dépôt}/issues/{n}/labels`) : à la création, GitHub ignore sans
   rien dire les étiquettes d'un jeton qui n'a pas le droit d'écrire dans le code, et la permission « Issues »
   suffit pour les ajouter après coup.

## Installer chez Infomaniak

1. **Le jeton.** Sur GitHub, avec le compte qui possède le dépôt : *Settings › Developer settings › Personal
   access tokens › Fine-grained tokens › Generate new token*.
   - *Repository access* : *Only select repositories*, le dépôt du projet seulement.
   - *Permissions › Repository permissions › Issues* : *Read and write*. Rien d'autre.
   - Une date d'expiration ; la noter pour le renouveler.
2. **Les fichiers.** Déposer `index.php` et `.htaccess` dans le dossier du site qui répondra à l'adresse du
   relais. Pour `https://greyfold.ch/product/piston/relais-signalements/` : le dossier
   `product/piston/relais-signalements/` du site. Ce dossier n'est pas dans le site publié par `deploy.sh` (dépôt du
   site) : son rsync `--delete` doit l'épargner (`--exclude`), et le `.htaccess` à la racine du site mène l'ancienne
   adresse des versions 0.7.x au relais, sans redirection (l'application ne suit pas de redirection, et un POST
   redirigé en 301 devient un GET) :
   `RewriteRule ^piston/signalements/?$ product/piston/relais-signalements/index.php [END]`, avant les redirections
   de `/piston/`.
3. **La configuration.** Copier `config.exemple.php` en `config.php` dans ce même dossier (le `.htaccess` le
   ferme au web), y mettre le jeton, le dépôt (`greyfold/piston`) et un sel tiré au sort :
   `php -r "echo bin2hex(random_bytes(32));"`. Mieux : le garder hors du site et le nommer par
   `SetEnv PISTON_RELAIS_CONFIG /chemin/vers/config.php` dans le `.htaccess`.
4. **L'essai.** Depuis un terminal :

   ```bash
   curl -i https://greyfold.ch/product/piston/relais-signalements/ \
     -H 'X-Piston: signalement' -H 'Content-Type: application/json' \
     -d '{"titre": "Essai du relais", "corps": "À fermer.", "etiquette": "question"}'
   ```

   Réponse attendue : `201` et l'adresse de l'issue créée (à fermer ensuite sur GitHub).

Les dossiers `donnees/` et `captures/` se créent au premier envoi, chacun avec son `.htaccess`, tenu à jour à
chaque envoi : `donnees` (0750) fermé au web ; `captures` (0755, images en 0644, pour que le serveur web les
serve) sans liste du dossier ni script.

## Ce qui est public

Les issues du dépôt public sont visibles de tous, captures comprises. Pour retirer un signalement : fermer
l'issue, en effacer le texte si besoin, et supprimer son image dans `captures/` (son nom figure dans le texte).

Les tests du relais (`tests/test_relais_signalements.py`) le lancent avec `php -S` face à un faux GitHub local.
