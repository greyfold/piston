<?php
// Configuration du conteneur d'essai : tout vient des variables de docker-compose.yml.
// Pour la mise en ligne, utiliser config.exemple.php.

return [
    'base' => [
        'dsn' => sprintf('mysql:host=%s;dbname=%s;charset=utf8mb4', getenv('PISTON_DB_HOTE') ?: 'mariadb', getenv('PISTON_DB_NOM') ?: 'piston'),
        'utilisateur' => getenv('PISTON_DB_UTILISATEUR') ?: 'piston',
        'mot_de_passe' => getenv('PISTON_DB_MOT_DE_PASSE') ?: '',
    ],
    'secret' => getenv('PISTON_SECRET') ?: '',
    // Plusieurs origines séparées par des virgules.
    // Exemple pour essayer les pages Conditions et Confidentialité.
    'exploitant' => ['nom' => 'Exploitant de démonstration', 'contact' => 'contact@exemple.test', 'hebergement' => 'Docker sur ton ordinateur'],
    'origine' => array_map('trim', explode(',', getenv('PISTON_ORIGINE') ?: 'http://localhost:8790')),
    'cookie_securise' => getenv('PISTON_COOKIE_SECURISE') === '1',
    // En local, toutes les requêtes (navigateur, scripts d'essai) arrivent de la même IP : limites larges
    // sur ce qui se compte par IP. Celles par pseudonyme et par compte restent celles de la mise en ligne.
    'limites' => [
        'derivation' => [1000, 900],
        'creation' => [500, 3600],
        'connexion-ip' => [1000, 900],
        'recuperation-ip' => [500, 3600],
    ],
];
