<?php
// Tâche quotidienne (cron de l'hébergeur) : php outils/purger.php
// Efface les comptes inactifs, les sessions expirées et les compteurs de débit de plus d'un jour.

declare(strict_types=1);

require __DIR__ . '/../serveur/amorce.php';

use Piston\Base;
use Piston\Comptes;
use Piston\Config;
use Piston\Limiteur;
use Piston\Sessions;

if (PHP_SAPI !== 'cli') {
    exit(1);
}
$config = Config::charger(getenv('PISTON_CONFIG') ?: __DIR__ . '/../config.php');
$pdo = Base::ouvrir($config->get('base'));
printf(
    "Comptes inactifs effacés : %d · sessions : %d · compteurs : %d\n",
    (new Comptes($pdo, $config))->purgerInactifs(),
    (new Sessions($pdo, $config))->purger(),
    (new Limiteur($pdo, $config))->purger(),
);
