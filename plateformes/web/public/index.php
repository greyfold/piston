<?php
// Point d'entrée unique de l'API. La racine du site (DocumentRoot) est ce dossier `public/` :
// `serveur/`, `sql/`, `outils/` et `config.php` restent hors d'atteinte du web.

declare(strict_types=1);

require __DIR__ . '/../serveur/amorce.php';

use Piston\Api;
use Piston\Base;
use Piston\Config;
use Piston\ErreurApi;
use Piston\Reponse;
use Piston\Requete;

ini_set('display_errors', '0');

try {
    $config = Config::charger(getenv('PISTON_CONFIG') ?: __DIR__ . '/../config.php');
    $requete = Requete::depuisGlobales($config);
    $api = new Api(Base::ouvrir($config->get('base')), $config);
    $api->traiter($requete)->envoyer();
} catch (ErreurApi $e) {
    (new Reponse($e->statut, ['erreur' => $e->cle]))->envoyer();
} catch (\Throwable $e) {
    error_log(sprintf('piston-web : %s au démarrage (%s:%d)', $e::class, $e->getFile(), $e->getLine()));
    (new Reponse(503, ['erreur' => 'indisponible']))->envoyer();
}
