<?php

declare(strict_types=1);

use Piston\Base;
use Piston\Config;

return [
    'sans en-tête X-Piston : 403 (CSRF)' => function (): void {
        $b = new Banc();
        egal(403, $b->appel('POST', '/api/derivation', ['identifiant' => 'ami.test'], ['x-piston' => ''])->statut);
    },

    'autre origine : 403, même origine : accepté' => function (): void {
        $b = new Banc();
        egal(403, $b->appel('POST', '/api/derivation', ['identifiant' => 'ami.test'], ['origin' => 'https://evil.com'])->statut);
        egal(200, $b->appel('POST', '/api/derivation', ['identifiant' => 'ami.test'], ['origin' => 'https://piston.test'])->statut);
    },

    'plusieurs origines permises' => function (): void {
        $b = new Banc(['origine' => ['http://localhost:8790', 'http://127.0.0.1:8790']]);
        foreach (['http://localhost:8790', 'http://127.0.0.1:8790'] as $o) {
            egal(200, $b->appel('POST', '/api/derivation', ['identifiant' => 'ami.test'], ['origin' => $o])->statut, $o);
        }
        egal(403, $b->appel('POST', '/api/derivation', ['identifiant' => 'ami.test'], ['origin' => 'http://localhost:9999'])->statut);
    },

    'corps non JSON : 415 ; JSON mal formé ou liste : 400' => function (): void {
        $b = new Banc();
        egal(415, $b->appel('POST', '/api/derivation', ['identifiant' => 'ami.test'], ['content-type' => 'text/plain'])->statut);
        $req = static fn (string $corps) => $b->api->traiter(new Piston\Requete('POST', '/api/derivation', ['x-piston' => '1', 'content-type' => 'application/json'], [], $corps, '1.2.3.4'));
        egal(400, $req('{pas du json')->statut);
        egal(400, $req('["ami.test"]')->statut);
    },

    'exploitant : public, sans session, seulement les trois champs de la configuration' => function (): void {
        $b = new Banc(['exploitant' => ['nom' => 'Association Exemple', 'contact' => 'contact@exemple.ch', 'hebergement' => 'Hébergeur, Suisse', 'autre' => 'x']]);
        $rep = $b->appel('GET', '/api/exploitant');
        egal(200, $rep->statut);
        egal(['nom' => 'Association Exemple', 'contact' => 'contact@exemple.ch', 'hebergement' => 'Hébergeur, Suisse'], $rep->corps);
        egal(['nom' => '', 'contact' => '', 'hebergement' => ''], (new Banc())->appel('GET', '/api/exploitant')->corps);
    },

    'route inconnue : 404 ; hors /api : 404' => function (): void {
        $b = new Banc();
        egal(404, $b->appel('GET', '/api/inconnue')->statut);
        egal(404, $b->appel('GET', '/config.php')->statut);
    },

    'une erreur interne ne dit rien de la requête' => function (): void {
        $b = new Banc();
        $b->creer();
        $b->pdo->exec('DROP TABLE coffres');
        $journal = ini_set('error_log', tempnam(sys_get_temp_dir(), 'piston'));
        $rep = $b->appel('GET', '/api/coffre');
        ini_set('error_log', (string) $journal);
        egal([500, ['erreur' => 'interne']], [$rep->statut, $rep->corps]);
    },

    'cookie sans Secure en développement http' => function (): void {
        $b = new Banc(['cookie_securise' => false]);
        $b->creer();
        vrai(isset($b->cookies['piston_session']));
        egal(200, $b->appel('GET', '/api/compte')->statut);
    },

    'limites réglables : une limite relevée remplace la valeur par défaut, les autres restent' => function (): void {
        $b = new Banc(['limites' => ['creation' => [2, 3600]]]);
        egal(201, $b->appel('POST', '/api/comptes', ['identifiant' => 'un.compte'] + Banc::cles())->statut);
        egal(201, $b->appel('POST', '/api/comptes', ['identifiant' => 'deux.compte'] + Banc::cles())->statut);
        $rep = $b->appel('POST', '/api/comptes', ['identifiant' => 'trois.compte'] + Banc::cles());
        egal(429, $rep->statut);
        vrai(is_int($rep->corps['reessayer_dans']) && $rep->corps['reessayer_dans'] > 0, 'délai rendu au navigateur');
        egal([10, 900], $b->config->get('limites')['connexion-id'], 'les autres limites gardent leur défaut');
    },

    'configuration Docker : limites larges par IP, pas par pseudonyme' => function (): void {
        putenv('PISTON_SECRET=' . str_repeat('d', 40));
        $c = new Config(require __DIR__ . '/../docker/config.docker.php');
        putenv('PISTON_SECRET');
        egal([500, 3600], $c->get('limites')['creation']);
        egal([10, 900], $c->get('limites')['connexion-id']);
    },

    'configuration : secret obligatoire' => function (): void {
        try {
            new Config(['secret' => 'court']);
            throw new EchecTest('secret court accepté');
        } catch (InvalidArgumentException) {
        }
    },

    'configuration : la liste des hôtes du relais se remplace, ne s\'ajoute pas' => function (): void {
        $c = new Config(['secret' => str_repeat('s', 40), 'relais' => ['hotes' => ['www.jobup.ch']]]);
        egal(['www.jobup.ch'], $c->get('relais')['hotes']);
        egal(15, $c->get('relais')['delai'], 'les autres réglages du relais restent');
    },

    'schéma : traduction SQLite sans ENGINE ni AUTO_INCREMENT' => function (): void {
        $sql = Base::versSqlite((string) file_get_contents(__DIR__ . '/../sql/schema.sql'));
        vrai(!str_contains($sql, 'ENGINE') && !str_contains($sql, 'AUTO_INCREMENT'));
    },
];
