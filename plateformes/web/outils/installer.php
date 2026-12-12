<?php
// Crée les tables (sans rien effacer) : php outils/installer.php

declare(strict_types=1);

require __DIR__ . '/../serveur/amorce.php';

use Piston\Base;
use Piston\Config;

if (PHP_SAPI !== 'cli') {
    exit(1);
}
$config = Config::charger(getenv('PISTON_CONFIG') ?: __DIR__ . '/../config.php');
Base::installer(Base::ouvrir($config->get('base')), __DIR__ . '/../sql/schema.sql');
echo "Tables prêtes.\n";
