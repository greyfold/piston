# Désinstaller Piston et effacer toutes ses données

Ce guide retire Piston de ton PC, avec tout ce qu'il y a laissé : ta recherche, sa machine virtuelle et les clés
que tu lui as confiées. Compte dix minutes.

## Avant de commencer : garde ce dont tu as besoin

La désinstallation de la version du Microsoft Store **efface tes données** : profil, offres, candidatures,
lettres et CV, entretiens. Windows supprime le dossier de l'application, et rien ne peut le récupérer ensuite.

Pour garder tes lettres et tes CV, copie d'abord leur dossier ailleurs, par exemple dans Documents :

1. Ouvre l'Explorateur de fichiers, clique dans la barre d'adresse, tape `%LOCALAPPDATA%\Packages` et appuie sur
   Entrée.
2. Ouvre le dossier dont le nom commence par `Greyfold.PistonEmploi`, puis `LocalState`, puis `Recherche emploi`.
3. Copie le dossier `dossiers` (une pièce par candidature) là où tu veux le garder.

## 1. Effacer tes clés, depuis Piston

Dans Piston : **Réglages › Effacer mes données**. Ta recherche est effacée, ainsi que les clés rangées dans le
gestionnaire d'identification de Windows (la clé Apify, le mot de passe d'application iCloud), si tu en avais
donné.

Si Piston ne s'ouvre plus, tu les retireras à l'étape 4.

## 2. Quitter Piston

Clique sur l'icône de Piston dans la zone de notification (à droite de la barre des tâches, parfois sous la petite
flèche ^), puis sur **Quitter**. Piston éteint sa machine virtuelle avant de se fermer.

## 3. Désinstaller l'application

**Paramètres › Applications › Applications installées**, cherche **Piston Emploi**, puis **⋯ › Désinstaller**.

Windows supprime l'application, son dossier de données, le disque de sa machine virtuelle (avec les connexions à
ton assistant d'IA, qui y étaient rangées) et son ouverture à la connexion.

## 4. Retirer ce que Windows garde

Trois choses restent après la désinstallation. Ouvre **Terminal** (clic droit sur le bouton Démarrer ›
Terminal) ; aucun droit d'administrateur n'est nécessaire.

**La machine virtuelle.** Windows garde son nom inscrit, même sans son disque. Tape :

```
wsl --unregister Piston-emploi
```

Si Windows répond que la distribution n'existe pas, il n'y a rien à faire.

**Les clés, si l'étape 1 n'a pas pu se faire.** Panneau de configuration › Comptes d'utilisateurs ›
Gestionnaire d'identification › **Informations d'identification Windows**. Sous « Informations d'identification
génériques », ouvre `jobsearch-apify` et `jobsearch-icloud`, s'ils y sont, puis **Supprimer**.

**Tes connexions chez l'assistant d'IA.** Elles étaient dans la machine virtuelle, effacée maintenant. Tu peux
aussi fermer les sessions ouvertes par Piston dans les réglages de ton compte chez ton assistant (Claude, ChatGPT,
Google ou xAI).

## 5. Si tu avais aussi la version téléchargée sur greyfold.ch

La version téléchargée (installateur `Piston-…-installation.exe`) range ses données ailleurs, et la version du
Store les a seulement copiées. Pour l'effacer aussi :

1. **Paramètres › Applications › Applications installées › Piston › Désinstaller**.
2. Dans Terminal :

   ```
   wsl --unregister Piston-emploi
   Remove-Item -Recurse "$env:LOCALAPPDATA\Recherche emploi"
   Remove-Item -Recurse "$env:LOCALAPPDATA\app.rechercheemploi.piston"
   ```

   Le premier dossier contient ta recherche et le disque de la machine virtuelle ; le second, les réglages de la
   fenêtre. Si Windows dit qu'un dossier n'existe pas, c'est qu'il n'y a rien à effacer.
3. Si Piston s'ouvrait à la connexion : **Paramètres › Applications › Démarrage**, il n'y figure plus après la
   désinstallation.

## 6. Facultatif : retirer WSL

Piston a activé le Sous-système Windows pour Linux (WSL). Si aucune autre application ne s'en sert, tu peux le
retirer : **Paramètres › Applications › Applications installées**, cherche **Sous-système Windows pour Linux**,
puis **Désinstaller**. Garde-le si tu as d'autres distributions Linux ou des outils comme Docker Desktop.

---

*Ce qui reste ensuite : rien de Piston sur ton PC. Les lettres envoyées, les candidatures déposées sur les sites
des employeurs et ce que tu as partagé avec ton assistant d'IA restent chez eux.*
