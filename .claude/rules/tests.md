---
paths:
  - "src/**"
  - "config/**"
  - "tests/**"
  - "plateformes/**"
  - "scripts/**"
---

# Tests : cartographie, tests intelligents et recette avant publication

Toute fonctionnalité de Piston est cartographiée dans `tests/cartographie.yaml` et pilotée par
`scripts/tester.py`. Deux protocoles s'appliquent : **tests intelligents** après toute modification
de code, et **recette complète** avant toute publication (`release`).

## 1. Tests intelligents (après toute modification de code)

À suivre systématiquement avant de conclure une tâche :

1. **Examiner les changements** (`git status`, `git diff`) pour identifier la portée réelle :
   métier, base SQLite, routes HTTP, gabarits HTML, CSS, JS, configuration ou code plateforme.
2. **Consulter la cartographie** pour voir les fonctionnalités touchées (directement et par
   dépendance transitive), les tests à lancer, les cas limites et les contrôles visuels :
   ```bash
   uv run python scripts/tester.py --plan
   # ou par rapport à une branche de base :
   uv run python scripts/tester.py --depuis monorepo --plan
   # ou en sortie structurée JSON :
   uv run python scripts/tester.py --json
   ```
3. **Exécuter la sélection intelligente** :
   ```bash
   uv run python scripts/tester.py
   # ou sur une fonctionnalité précise :
   uv run python scripts/tester.py --fonctionnalite actions_tri_et_suivi
   ```
   L'outil lance automatiquement :
   - les tests unitaires et d'intégration des fonctionnalités touchées (et dépendantes) ;
   - les tests Playwright (`-m interface`) de comportement et de rendu visuel dès qu'une
     fonctionnalité web, un gabarit, `style.css` ou un script `static/*.js` est touché.
4. **Mettre à jour la cartographie si besoin** :
   - Tout nouveau fichier dans `src/jobsearch/` ou `config/`, toute nouvelle route dans
     `web/app.py` et tout nouveau fichier `tests/test_*.py` doivent être ajoutés dans
     `tests/cartographie.yaml` (`tests/test_cartographie.py` échoue sinon).
5. **Contrôler les cas limites et l'apparence** :
   - Ajouter des tests couvrant la nouvelle logique **et** ses cas limites (valeurs vides,
     entrées invalides, limites numériques/dates, sécurité XSS/CSRF/traversée de chemin,
     erreurs serveur/réseau).
   - Si l'interface a changé : vérifier aussi le rendu en mode clair, mode sombre et largeur
     étroite (≤ 640 px), en générant si utile des captures avec `--captures /tmp/piston-captures`.

## 2. Recette complète avant publication (Pre-Release)

Avant chaque publication de version (ou fusion finale d'un chantier majeur), **chaque
fonctionnalité** doit être éprouvée :

1. **Lancer la recette automatisée complète** :
   ```bash
   uv run python scripts/tester.py release
   # avec captures visuelles clair/sombre/bureau/mobile pour revue :
   uv run python scripts/tester.py release --captures /tmp/piston-captures
   ```
   Cette commande enchaîne :
   - **Suite complète unitaire & intégration** (`uv run pytest`) : toutes les fonctionnalités
     métier, `test_cartographie.py` (exhaustivité 100 %), `test_design_system.py` (zéro nouvelle
     dette Nexus), `test_plateformes.py` (isolation OS), `test_echeances.py` (neutralité),
     `test_auth.py` et `test_cas_limites_web.py` (sécurité & cas limites).
   - **Suite complète d'apparence frontend** (`tests/test_interface_visuel.py`, `-m interface`) :
     tous les écrans dans Chromium sans tête en **clair bureau (1280×800)**, **sombre bureau
     (1280×800)**, **clair mobile (390×844)** et **sombre étroit (600×800)** — zéro erreur
     console/JS/réseau, zéro débordement horizontal, polices chargées, polarité clair/sombre,
     contraste WCAG AA réel, cibles cliquables ≥ 24 px, bascule menu < 760 px, focus clavier
     visible, `prefers-reduced-motion`, modales et volets dans la fenêtre, états vides.
   - **Suite complète de comportement frontend** (`tests/test_interface_comportement.py`,
     `-m interface`) : authentification, volet notifications + cookie, pile de tri (clavier,
     boutons, glisser, reprise sur erreur 500), PhoneField, DateField + calendrier, combobox
     avec recherche, lignes répétables, filtres automatiques, validation URL + divulgation
     progressive, modales/confirmations, onglets d'annonce, menus d'actions, filtre optgroup,
     compositeur IA + reprise sur erreur + dictée locale simulée, volet latéral et dépôt fichier.
2. **Contrôles complémentaires selon le périmètre de la release** :
   - Pré-remplissage Chrome sur formulaires externes : `uv run pytest -m navigateur`
     (ou `uv run python scripts/tester.py release --avec-navigateur`).
   - Connecteurs en ligne sur les vrais sites : `uv run pytest -m live`
     (ou `uv run python scripts/tester.py release --avec-live`).
   - Moteur d'IA réel (si `moteur/`, `evaluation.py`, `dossier.py` ou `parcours.py` a changé) :
     `uv run jobsearch moteur-essais`.
   - Enveloppes natives :
     - Mac : `plateformes/macos/construire.sh --ouvrir` (vérifier démarrage, clair/sombre,
       largeur étroite, barre des menus).
     - Windows : dérouler `plateformes/windows/RECETTE.md`.

### Critères de validation pré-publication

Une version n'est prête à être publiée que si :
- `uv run python scripts/tester.py release` sort avec le code `0` ;
- aucune erreur console/JS/réseau n'apparaît sur aucun écran ;
- aucune dette n'a été ajoutée dans `tests/test_design_system.py` ;
- la cartographie couvre 100 % des fichiers sources, routes HTTP et fichiers de test ;
- les contrôles manuels/plateforme applicables au diff ont été vérifiés ou explicitement signalés.

## 3. Règles d'écriture des tests

- **Isolation absolue** (`tests/conftest.py`) : ne jamais lancer de vrai moteur d'IA, ne jamais
  lire le coffre à clés du système, ne jamais écrire dans `data/`, ne jamais contacter Internet
  (hors marqueur `@pytest.mark.live`).
- **Marqueurs pytest** (`pyproject.toml`) :
  - par défaut (`uv run pytest`) : rapide, sans navigateur ni réseau (tourne en CI sur Mac,
    Windows et Linux) ;
  - `@pytest.mark.interface` : tests Chromium sans tête sur le tableau de bord local
    (`tests/test_interface_*.py`, via `tests/interface_helpers.py`) ;
  - `@pytest.mark.navigateur` : pré-remplissage Chrome sur formulaires externes ;
  - `@pytest.mark.live` : appels réseau réels sur les sites d'emploi.
- **Quatre dimensions à couvrir pour chaque nouvelle fonctionnalité** :
  1. **Nominal** : parcours complet attendu de bout en bout.
  2. **Cas limites & sécurité** : entrées vides, trop longues, mal formées, identifiants inconnus,
     concurrence/doublons, XSS, CSRF, traversée de chemin, erreurs serveur/réseau.
  3. **Comportement frontend** (si UI) : DOM, JS, clavier, focus, états de chargement/erreur/vide.
  4. **Apparence frontend** (si UI) : design system Nexus, clair + sombre, bureau + mobile, contraste AA.
