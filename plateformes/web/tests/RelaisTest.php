<?php

declare(strict_types=1);

use Piston\ErreurApi;
use Piston\Relais;

return [
    'relaie une recherche Job-Room (POST JSON) et rend x-total-count' => function (): void {
        $b = new Banc();
        $b->creer();
        $b->reponsesRelais[] = ['statut' => 200, 'entetes' => ['content-type' => 'application/json', 'x-total-count' => '3', 'set-cookie' => 'suivi=1'], 'corps' => '[]'];
        $url = 'https://www.job-room.ch/jobadservice/api/jobAdvertisements/_search?page=0&size=50';
        $rep = $b->appel('POST', '/api/relais', ['methode' => 'POST', 'url' => $url, 'json' => ['keywords' => ['chef'], 'cantonCodes' => ['VD']]]);
        egal(200, $rep->statut);
        egal(['statut' => 200, 'entetes' => ['content-type' => 'application/json', 'x-total-count' => '3'], 'corps' => '[]'], $rep->corps, 'aucun cookie du site ne revient');
        [$m, $u, $c, $e, $ip] = $b->appels[0];
        egal(['POST', $url, '198.51.100.10'], [$m, $u, $ip]);
        egal('{"keywords":["chef"],"cantonCodes":["VD"]}', $c);
        egal(['Accept', 'Content-Type'], array_keys($e), 'ni cookie ni en-tête de la personne transmis');
    },

    'hôtes permis : exacts et sous-domaines déclarés seulement' => function (): void {
        $r = new Relais(config_test());
        foreach (['www.jobup.ch', 'acme.recruitee.com', 'acme.wd3.myworkdayjobs.com'] as $h) {
            vrai($r->hotePermis($h), $h);
        }
        foreach (['jobup.ch', 'recruitee.com', 'evil.com', 'www.jobup.ch.evil.com', 'evilrecruitee.com', '127.0.0.1', '[::1]', 'localhost', ''] as $h) {
            vrai(!$r->hotePermis($h), $h);
        }
    },

    'adresses refusées : http, port, identifiants, hôte non permis' => function (): void {
        $b = new Banc();
        $b->creer();
        foreach ([
            'http://www.jobup.ch/', 'https://www.jobup.ch:8443/', 'https://user:pw@www.jobup.ch/',
            'https://evil.com/', 'file:///etc/passwd', 'https://169.254.169.254/latest/meta-data', 'gopher://www.jobup.ch',
        ] as $url) {
            egal(403, $b->appel('POST', '/api/relais', ['url' => $url])->statut, $url);
        }
        egal([], $b->appels, 'aucune requête partie');
    },

    'hôte permis mais résolu en adresse privée : refusé' => function (): void {
        foreach (['10.0.0.5', '127.0.0.1', '192.168.1.1', '169.254.169.254', '::1'] as $ip) {
            $r = new Relais(config_test(), null, static fn (): array => [$ip]);
            try {
                $r->verifierAdresse('https://www.jobup.ch/');
                throw new EchecTest("$ip acceptée");
            } catch (ErreurApi $e) {
                egal('hote_injoignable', $e->cle, $ip);
            }
        }
    },

    'redirection suivie vers un hôte permis, refusée ailleurs' => function (): void {
        $b = new Banc();
        $b->creer();
        $b->reponsesRelais = [
            ['statut' => 301, 'entetes' => ['location' => '/fr/emplois/'], 'corps' => ''],
            ['statut' => 200, 'entetes' => ['content-type' => 'text/html'], 'corps' => '<p>ok</p>'],
        ];
        $rep = $b->appel('POST', '/api/relais', ['url' => 'https://www.jobup.ch/emplois']);
        egal('<p>ok</p>', $rep->corps['corps']);
        egal('https://www.jobup.ch/fr/emplois/', $b->appels[1][1]);
        $b->reponsesRelais = [['statut' => 302, 'entetes' => ['location' => 'https://evil.com/'], 'corps' => '']];
        egal(403, $b->appel('POST', '/api/relais', ['url' => 'https://www.jobup.ch/x'])->statut);
    },

    'trop de redirections : 502' => function (): void {
        $b = new Banc();
        $b->creer();
        $b->reponsesRelais = array_fill(0, 5, ['statut' => 302, 'entetes' => ['location' => '/boucle'], 'corps' => '']);
        egal(502, $b->appel('POST', '/api/relais', ['url' => 'https://www.jobup.ch/boucle'])->statut);
    },

    'méthodes et corps contrôlés' => function (): void {
        $b = new Banc();
        $b->creer();
        egal(400, $b->appel('POST', '/api/relais', ['methode' => 'DELETE', 'url' => 'https://www.jobup.ch/'])->statut);
        egal(400, $b->appel('POST', '/api/relais', ['methode' => 'GET', 'url' => 'https://www.jobup.ch/', 'json' => ['a' => 1]])->statut);
        $gros = (new Banc(['relais' => ['corps_max' => 10]]));
        $gros->creer();
        egal(413, $gros->appel('POST', '/api/relais', ['methode' => 'POST', 'url' => 'https://www.jobup.ch/', 'json' => ['a' => str_repeat('x', 20)]])->statut);
    },

    'relais réservé aux comptes connectés' => function (): void {
        $b = new Banc();
        egal(401, $b->appel('POST', '/api/relais', ['url' => 'https://www.jobup.ch/'])->statut);
    },

    'adresse relative résolue' => function (): void {
        egal('https://a.ch/x/y', Relais::absolue('https://a.ch/x/z', 'y'));
        egal('https://a.ch/y', Relais::absolue('https://a.ch/x/z', '/y'));
        egal('https://b.ch/y', Relais::absolue('https://a.ch/x', '//b.ch/y'));
    },
];
