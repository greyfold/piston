<?php
/*
 * Configuration du relais des signalements : à copier en config.php (à côté d'index.php, fermé au web par le
 * .htaccess) ou ailleurs, hors du site, en le nommant dans la variable d'environnement PISTON_RELAIS_CONFIG.
 * Ne jamais versionner config.php : il porte le jeton GitHub.
 */
return [
    // Jeton GitHub « fine-grained » : ce seul dépôt, permission « Issues : Read and write », rien d'autre.
    'jeton' => 'github_pat_À_REMPLACER',
    // Le dépôt où les issues sont publiées (« propriétaire/nom »).
    'depot' => 'proprietaire/depot',
    // Une longue chaîne au hasard (par exemple : php -r "echo bin2hex(random_bytes(32));") : l'empreinte des
    // adresses IP, pour les limites, n'en garde rien de lisible.
    'sel' => 'À_REMPLACER',
    // Au plus tant de signalements par adresse IP (par heure, par jour), et en tout par jour.
    'limites' => ['heure' => 5, 'jour' => 20, 'total_jour' => 200],
    // Facultatif : où garder les limites (fermé au web) et les captures (servies par le web), et l'adresse
    // publique des captures. Par défaut : les dossiers « donnees » et « captures » à côté d'index.php.
    // 'donnees' => '/chemin/hors/du/site/piston-signalements',
    // 'captures' => __DIR__ . '/captures',
    // 'adresse_captures' => 'https://exemple.ch/piston/signalements/captures/',
];
