# Journal des modifications

Les versions suivent [SemVer](https://semver.org/lang/fr/) : tant que la version commence par 0,
l'application est en essai et peut changer d'une version à l'autre.

## 0.8.0 — 2026-12-31 (version d’essai)

### Ajouté

- **Reconnexion quand la session de l'IA a expiré** : si le fournisseur refuse la session de ton abonnement
  (jeton expiré, mot de passe changé, déconnexion depuis un autre appareil), l'application le repère au premier
  appel refusé, te prévient par une notification, affiche un bandeau sur chaque page et ouvre la fenêtre de
  connexion, qui mène à la page du fournisseur dans ton navigateur. Le bandeau s'en va une fois reconnecté.
  Avant, l'IA paraissait toujours « connectée » alors que plus rien n'était noté ni écrit.
- **Onglet « Suivi » sur chaque candidature** : dès le oui, l'annonce montre où en est la candidature (trouvée,
  oui, envoyée, entretien, réponse, avec leurs dates), ce qui l'attend, ses entretiens et toutes les étapes datées,
  de la découverte à la réponse. Une fois la candidature envoyée, c'est l'onglet qui s'ouvre en premier.
- **Des notes pour chaque entretien** : « Ajouter un entretien » note sa date, l'heure, l'étape (premier entretien,
  technique…), avec qui et où ; chaque entretien a ensuite ses notes (ce qui a été dit, les questions posées,
  l'impression, la suite), au même endroit. Ajouter un premier entretien fait passer la candidature « en entretien » ;
  un entretien à venir paraît dans « Entretiens à venir » sur Aujourd'hui. L'onglet de la fiche de préparation
  s'appelle désormais « Préparation ».
- **Les invitations reçues par mail deviennent des entretiens** : quand le courrier reconnaît une invitation, l'entretien
  apparaît dans l'onglet Suivi, avec le mail (objet, extrait, « ouvrir dans Mail »). La date et l'heure proposées
  dans le mail sont reprises ; sinon l'entretien attend sa date (« date à confirmer »). « Confirmer la date » ouvre
  l'entretien pour la vérifier et y écrire ses notes. Les invitations déjà reçues sont reprises.
- **Preuves de recherche Job-Room** : pour les personnes inscrites à l'ORP. L'option se coche à l'accueil, avec
  l'objectif de postulations (sans objectif, elle ne s'allume pas), et se change dans Réglages › Job-Room. Dès
  qu'une candidature est marquée envoyée, Job-Room s'ouvre directement sur sa page de connexion dans le
  navigateur intégré : on s'y connecte soi-même, puis la saisie continue en arrière-plan. L'application remplit
  et sauvegarde chaque preuve, l'une après l'autre (résultat « en suspens », assignation ORP « non »), après avoir
  vérifié que la candidature n'est pas déjà dans la liste, et ne la note faite que si elle apparaît une seule fois
  dans la liste. Une preuve incomplète ou refusée par Job-Room n'est pas sauvegardée : elle reste à saisir soi-même.
  À la fin, un message invite à contrôler : Réglages › Job-Room liste les preuves saisies avec le détail de ce que
  l'application a tapé (date, entreprise, adresse, poste, lien…), à comparer avec Job-Room avant « C'est bon » ; la liste de Job-Room reste ouverte dans le navigateur pour ce contrôle (les autres tâches ferment leurs onglets). Le bouton « Saisir dans
  Job-Room » (Aujourd'hui, chaque candidature envoyée, Réglages › Job-Room) lance une saisie à la main. Plus de session de l'IA après l'envoi
  (`jobroom_par_claude` retiré). L'envoi du formulaire du mois à l'ORP reste à la personne.
- **Écrire soi-même dans son CV et sa lettre** : dans l'onglet Dossier, la pièce s'affiche sur sa page et s'écrit
  directement, comme dans un traitement de texte : corriger, ajouter un paragraphe ou une puce, supprimer, mettre
  en gras. Un seul éditeur, quel que soit le format : tout s'enregistre au fil de l'écriture, le Word et le PDF
  suivent quelques secondes après, et la séance d'écriture entre dans l'historique des retouches, avec la version
  d'avant. On peut toujours sélectionner un
  passage pour le commenter, ou confier tout un paragraphe à l'IA (« Retravailler avec l'IA ») ; ce qui n'est pas
  encore enregistré l'est d'abord, pour que l'IA parte du texte qu'on a sous les yeux.
- **Un onglet par document, un seul bouton « Télécharger »** : le CV et la lettre de motivation ont chacun leur
  onglet (au lieu d'un onglet par fichier) ; « Télécharger » propose le PDF, le Word ou tout le dossier, refaits
  d'abord s'ils sont en retard sur ce qu'on a écrit. « Plein écran », dont on ne pouvait pas revenir dans
  l'application, disparaît.
- **Adresses sur la lettre de motivation** : au-dessus de la date, l'adresse de la personne (son profil) et celle
  de l'employeur, chacune en un bloc. L'adresse de l'employeur se cherche dès le « Oui » (Job-Room, registre du
  commerce, annonce) ; sans elle, son nom et sa localité, complétés dès qu'elle est trouvée. Les lettres pas encore
  envoyées les reçoivent à leur prochaine ouverture ; ce qui est déjà écrit au-dessus de la date reste.
- **En-tête du CV sur plusieurs lignes** : l'adresse en un paragraphe, téléphone, e-mail, site et LinkedIn en un
  autre, à lignes simples, au lieu d'un espace entre chaque ligne.
- **Statistiques des candidatures** : une page Statistiques, dans le menu dès cinq candidatures envoyées (avant,
  elle dit combien il en manque). Taux de réponse et d'entretien, offres, candidatures en attente, délai médian de
  réponse, rythme des huit dernières semaines, et le détail par source et par canal d'envoi. Tout est calculé dans
  l'application, à partir du registre ; rien ne part vers l'IA.

### Corrigé

- **Offres par canton** (#30) : une offre peut avoir plusieurs lieux de travail. Il suffit que l’un d’eux
  soit dans les cantons choisis. Une ville seule ou la mention « CH » ne fait plus disparaître l’offre
  quand le canton reste incertain. Au prochain passage, Piston réexamine les offres écartées automatiquement
  pour leur lieu. Dans Offres, tu peux chercher une ville ou un canton, retrouver les annonces écartées et
  modifier tes cantons.

- **Windows : Piston se lance sur un PC neuf**, sans le « Microsoft Visual C++ Redistributable » : la dictée
  demandait MSVCP140.dll, absent d'un Windows tout juste installé, et le Microsoft Store a refusé le paquet pour
  cela. Chaque construction vérifie maintenant qu'aucun programme livré ne dépend de ce composant.
- **Windows, version du Microsoft Store** : le paquet ne demande plus d'exception à la protection des fichiers et
  du registre de Windows (capacité refusée par le Store). Les données vont dans le dossier de l'application, que
  Windows efface à la désinstallation ; une recherche faite avec la version téléchargée y est copiée une fois, sans
  toucher l'original. « Ouvrir à la connexion » se retrouve dans Paramètres › Applications › Démarrage. Le paquet
  existe aussi pour les PC ARM64, sans la dictée pour l'instant.
- **Windows : la dictée ne fait plus planter l'application sur un autre processeur** que celui de la machine qui
  l'a construite ; sur un processeur trop ancien, le bouton du micro n'apparaît pas.
- **Windows : la machine virtuelle est mieux cloisonnée** : elle ne voit plus l'écran, le presse-papiers ni le son
  du bureau de Windows (WSLg), et l'IA et son navigateur n'atteignent plus le PC ni le réseau local, seulement
  Internet. L'écran qui active WSL dit qu'il s'agit d'un réglage de Windows pour tout le PC, avec les droits
  d'administrateur et un redémarrage.
- **Un accord clair avant tout envoi à ton IA** : les conditions disent ce que l'application envoie à ton
  fournisseur d'IA, ce qui est masqué avant, et comment retirer cet accord (Réglages › Fournisseur d'IA). Elles sont à
  accepter une fois de plus à l'ouverture.
- **Windows : Piston dans le Microsoft Store** (Suisse). Le Store signe l'application : Windows l'installe
  sans avertissement, et ses mises à jour passent par le Store.
- **Windows : l'antivirus signalait Piston comme un virus après l'installation** (fausse alerte). L'application
  embarque maintenant le Python de python.org, signé par la Python Software Foundation, au lieu d'un Python non
  signé ; les notifications passent par l'API de Windows au lieu d'un PowerShell caché ; le redémarrage qui finit
  l'activation de WSL passe par l'API de Windows au lieu de `shutdown.exe`. Rien ne change à l'usage : aucune
  fenêtre de terminal ne s'ouvre, les notifications et le redémarrage se présentent comme avant.
- **Windows : la machine virtuelle n'était jamais « prête »** : le lancement échouait au bout d'une minute (« le travailleur ne répond pas sur le
  port 8776 »). Deux causes : WSL arrêtait le travailleur dès la fin de la commande qui le lançait, et le dossier
- **Signalements refusés (« le serveur des signalements l'a refusé (301) »)** : le site du projet redirigeait
  l'adresse du relais. Le relais a une nouvelle adresse ; l'ancienne y mène encore, pour les versions déjà
  installées.
- **Windows : « Le superviseur de l'application s'est arrêté (code 1) » sur certains PC d'entreprise** :
  l'application lisait les réglages réseau de l'ordinateur (proxy, certificats) et s'arrêtait au lancement quand
  ils étaient inutilisables pour elle (proxy SOCKS, fichier de certificats introuvable). Les échanges internes à
  l'application (tableau de bord, machine virtuelle) ignorent maintenant ces réglages et ne passent plus par le
  proxy de l'entreprise ; les accès à Internet le suivent quand il est utilisable, et s'en passent sinon.
- **Un superviseur qui ne démarre pas le dit** : au lieu de s'arrêter sur un simple « code 1 », il affiche l'erreur,
  en écrit le détail dans `logs/superviseur.log`, et « Réessayer » relance son démarrage. Une erreur plus grave
  (Python incomplet, module manquant) est écrite dans `logs/superviseur-erreurs.log`, dont l'écran donne la
  dernière ligne, sous Windows comme sur Mac.
- **Fermeture de l'application en erreur** : le superviseur se terminait sur une erreur fatale de Python (« could
  not acquire lock for <_io.BufferedWriter name='<stdout>'> », code 134 sur Mac) au lieu de sortir proprement. Il
  libérait la fin avant d'avoir fini d'écrire « fin » à l'enveloppe ; désormais « fin » part d'abord, une seule fois,
  et plus rien n'est écrit ensuite. Un SIGTERM pendant la fermeture en attend la fin, et une enveloppe morte (sortie
  qui n'est plus lue) ne fait plus échouer la sortie (code 120).

## 0.7.4 — 2026-12-14 (version d'essai)

### Corrigé

- **Connexion à l'IA : « Ouvrir la page de connexion » sans effet sur certains Mac** : le lien partait bien vers
  macOS, mais aucune page ne s'affichait. La modale de connexion a maintenant « Copier le lien » : l'adresse se
  colle à la main dans le navigateur, sur Mac comme sur Windows. Sur Mac, chaque lien ouvert hors de
  l'application est noté dans `logs/liens.log` (le site seul, jamais l'adresse entière) avec l'application qui
  l'a reçu, ou l'erreur, pour comprendre un lien qui « ne fait rien ».

## 0.7.3 — 2026-12-12 (version d'essai)

### Corrigé

- **Windows : la machine virtuelle n'était jamais « prête »** : le lancement échouait au bout d'une minute
  (« le travailleur ne répond pas sur le port 8776 »). Deux causes : WSL arrêtait le travailleur dès la fin de la commande qui le lançait, et le dossier
  des journaux, créé par l'administrateur de la machine virtuelle, refusait au travailleur d'y écrire son journal,
  si bien qu'il ne démarrait même pas. Le travailleur, l'écran, Chrome et leurs relais partent maintenant dans leur
  propre session, et les journaux appartiennent au compte qui les écrit.
- **Windows : le travailleur semblait toujours périmé** : l'ordinateur et la machine virtuelle ne calculaient pas la
  même empreinte du code (ordre des fichiers différent selon la casse) ; chaque tâche confiée à l'IA relançait le
  travailleur et coupait ce qu'il faisait.
- **Lancement du travailleur en échec** : au lieu d'un « ne répond pas » générique, le message dit ce que l'hôte a
  reçu au dernier essai et ce qu'en voit la machine virtuelle (travailleur arrêté, vivant sans écoute, joignable
  dans la VM mais pas depuis l'ordinateur, réponse en erreur). Le détail et la fin du journal du travailleur,
  nettoyée, vont dans `logs/vm.log`. Le message indique le vrai journal, `partage-vm/logs/travailleur.log`.
- **Journal de connexion à l'IA** : seuls les noms de paramètres OAuth connus sont écrits ; les autres sont
  comptés, jamais recopiés.

## 0.7.2 — 2026-12-11 (version d'essai)

### Ajouté

- **Windows : préparer le PC depuis l'application** : quand WSL manque, l'écran de démarrage propose « Préparer
  ton PC » au lieu d'une relance vouée à l'échec. Windows demande l'accord de la personne, active WSL, puis
  « Redémarrer maintenant » redémarre le PC et Piston se rouvre seul. Plus aucune commande à taper. Un
  redémarrage déjà attendu par Windows est reconnu, et la virtualisation coupée dans le BIOS est expliquée.

### Modifié

- **Signaler** : le signalement s'ouvre dans une fenêtre au centre, sur un fond assombri, au lieu d'un volet à
  droite. « Signaler le problème », sous une erreur du système (démarrage de la machine virtuelle en échec), ne
  demande plus qu'une note, facultative, puis « Envoyer » : le titre vient de l'erreur et le diagnostic part
  avec, anonymisé.

### Corrigé

- **Windows : erreurs de WSL** : l'écran ne montre plus la sortie brute de `wsl.exe` (code d'erreur, lien
  GitHub de Microsoft), qui débordait de son cadre et commençait au milieu d'un mot : une phrase simple, et le
  détail dans `logs/vm.log`. Le texte d'une erreur reste dans sa carte.
- **Conditions d'utilisation** : elles ne sont plus redemandées juste après avoir été acceptées sous Windows
  (profil momentanément illisible pendant son remplacement), et elles passent avant toute page, pas seulement
  avant « Aujourd'hui » : l'accueil ne se fait plus avant elles.
- **Démarrage de la machine virtuelle** (retours des premiers testeurs sous Windows) : la barre ne se fige plus
  à 95 % quand une étape dure plus que prévu ; l'écran le dit (« prend plus de temps que prévu »), puis propose
  « Arrêter et relancer » si l'étape semble bloquée. Un échec nomme l'étape en cause et propose « Relancer le
  démarrage », sur l'écran de démarrage comme dans le bandeau des pages : le profil, la base et les dossiers
  restent, et ce qui est déjà installé n'est pas refait. Une première installation interrompue reprend à
  l'étape « Système ». `logs/vm.log` note chaque étape et sa durée.
- **Windows** : la distribution WSL est gardée allumée dès l'allumage, pendant tout le démarrage : il ne faut
  plus garder de terminal ouvert pour que le premier démarrage aboutisse. Un premier démarrage long (PC ou
  réseau lents) n'est plus coupé au bout d'une heure, et un démarrage relancé attend qu'apt se libère au lieu
  d'échouer.
- **Signaler** : le diagnostic joint dit la version du système et, pour la machine virtuelle, l'hyperviseur,
  l'étape, les durées et l'erreur du dernier démarrage, anonymisés et montrés avant l'envoi.
- **Windows : installateur** : la publication vérifie la signature Authenticode (une signature absente ou
  invalide l'arrête quand la signature est configurée) et publie la somme SHA-256 à côté de l'installateur.
- **Connexion à l'IA** : « Réessayer » ouvre une vraie nouvelle tentative, avec un lien et un champ vides. Une
  réponse en retard ou la fin d'un essai annulé n'écrase plus l'essai suivant, et un code collé ne part que
  vers la tentative pour laquelle il a été obtenu. L'adresse de connexion ne s'affiche qu'une fois reçue en
  entier. Un code refusé, une connexion arrêtée avant le code et un code non transmis donnent chacun leur
  message. `logs/connexion.log` note les étapes de chaque tentative (versions de Piston et de Claude Code,
  forme de l'adresse et du code), sans jamais le code, un jeton ni l'adresse complète.

## 0.7.1 — 2026-12-11 (version d'essai)

### Corrigé

- **Premier lancement** : après avoir accepté les conditions d'utilisation, l'application ouvrait directement
  « Aujourd'hui », sans l'assistant de bienvenue ni la préparation de la machine virtuelle. L'assistant revient.
- **Windows : connexion à l'IA** : la modale restait sur « Préparation de la connexion… » ; l'adresse de
  connexion n'arrivait jamais, et le code collé n'atteignait pas le moteur. Le Chrome de la machine virtuelle ne
  s'ouvre plus non plus en fenêtre sur le bureau.
- **Windows** : un installateur construit sans la clé de signature des mises à jour ne démarrait pas.

## 0.7.0 — 2026-12-10 (version d'essai)

### Ajouté

- **Un nouveau modèle de CV s'applique aux dossiers déjà écrits** : choisir un autre modèle (ou importer le
  tien) remet en page, en arrière-plan, le Word et le PDF de tous les dossiers dont la candidature n'est pas
  partie. Sans IA : le texte ne change pas. Les contrôles sont refaits (un modèle plus aéré peut faire passer
  le CV à trois pages : le dossier passe « à revoir »), et une notification dit quand c'est fait. Un CV envoyé
  reste celui qui est parti.
- **Signaler une erreur ou une idée**, de n'importe quelle page (« Signaler », en bas du menu ; un bouton rond
  dans les écrans sans menu) : une erreur, une amélioration ou une question, sur toute la page ou sur un élément
  précis, choisi d'un clic sur la page. L'application y joint la page ouverte, les messages d'erreur relevés
  pendant la session et sa version, anonymise le tout sur l'ordinateur (nom, coordonnées, ville, postes,
  employeurs et annonces deviennent des balises), te montre ce qui part (« Voir ce qui part »), puis l'envoie : le
  serveur du projet le publie dans son suivi public sur GitHub, sans que tu aies besoin d'un compte, et te donne son
  lien. Une capture de la page, redessinée et anonymisée (textes de contenu en barres, champs vides, l'élément
  encadré), s'affiche dans le formulaire et part avec le signalement si tu la joins. L'accord est demandé une fois,
  et se retire sur la page Confidentialité.
- **Relais des signalements** (`services/relais-signalements`, PHP) : à déposer sur le site du projet, avec un
  jeton GitHub limité aux issues du dépôt ; il vérifie la capture, neutralise les mentions et limite les envois.
  Une action GitHub (`signalements.yml`) pose l'étiquette selon le genre du signalement.
- **Conditions d'utilisation** : nouveau point 7, « Signalements » ; elles sont à accepter de nouveau.
- **Ton propre modèle de CV** (Réglages › Personnalisation du CV) : l'un des cinq modèles s'exporte en Word,
  rempli d'un CV d'exemple qui montre chaque style ; retouché dans Word, il s'importe et devient un sixième
  choix, « Ton modèle ». Le Word des CV garde ses styles, ses marges, son en-tête et son pied de page ; le PDF
  en reprend la police, les tailles, les couleurs, le filet des sections et les marges. Un fichier qui ne peut
  pas servir est refusé sans rien changer ; un style absent est remplacé par un voisin. Le modèle est effacé
  avec tes données.
- **Retouches du CV et de la lettre** (onglet Dossier) : tu sélectionnes un passage dans l'aperçu, PDF ou
  Word, et tu le commentes, ou tu fais un commentaire général. Chaque commentaire part aussitôt dans la colonne
  de droite : l'IA les traite un par un, les autres attendent leur tour, et tu vois celui en cours travailler ;
  un résultat qui arrive remonte en tête, non lu, et la page se met à jour seule (jamais pendant une saisie).
  L'IA ne touche qu'à ce que tu as commenté, sans rien inventer, et dit ce qu'elle a changé et ce qu'elle a
  refusé. Revenir sur une retouche ne défait qu'elle, même si d'autres sont passées depuis ailleurs dans le
  document.
  L'application vérifie l'écart réel, les passages cités et les contrôles du dossier avant et après ; tu
  gardes la retouche ou reviens à la version d'avant. Chaque retouche est journalisée, et la préférence qu'elle
  révèle, si tu la retiens, s'applique à tes dossiers suivants (Réglages › Préférences d'écriture).
- **Mots-clés du poste en gras dans le CV** : dans le profil et les puces d'expérience, l'IA met en gras les
  termes qui répondent le plus directement à l'annonce, sous sa forme exacte (au plus deux par puce, trois dans
  le profil, jamais une phrase entière) ; un recruteur qui ne lit que le gras voit pourquoi le profil convient.
  Le Word retire le gras en trop. La mesure des mots-clés n'en dépend pas.
- **Intitulés accordés** : le titre du CV et les postes occupés s'écrivent au féminin, au masculin ou en forme
  neutre selon la civilité du profil, désormais demandée à l'accueil (« Cheffe de projet », « Projektleiterin ») ;
  la lettre s'accorde de même. Sans civilité, rien ne change.
- **Consommation de l'IA** (Réglages › Services connectés) : les jetons que l'IA a lus et écrits pour toi,
  aujourd'hui, sur 7 et sur 30 jours, puis par tâche (évaluation, dossiers, retouches…) et par modèle. Chaque
  appel réussi est noté dans la base, sans le message ni la réponse.

### Modifié

- **Typographie des modèles plus petite** : les cinq modèles de CV et la lettre perdent deux points partout
  (texte, nom, titres de section et de poste), dans le Word comme dans le PDF. Le texte courant va de 7,5
  (Compact) à 8,5 points.
- **Notifications de Piston** : sur Mac, ce sont maintenant de vraies notifications de macOS, au nom et à
  l'icône de Piston (autorisation demandée au premier lancement). Sur Mac comme sous Windows, un clic ouvre
  l'application à la bonne page (le dossier prêt, l'annonce, « Navigateur »…), même si elle était fermée. La fenêtre « Plus tard / Ouvrir l'application » disparaît :
  ce qui demande une action (te connecter, relire un formulaire) arrive en une seule notification, avec son
  bouton.
- **Onglet Analyse de l'annonce**, entre Adéquation et Sources : les contrôles du dossier et ses pièces écrites
  (analyse de l'annonce, CV, lettre, envoi) y passent, et l'onglet Dossier garde les documents, les retouches
  et les mots-clés. Un dossier « à revoir » mène aux contrôles d'un clic.
- **Langue des conditions d'utilisation** : une liste déroulante qui montre la langue lue, à gauche du bouton
  « Signaler » avant l'acceptation, à droite du titre ensuite ; elle remplace les trois onglets.

### Corrigé

- **« Refaire » met à jour le dossier sans le réécrire** : un dossier refait repartait de zéro, avec un autre
  contenu, et perdait ce que tu avais demandé sur son CV ou sa lettre. Il part maintenant de la version
  d'avant : l'IA garde ses choix, ses formulations et ses puces, et ne change que ce que les règles actuelles
  exigent (format, longueur, puces manquantes) ; le Word et le PDF prennent le modèle de CV choisi. La version
  d'avant reste dans le dossier (`CV.avant-refaire.md`…).
- **Les retouches ne se perdent plus** : celles du dossier (gardées, ou encore à valider) sont redonnées à
  l'IA à chaque nouvelle écriture : dossier refait, CV raccourci, mots-clés ajoutés ; les faits que tu y as
  apportés comptent comme vrais. Les retouches encore à valider deviennent gardées, puisque la nouvelle
  version les reprend ; une retouche annulée ne revient pas.
- **CV plus étoffé** : chaque poste récent, et tout poste qui sert l'annonce, porte trois à quatre
  réalisations quand ton parcours en a autant. Pour tenir sur deux pages, la place se gagne d'abord sur les
  postes anciens ou menés en parallèle, jamais en vidant les postes récents ; le second raccourci ne coupe
  plus le double de ce qui dépasse (un CV de trois pages pouvait finir sur une et demie).
- **Un dossier en préparation reprend à la réouverture** : quitter l'application pendant qu'un dossier se
  prépare ne le laisse plus « interrompu ». À la réouverture, il attend que l'IA soit prête (la machine
  virtuelle redémarre) puis repart là où il s'était arrêté : les pièces déjà écrites sont gardées, seules les
  suivantes s'écrivent, et une notification dit quand il est prêt. Une révision du CV interrompue est rendue et
  contrôlée telle qu'elle était. Un dossier que le passage du matin prépare déjà n'est pas lancé deux fois.
- **Mots-clés de l'annonce plus précis** (onglet Dossier) : les termes ne contiennent plus de « nbsp » ni
  d'autres entités HTML, et l'apostrophe changée en tiret (« l-Unité ») ou la ligature (« œuvre ») ne donne plus
  de mots tronqués. Ne comptent plus : les noms de personnes à contacter, les sigles et noms des services qui
  recrutent, la présentation de l'employeur, ses avantages, le calendrier et la façon de postuler, ni les mots
  vagues (« équivalent », « vie », « expérience professionnelle »). Un même terme au singulier et au pluriel ne
  compte qu'une fois, et les termes de plusieurs mots passent devant les mots seuls. Les dossiers existants sont
  remesurés à l'affichage.
- **Courrier des employeurs : la candidature se cherche dans la liste** : le choix de la candidature à laquelle
  répond un courrier est une liste déroulante avec recherche intégrée, comme dans le profil ; on tape quelques
  lettres (dans n'importe quel ordre) et la liste garde ses groupes « Les plus probables » et « Autres
  candidatures ». Elle remplace le champ de recherche séparé et la liste native, illisible dans l'application Mac.

## 0.6.0 — 2026-12-01 (version d'essai)

### Ajouté

- **Piston pour Windows** (en essai, à éprouver sur un PC) : la même application, avec une enveloppe à elle
  (fenêtre, icône de la zone de notification et son menu, ouverture à la connexion, mises à jour), une machine
  virtuelle WSL2 dédiée et durcie (ni disques de Windows, ni programmes Windows, compte sans sudo, Chrome isolé
  du réseau de Windows), la dictée sur l'ordinateur (whisper.cpp), Outlook classique pour les réponses des
  employeurs et le gestionnaire d'identification pour le jeton Apify. Voir `plateformes/windows/README.md`.
- **Personnalisation du CV** (Réglages › Toi) : cinq modèles de mise en page (Classique, Moderne, Exécutif,
  Compact, Épuré), tous lisibles par les logiciels de tri (une colonne, ni tableau ni image, intitulés usuels,
  polices courantes), avec l'aperçu d'un CV d'exemple. Le Word et le PDF des CV suivants prennent le modèle
  choisi ; la lettre ne change pas.
- **Bandeau « même employeur »** : dans le détail d'une annonce et sur sa carte de tri, les autres annonces
  auxquelles tu as déjà dit oui chez le même employeur, chacune avec son lien et son statut. Les annonces
  anonymes (« Entreprise confidentielle ») ne sont rapprochées de rien.
- **Aperçu des PDF page par page**, avec une pagination ; l'aperçu d'un Word prend la hauteur de son contenu.

### Modifié

- **Un seul dépôt pour tous les systèmes** : l'enveloppe Mac est dans `plateformes/macos/`, le code commun
  ne dépend plus d'aucun système, et l'application Mac passe par le même superviseur que Windows (tableau de
  bord, échéances, machine virtuelle, fermeture). Rien ne change à l'usage.
- La machine virtuelle s'installe aussi en amd64 (PC) ; les stratégies de Chrome se posent comme root, à part
  du lancement du travailleur.
- **Les bandeaux d'information et d'alerte flottent** en haut à droite, par-dessus l'interface, sans rien
  pousser ; chacun a sa croix et reste fermé le temps de la session.

### Corrigé

- **Preuve Job-Room** : le lien de l'annonce est mis au format accepté par Job-Room (https, sans paramètres de
  suivi ni ancre) ; il était refusé avec « Veuillez saisir le lien dans le format correct ».
- **Date des lettres en décembre, février et août** : la ligne « …, le 1er décembre 2026 » n'était pas
  reconnue (mois accentué), et la lettre n'était plus redatée.
- **Deux dossiers en même temps** : le second n'échoue plus sur « database is locked » (la base n'est plus
  tenue pendant les appels à l'IA ni pendant le raccourcissement du CV).

## 0.5.1 — 2026-11-26 (version d'essai)

### Corrigé

- **Aujourd'hui tient dans la fenêtre** : la page ne défile plus en entier, le menu reste en place, et la liste
  défile seule quand elle dépasse la fenêtre, comme le détail à droite. Plus de bande noire ou blanche en haut :
  chaque colonne monte jusqu'en haut de la fenêtre avec sa couleur.

### Modifié

- **Offres et Candidatures reviennent en tableaux**, comme en 0.4.0. Seule la page Aujourd'hui garde la liste et
  le détail côte à côte.

## 0.5.0 — 2026-11-26 (version d'essai)

### Modifié

- **Aujourd'hui, Offres et Candidatures en deux volets** : la liste à gauche, et le détail de la ligne choisie à
  droite, sans changer de page. Un clic sur une annonce ouvre son dossier, son adéquation, ses sources et son
  journal ; un courrier d'employeur à classer s'ouvre de la même façon. Sur une fenêtre étroite, la liste et le
  détail se suivent, avec un retour vers la liste.
- **Le dossier d'abord** : quand une annonce a un dossier, son onglet vient en premier et s'ouvre par défaut.
- Les boutons d'une annonce (réévaluer, recharger l'original, refaire le dossier, mots-clés) ramènent là où tu étais.

### Ajouté

- **Conditions d'utilisation**, en français (le texte qui fait foi), en anglais et en allemand : à accepter une fois
  avant de commencer (et à chaque nouvelle version du texte), puis consultables dans Réglages › Application et
  depuis la page Confidentialité.

## 0.4.0 — 2026-11-26 (version d'essai)

Première version signée et notarisée par Apple. Si tu as la 0.3.1, télécharge celle-ci une fois à la
main et remplace l'ancienne dans Applications : tes données sont gardées. Les suivantes arriveront
toutes seules.

### Ajouté

- **Mises à jour** : l'application vérifie une fois par jour s'il existe une nouvelle version, te montre
  ses nouveautés et propose de l'installer, puis se relance. « Rechercher les mises à jour… » est dans le
  menu Piston et dans celui de la barre des menus, où tu peux couper la vérification quotidienne.
- **Confidentialité** : la page dit ce que la vérification des mises à jour envoie (le numéro de version,
  rien de ton profil).

### Modifié

- **Ouverture sans détour** : l'application est signée Developer ID et notarisée ; macOS l'ouvre sans
  passer par Réglages Système › Confidentialité et sécurité.
- **Installation** par une image disque : glisser Piston dans Applications.
- **Le menu latéral revient** dans la fenêtre de l'application, à la place de la barre latérale et de la
  barre d'outils du Mac.
- **Tant que ton parcours et ce qui compte pour toi manquent**, le tri des annonces ne s'affiche pas :
  l'accueil t'invite d'abord à les remplir.

## 0.3.1 — 2026-11-25 (version d'essai)

À essayer sur un Mac neuf ou un compte neuf : il faut au moins 15 Go libres pour créer la machine
virtuelle. Pour repartir de zéro, voir « Désinstaller » dans le README.

### Ajouté

- **Écran de bienvenue** à la première ouverture, avant l'assistant : ce que fait l'application,
  comment elle protège tes données, et la préparation de la machine virtuelle qui se fait pendant ce
  temps. Ta recherche et tes sources se règlent sans l'attendre.
- **Barre d'avancement** du démarrage de la machine virtuelle (page `/demarrage`) : les étapes, un
  pourcentage et le temps qui reste, estimé d'après la durée de chaque étape la dernière fois.
- Après « Continuer sans attendre », un **bandeau** en haut des pages suit l'avancement et dit quand
  la machine virtuelle est prête.
- **Place sur le disque vérifiée** avant de créer la machine virtuelle (15 Go libres), de la démarrer
  et de connecter l'IA (3 Go) : un disque plein le dit en clair, avec la place qui reste, au lieu de
  « /bin/bash: Input/output error ».
- **Journal des connexions à l'IA** : une connexion ratée laisse sa sortie entière dans
  `logs/connexion.log`, sans les adresses de connexion ; l'écran n'en montre que la dernière ligne.
- **Désinstaller** (README) : ce que la corbeille ne retire pas (la machine virtuelle, les données, le
  cache de Lima) et comment l'effacer.

### Modifié

- Pendant le démarrage, ce qui demande l'IA le dit clairement (« la machine virtuelle démarre encore,
  42 %… ») au lieu d'une panne ; la connexion à l'IA attend que la machine soit prête, et l'étape
  « Ton IA » de l'assistant montre l'avancement au lieu de boutons qui échoueraient.
- L'écran d'attente natif du démarrage est remplacé par la page `/demarrage` du tableau de bord.
- **Pages plus rapides** : Aujourd'hui, IA, Connecteurs et Santé n'attendent plus la machine virtuelle
  (une à trois secondes à chaque ouverture). L'état des moteurs d'IA et de la VM est gardé en mémoire et
  relu en arrière-plan (`web/etat_distant.py`) ; la machine virtuelle interroge ses moteurs en même temps
  plutôt que l'un après l'autre.
- Les lettres des dossiers sont mises à la date du jour par l'échéance quotidienne (`echeances.py`) :
  l'onglet Dossier n'attend plus le PDF de la VM à sa première ouverture de la journée. Un PDF que la VM
  n'a pas pu faire est refait à la lecture suivante.
- Les polices (Quicksand, Nunito Sans, licence OFL) sont servies par l'application : plus aucune requête
  vers Google à l'ouverture d'une page. Feuille de style, scripts et polices restent en cache.

## 0.3.0 — 2026-11-25 (version d'essai)

Première version construite pour être essayée hors du poste de développement.

### Ajouté

- **Plusieurs moteurs d'IA** : Codex, Antigravity CLI et Grok Build en plus de Claude Code, tous
  dans la machine virtuelle et connectés à l'abonnement de la personne. Un seul à la fois ; la
  déconnexion se fait depuis la page IA.
- **Écran d'attente au démarrage** de la machine virtuelle, avec ses étapes, et « Continuer sans
  attendre ». À la fermeture, la VM s'éteint d'abord ; un passage en cours reprend au lancement
  suivant.
- **Adéquation par catégorie** : compétences, expérience, formation et langues, chacune notée sur
  100, avec les atouts et les écarts.
- **Oui, peut-être, non** : l'avis de l'IA sur chaque annonce, avec les raisons pour, contre, et ce
  qui doit faire trancher. Tri en mode concentré des annonces à trancher, affiché à l'ouverture.
- **Pré-tri en trois passes** : deux de règles, puis l'IA dit si le métier est dans, à la limite ou
  hors des postes visés. Les écartées limites restent visibles et réversibles.
- **Recherche déduite du profil** : postes recherchés, cantons et niveau visé suffisent ; les
  requêtes de chaque source s'en déduisent. Postes proposés par l'IA d'après le parcours.
- **Examen d'une source par l'IA** : conditions générales, robots.txt, API publique, serveur MCP ;
  l'accès conseillé est vérifié par Python et rien ne se branche sans la personne.
- **Annonce en onglets** (Adéquation, Dossier, Sources, Journal, Entretien) et « Postuler sur le
  site », qui ouvre le formulaire officiel et prépare les fichiers à joindre.
- **Ce qui compte pour toi** en questionnaire, une question à la fois ; profil avec formation et
  langues ; export et import du parcours en JSON.
- **Menu latéral**, page Réglages, volet de notifications des passages.

### Modifié

- L'application s'appelle **Piston**, avec sa charte (couleurs, polices, icône).
- Les sessions de l'IA n'ont plus que les deux serveurs MCP de l'application : ni terminal, ni
  fichiers.
- Le code de la VM n'est réinstallé que s'il a changé.
- Le tableau de bord exige son jeton pour toute requête, même locale.
- Revue de design : contraste en mode sombre (AA), un seul bouton principal par écran, statuts
  lisibles sans la couleur.
- Un lien d'annonce est vérifié (https, domaine complet) avant tout ajout.

### Retiré

- **Preuves Job-Room** : hors de cette version. L'option reste éteinte ; le code est gardé pour une
  version suivante.
- « Remplir avec Claude » et la page Fonctions.

### Limites connues

- Mac Apple silicon et macOS 14 ou plus seulement.
- Signature locale, sans notarisation : au premier lancement d'une copie téléchargée, macOS la
  bloque ; l'autoriser dans Réglages Système › Confidentialité et sécurité.
- Le premier démarrage télécharge et installe la machine virtuelle (Ubuntu, Chrome, Node.js, les
  moteurs) : compter plusieurs minutes et quelques gigaoctets.
- Codex, Antigravity et Grok sont couverts par les tests sans être lancés : à considérer comme
  expérimentaux tant qu'un vrai passage n'a pas été fait avec chacun.
- Gmail et Indeed ne fonctionnent qu'avec Claude.

### Journaux à joindre en cas de problème

Les dossiers `logs/` et `partage-vm/logs/` de `~/Library/Application Support/Recherche emploi`,
en particulier `travailleur.log`, `chrome.log`, `ecran.log` et le dossier `latest` (dernier passage).
Ils peuvent contenir des titres d'annonces et des noms d'employeurs : les relire avant de les
envoyer.

## 0.2.0 — 2026-11-09

Application Mac générique et autoportante : Python, dépendances et Lima embarqués ; Claude Code et
Chrome dans la machine virtuelle ; données dans `~/Library/Application Support/Recherche emploi`.
