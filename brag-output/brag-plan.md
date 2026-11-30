# /brag — Piston, vidéo LinkedIn

**Format** : carré 1080×1080, 30 i/s, 21 s (630 images). En français, comme l'application et son public
(Suisse romande).

**Ce que c'est** : une application Mac qui lit chaque matin les sites d'emploi suisses pour toi, note chaque
annonce avec ton IA, et prépare CV et lettre pour celles que tu retiens. Tu relis, tu postules.

**Pour qui** : toute personne qui cherche un emploi en Suisse et a déjà un abonnement d'IA.

**Ce qui la distingue** : tout tourne sur le Mac ; l'IA tourne dans une machine virtuelle et ne voit jamais
ton nom, ton adresse ni ton téléphone (des balises à leur place) ; rien ne part sans toi ; gratuit, avec
l'abonnement d'IA que tu as déjà.

**Angle** : « Ta recherche d'emploi, faite chaque matin. » Le produit au travail : trier, recevoir le
dossier, relire. **Accroche** : les sources qui défilent et la promesse en une ligne. **Chute** : la
marque, gratuit, greyfold.ch.

**Ton** : `default` tirant vers `polished` : net, calme, chaleureux, aux couleurs de la charte Piston
Douceur (Forêt, Pêche, Sauge, fond gris très clair). Pas d'étincelle ni de violet pour l'IA.

**Identité** : jetons et polices de `src/jobsearch/web/static/style.css` (Quicksand, Nunito Sans,
embarquées) ; les écrans sont les vrais gabarits de l'application, rendus par son propre code.

**Données** : profil d'exemple des tests (« Camille Exemple », coordonnées fictives), employeurs inventés
(Clairval Logiciels SA, Atelier Brèvelune, Maison Lémanique…), base temporaire dans `work/demo/`. Rien de
`data/`. L'estimation de salaire est masquée (aucun montant à l'écran).

**Musique** : 120 BPM (temps = 0,5 s, mesure = 2 s), ré majeur, Dmaj7 – Bm7 – Gmaj7 – A6. Grosse caisse
douce, charleston en contretemps, basse, nappes, motif de pluck. Effets accordés (clics en ré/la, carillon
sur le « Oui », souffle filtré sur les coupes), tous posés sur la grille.

## Storyboard

| # | Temps | Scène | Texte à lire | Coupe |
|---|---|---|---|---|
| 1 | 0,0–4,0 | **Accroche.** Fond clair, la marque. « Chaque matin, Piston lit les offres pour toi. » mot à mot sur les temps ; les sources apparaissent une par temps en pilules : Job-Room, jobup, jobs.ch, Indeed, LinkedIn, pages carrière. | 8 mots, entiers à 1,5 s, tenus jusqu'à 3,7 s | mesure 2 |
| 2 | 4,0–8,0 | **Le tri.** La vraie page « À trancher » monte dans une fenêtre Mac. Zoom sur la note 87/100 · IA : oui. Le curseur va sur « Oui », clic à 6,0 ; tampon « Oui », la carte part à droite à 6,5, la suivante (Head of UX) apparaît. | « Il note chaque annonce. Tu tranches. » (6 mots, 4,3–7,8) | mesure 4 |
| 3 | 8,0–14,0 | **Le dossier.** « À faire aujourd'hui » : dossiers prêts, 91 · 83 · 78. Clic sur le premier à 9,0 ; le volet montre « Prêt : relis-le, puis postule sur le site », la lettre se dévoile de haut en bas. Zoom lent sur la lettre. | « Ton IA écrit CV et lettre. » (8,4–10,8) puis « Tu relis. Tu postules. » (11,0–13,8) | mesure 7 |
| 4 | 14,0–17,0 | **Confidentialité.** En-tête de la lettre en grand : « Camille Exemple / Rue d'Exemple 1 » se changent en `{NOM_COMPLET}` / `{ADRESSE}`. | « Ton nom ne part jamais vers l'IA. » (7 mots, 14,4–16,8) | temps 34 |
| 5 | 17,0–21,0 | **Chute.** Marque Piston, « Ta recherche d'emploi, sur ton Mac. », « Gratuit · greyfold.ch », « Avec ton abonnement d'IA ». Fondu musical sur la dernière mesure. | tenu 18,0–21,0 | fin |

Chaque coupe tombe sur un temps (multiples de 0,5 s).
