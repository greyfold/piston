# Piston — application générique de recherche d'emploi (Mac, Windows, puis Linux)

Lire `README.md` pour l'architecture. Écrire en français.

## Le dépôt

Un seul dépôt pour tous les systèmes. Le code commun est à la racine (`src/jobsearch`, `config/`,
`tests/`, `ressources/`) ; ce qui est propre à un système est dans `plateformes/<os>/` (enveloppe
native, construction, installateur) et, côté Python, dans `src/jobsearch/hote/<os>.py` seulement.
Aucun autre fichier ne dépend du système (`tests/test_plateformes.py` le vérifie).

Branches : git flow (`.gitflow`, outil git-flow-next ; voir « Les branches » dans `README.md`).
Tout travail part de `develop` dans `feature/<sujet>` ou `bugfix/<sujet>` ; jamais de commit direct
sur `main` ni sur `develop`. Une publication passe par `version-X.Y.Z` (`git flow release`), une
correction de la version publiée par `hotfix/X.Y.Z`. Une branche fusionnée est supprimée, avec son
worktree.

## Règles

- L'application est générique, pour n'importe quelle personne : aucun nom, aucune ville, aucun
  employeur, aucun critère personnel dans le code, `config/` ou les gabarits. Tout ce qui est
  propre à la personne vient du profil (`profil.py`). `tests/test_echeances.py` le vérifie.
- Tout tourne dans l'application : pas d'agent launchd, pas de dépendance à un dossier extérieur.
  Une tâche planifiée passe par `echeances.py`, lancé par l'application.
- Les moteurs d'IA (Claude Code, Codex, Antigravity CLI, Grok Build) et Chrome ne tournent que dans la
  machine virtuelle. L'ordinateur hôte (Mac, PC) ne lance jamais `claude`, `codex`, `agy`, `grok` ni Chrome ; la VM
  ne voit que `partage-vm/`. Une tâche Chrome reçoit ce qu'elle doit savoir dans
  `taches/<id>/` et ne rend que des événements, que l'hôte vérifie avant de toucher la base.
- Rien n'est envoyé, aucun formulaire n'est soumis, aucun compte LinkedIn personnel n'est utilisé.
- Aucun montant de salaire plancher nulle part : ni code, ni configuration, ni journaux, ni ce qui
  part vers l'IA.
- La base (`jobsearch.db` du dossier de données) ne se modifie que par le code de `jobsearch`.
- Les tests ne lancent jamais de moteur d'IA, ne lisent pas le coffre à clés du système (trousseau, gestionnaire d'identification), n'écrivent pas dans `data/`
  (`tests/conftest.py`).
- Interface : design system Nexus obligatoire, tel que traduit dans `web/static/style.css` et
  `web/templates/_macros.html`. Avant de toucher un gabarit, le CSS ou le JS de l'interface, lire et
  suivre à la lettre `.claude/rules/design-system.md` : réutiliser un composant existant, jamais de
  couleur en dur, de `style="…"`, de bibliothèque d'interface ni d'icône hors `icone()`.
- Tests et recette : suivre `.claude/rules/tests.md` et maintenir `tests/cartographie.yaml` à jour.
  Après une modification : `uv run python scripts/tester.py` (sélection intelligente via le diff Git
  et la cartographie : tests unitaires + tests d'interface Playwright si l'UI est touchée ; `--plan`
  pour revoir la sélection). Avant une publication : `uv run python scripts/tester.py release`
  (toutes les fonctionnalités, comportement et rendu visuel clair/sombre/mobile, cas limites), puis
  `plateformes/macos/construire.sh --ouvrir` pour voir le changement dans l'application Mac.
  Windows : `plateformes/windows/README.md` et `plateformes/windows/RECETTE.md`.
- SmartScreen : dès qu'une construction Windows à distribuer est terminée (brouillon de version GitHub
  de `publier-windows.yml`, ou `construire.ps1 -Publier`), préparer la soumission de l'installateur à
  Microsoft, pour que SmartScreen cesse de le bloquer. Récupérer `Piston-X.Y.Z-installation.exe`
  (`gh release download vX.Y.Z --pattern '*.exe'`) et donner à la personne son chemin, son empreinte
  SHA-256 et s'il est signé (variable `PISTON_SIGNATURE` du dépôt). Lui rappeler ensuite la démarche :
  https://www.microsoft.com/wdsi/filesubmission, connexion avec un compte Microsoft, « Software
  developer », produit « Microsoft Defender SmartScreen », fichier « incorrectly detected ». Soumettre ce
  fichier précis, celui qui sera déposé sur greyfold.ch (même empreinte) : une nouvelle construction
  demande une nouvelle soumission. Ne pas soumettre soi-même : l'envoi revient à la personne.
