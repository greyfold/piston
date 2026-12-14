<?php
// Copier en `config.php` (même dossier, hors de `public/`) et remplir. Ne jamais versionner config.php.

return [
    'base' => [
        'dsn' => 'mysql:host=localhost;dbname=piston;charset=utf8mb4',
        'utilisateur' => 'piston',
        'mot_de_passe' => '',
    ],
    // 64 caractères aléatoires : openssl rand -hex 32. Le changer invalide les limites de débit
    // en cours et change les paramètres leurres des pseudonymes inconnus, rien d'autre.
    'secret' => '',
    // L'adresse publique du site, sans barre finale (comparée à l'en-tête Origin).
    'origine' => 'https://piston.exemple.ch',
    // Qui exploite ce site : montré dans les pages Conditions et Confidentialité (obligatoire pour la nLPD et
    // le RGPD). Contact : une adresse e-mail ou un formulaire ; hébergement : l'hébergeur et le pays.
    'exploitant' => [
        'nom' => '',
        'contact' => '',
        'hebergement' => '',
    ],
    // false seulement en développement local sur http://
    'cookie_securise' => true,
    // Derrière un proxy de confiance seulement : l'en-tête qui porte l'IP du visiteur.
    'ip_depuis_entete' => null,
    // Un compte sans connexion depuis ce nombre de mois est effacé (outils/purger.php).
    'inactivite_mois' => 12,
    // Limites anti-abus, à relever seulement si besoin (voir serveur/Config.php), par exemple :
    // 'limites' => ['creation' => [20, 3600]],
    // Ajouter ici les hôtes de pages carrière à relayer ; la liste remplace celle par défaut
    // (voir serveur/Config.php).
    // 'relais' => ['hotes' => ['www.job-room.ch', /* … */]],
];
