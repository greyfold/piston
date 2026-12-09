# /brag — Piston, vidéo d'introduction pour les nouveaux utilisateurs

**Format** : paysage 1920×1080, 30 i/s, 32 s (960 images). En français, comme l'application. Plus long que
les 20 s habituels de /brag : c'est une vidéo d'accueil, elle doit expliquer, pas seulement accrocher.

**Ce que c'est** : une application Mac qui cherche un emploi en Suisse avec ton IA : elle lit les offres
chaque matin, note chacune et écrit le CV et la lettre de celles que tu retiens.

**Pour qui** : la personne qui vient d'installer Piston et se demande pourquoi l'application lui demande
d'abord son parcours et ses critères.

**Angle** : « Plus tu en dis, mieux Piston vise. » Le contexte que tu donnes (ton parcours, ce qui compte
pour toi) est ce qui transforme une IA générique en une IA qui note les offres sur *tes* critères et écrit
avec *tes* réussites.

**Accroche** : « Une IA qui ne te connaît pas écrit pour n'importe qui. » au-dessus d'une phrase de lettre
générique qui se fait barrer. **Chute** : la promesse, la marque, l'appel « Commence par ton parcours ».

**Ton** : `polished` avec une pointe de `default` : calme, net, chaleureux, aux couleurs de la charte
Piston (Forêt, Pêche, Sauge, fond gris très clair).

**Identité** : jetons et polices de `src/jobsearch/web/static/style.css` ; les écrans sont les vrais
gabarits de l'application rendus par son propre code (`/parcours`, `/premiers-pas/criteres`,
`/annonce/…`, le dossier prêt), scripts retirés, animés dans la composition.

**Données** : profil d'exemple des tests (« Camille Exemple », coordonnées fictives), employeurs inventés
(Clairval Logiciels SA, Atelier Brèvelune, Orbe Mobilité, Novaterre SA), parcours et réponses inventés, base
temporaire dans `work/demo/`. Rien de `data/`. Aucun moteur d'IA lancé. L'estimation de salaire est masquée.

**Musique** : 120 BPM (temps = 0,5 s, mesure = 2 s), ré majeur, Dmaj7 – Bm7 – Gmaj7 – A6, 16 mesures.
Effets accordés (frappe douce pendant la saisie, clics en ré/la, carillon sur les coches), tous sur la grille.

## Storyboard

| # | Temps | Scène | Texte à lire | Coupe |
|---|---|---|---|---|
| 1 | 0,0–4,0 | **Accroche.** Une phrase de lettre générique en gris (« Madame, Monsieur, motivé·e et dynamique… ») ; au-dessus, mot à mot : « Une IA qui ne te connaît pas écrit pour n'importe qui. » Un trait barre la phrase grise à 2,5. | 10 mots, entiers à 1,6, tenus jusqu'à 3,8 | mesure 2 |
| 2 | 4,0–6,0 | **Révélation.** Marque Piston, « Piston commence par t'écouter. » | 4 mots, 4,3–5,8 | mesure 3 |
| 3 | 6,0–12,0 | **Ton parcours.** Fenêtre Mac, vraie page de l'entretien. La question de l'IA apparaît (7,0), la réponse se tape dans le champ (9,0–11,0). | « Raconte ton parcours. » (6,3–8,8) puis « L'IA creuse : ce que tu as fait, avec quel résultat. » (9,0–11,8) | mesure 6 |
| 4 | 12,0–18,0 | **Ce qui compte pour toi.** Vraie page du questionnaire : la caméra descend le fil des réponses (45 minutes depuis Lausanne, 2 jours de télétravail, 80 à 100 %), deux puces cliquées (14,0 et 14,5), « Valider » (15,5). | « Dis ce qui compte pour toi. » (12,3–14,8) puis « Trajet, télétravail, taux : le reste est écarté. » (15,0–17,8) | mesure 9 |
| 5 | 18,0–24,0 | **Le résultat.** Vraie page d'une annonce : 89/100, puis les atouts tirés du parcours (« Lancement auprès de 400 personnes »), puis le tableau des critères, chaque « ok » surligné sur un temps. | « Chaque offre notée sur ton parcours… » (18,3–20,8) puis « …et vérifiée critère par critère. » (21,0–23,8) | mesure 12 |
| 6 | 24,0–28,0 | **La lettre.** Dossier prêt, zoom sur la lettre ; la phrase « lancé l'outil auprès de 400 personnes » se surligne. | « Ta lettre cite tes vraies réussites. » (24,3–27,8) | mesure 14 |
| 7 | 28,0–32,0 | **Chute.** « Plus tu en dis, mieux Piston vise. », la marque, « Commence par ton parcours », « Gratuit · greyfold.ch ». Fondu musical sur la dernière mesure. | tenu 28,5–32,0 | fin |

Chaque coupe tombe sur un temps (multiples de 0,5 s).
