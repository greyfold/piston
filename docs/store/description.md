# Fiche du Store : début de la description (FR, EN, DE)

La politique 10.2.4 demande qu'une dépendance nécessaire à la fonction principale soit annoncée **au début** de
la description. Piston Emploi en a deux, hors de Windows lui-même :
- le Sous-système Windows pour Linux (WSL 2) et la virtualisation du processeur, où tournent l'IA et le
  navigateur ;
- un compte personnel chez un des assistants d'IA pris en charge.

Les textes complets, prêts à coller, sont dans `partner-center/` (descriptions FR, EN, DE, note au testeur de moins de
6000 caractères, justification de `runFullTrust` de moins de 500).

Les deux premières lignes ci-dessous les annoncent. Il faut les coller **telles quelles, en tête** de chaque
description. Le reste de la description vient ensuite, sans changement. La troisième ligne répond à la politique
11.16 (IA générative). Pour l'anglais et l'allemand, une ligne dit que l'application est en français : le paquet
ne déclare que `fr-FR`.

Les noms des assistants sont écrits comme dans l'application. Aucun logo de tiers dans les captures (politique
11.2).

## Français (fr-FR)

```
Nécessite le Sous-système Windows pour Linux (WSL 2) et la virtualisation activée sur le PC : au premier lancement, Piston active WSL avec ton accord (droits d'administrateur, puis un redémarrage) et télécharge Ubuntu (Canonical).
Nécessite aussi une connexion Internet et ton propre compte chez un assistant d'IA pris en charge : Claude Code, Codex, Antigravity CLI ou Grok Build (non affiliés à Piston).
Piston utilise l'IA générative de ton assistant pour analyser les offres et rédiger tes documents ; relis-les toujours avant de les envoyer, et signale un contenu inapproprié avec le bouton « Signaler ».
```

## English (en-US)

```
Requires Windows Subsystem for Linux (WSL 2) and hardware virtualization enabled on the PC: on first launch, Piston turns on WSL with your consent (administrator approval, then a restart) and downloads Ubuntu (Canonical).
Also requires an internet connection and your own account with a supported AI assistant: Claude Code, Codex, Antigravity CLI or Grok Build (not affiliated with Piston). The app is in French.
Piston uses your assistant's generative AI to analyse job ads and draft your documents; always review them before sending, and report inappropriate content with the "Signaler" (Report) button.
```

## Deutsch (de-DE)

```
Erfordert das Windows-Subsystem für Linux (WSL 2) und aktivierte Hardware-Virtualisierung: Beim ersten Start aktiviert Piston WSL mit deiner Zustimmung (Administratorrechte, danach ein Neustart) und lädt Ubuntu (Canonical) herunter.
Erfordert außerdem eine Internetverbindung und dein eigenes Konto bei einem unterstützten KI-Assistenten: Claude Code, Codex, Antigravity CLI oder Grok Build (nicht mit Piston verbunden). Die App ist auf Französisch.
Piston nutzt die generative KI deines Assistenten, um Stellenanzeigen zu analysieren und deine Unterlagen zu entwerfen; prüfe sie immer vor dem Versand und melde unangemessene Inhalte über die Schaltfläche „Signaler“ (Melden).
```

## À renseigner aussi dans Partner Center

- **Configuration requise › Minimum hardware** : processeur 64 bits avec virtualisation matérielle, 8 Go de
  mémoire conseillés (la machine virtuelle en prend 4 par défaut), environ 20 Go de disque libre.
- **Notes for certification** : voir `certification-response.md`, partie 1.
- **Privacy policy URL** : https://greyfold.ch/product/piston/privacy/ pour les fiches EN et DE, https://greyfold.ch/fr/product/piston/privacy/ pour la
  fiche FR (politique 10.5.1).
- **Generative AI** : déclarer l'usage dans le questionnaire de la soumission (politique 11.16).
- **Désinstallation** : un lien vers le guide (`desinstaller.md`, publié sur greyfold.ch) dans la description
  ou la page d'assistance aide à répondre à la politique 10.2.7.
