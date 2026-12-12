<?php

declare(strict_types=1);

use Piston\Comptes;

return [
    'création : session ouverte, cookie __Host- HttpOnly SameSite=Strict Secure' => function (): void {
        $b = new Banc();
        $b->creer();
        $rep = $b->appel('GET', '/api/compte');
        egal(200, $rep->statut);
        egal(['identifiant' => 'ami.test', 'recuperation' => false], $rep->corps);
        $b2 = new Banc();
        $c = $b2->appel('POST', '/api/comptes', ['identifiant' => 'x.y.z'] + Banc::cles())->cookies[0];
        vrai(str_starts_with($c, '__Host-piston='), $c);
        foreach (['HttpOnly', 'SameSite=Strict', 'Secure', 'Path=/'] as $attr) {
            vrai(str_contains($c, $attr), "cookie sans $attr");
        }
    },

    'le serveur ne garde que l\'essentiel, et jamais la clé d\'accès en clair' => function (): void {
        $b = new Banc();
        $cles = $b->creer('Ami.Test');
        $ligne = $b->pdo->query('SELECT * FROM comptes')->fetch();
        egal(['id', 'identifiant', 'derivation', 'verif', 'verif_recup', 'cle_mdp', 'cle_recup', 'vu_le'], array_keys($ligne));
        egal('ami.test', $ligne['identifiant'], 'pseudonyme ramené en minuscules');
        vrai(str_starts_with($ligne['verif'], '$argon2id$'), 'clé d\'accès hachée en Argon2id');
        vrai(!str_contains(json_encode($ligne), $cles['acces']), 'clé d\'accès absente de la base');
        vrai(!str_contains(json_encode($ligne), $cles['acces_recup']), 'clé de récupération absente de la base');
        vrai((bool) preg_match('/^\d{4}-\d{2}-\d{2}$/', $ligne['vu_le']), 'date seule, sans heure');
    },

    'pseudonyme déjà pris : 409' => function (): void {
        $b = new Banc();
        $b->creer();
        $rep = $b->appel('POST', '/api/comptes', ['identifiant' => 'AMI.test'] + Banc::cles());
        egal(409, $rep->statut);
        egal('identifiant_pris', $rep->corps['erreur']);
    },

    'pseudonymes invalides refusés' => function (): void {
        $b = new Banc();
        foreach (['', 'ab', '-abc', 'a b c', 'é' . 'abc', str_repeat('a', 65), '<script>', '../../etc'] as $id) {
            $rep = $b->appel('POST', '/api/derivation', ['identifiant' => $id]);
            egal(400, $rep->statut, "pseudonyme « $id »");
        }
    },

    'clés mal formées refusées à la création' => function (): void {
        $b = new Banc();
        foreach (['acces' => 'court', 'cle_mdp' => str_repeat('a', 300), 'derivation' => ['algo' => 'x'], 'acces_recup' => 42] as $champ => $v) {
            $cles = Banc::cles();
            $cles[$champ] = $v;
            $rep = $b->appel('POST', '/api/comptes', ['identifiant' => 'champ.' . $champ] + $cles);
            egal(400, $rep->statut, $champ);
        }
    },

    'dérivation : connue pour un compte, leurre stable pour un inconnu' => function (): void {
        $b = new Banc();
        $cles = $b->creer();
        egal($cles['derivation'], $b->appel('POST', '/api/derivation', ['identifiant' => 'ami.test'])->corps['derivation']);
        $l1 = $b->appel('POST', '/api/derivation', ['identifiant' => 'personne'])->corps['derivation'];
        $l2 = $b->appel('POST', '/api/derivation', ['identifiant' => 'personne'])->corps['derivation'];
        egal($l1, $l2, 'le leurre ne change pas d\'un appel à l\'autre');
        egal(['algo', 'iterations', 'sel'], array_keys($l1), 'le leurre a la même forme qu\'un vrai compte');
        vrai($l1['sel'] !== $b->appel('POST', '/api/derivation', ['identifiant' => 'autre'])->corps['derivation']['sel']);
    },

    'connexion : bonne clé → clé du coffre ; mauvaise ou inconnu → même 401' => function (): void {
        $b = new Banc();
        $cles = $b->creer();
        $b->cookies = [];
        $ok = $b->appel('POST', '/api/session', ['identifiant' => 'ami.test', 'acces' => $cles['acces']]);
        egal(200, $ok->statut);
        egal($cles['cle_mdp'], $ok->corps['cle_mdp']);
        $faux = $b->appel('POST', '/api/session', ['identifiant' => 'ami.test', 'acces' => Banc::cles()['acces']]);
        $inconnu = $b->appel('POST', '/api/session', ['identifiant' => 'inconnu', 'acces' => $cles['acces']]);
        egal([401, 'identifiants_incorrects'], [$faux->statut, $faux->corps['erreur']]);
        egal($faux->corps, $inconnu->corps, 'rien ne distingue un pseudonyme inconnu');
    },

    'état de la session : toujours 200, ouverte ou non' => function (): void {
        $b = new Banc();
        egal([200, ['ouverte' => false]], [($r = $b->appel('GET', '/api/session'))->statut, $r->corps]);
        $b->creer();
        egal(['ouverte' => true, 'identifiant' => 'ami.test', 'recuperation' => false], $b->appel('GET', '/api/session')->corps);
        $b->cookies = ['__Host-piston' => str_repeat('A', 43)];
        egal(['ouverte' => false], $b->appel('GET', '/api/session')->corps, 'jeton inventé');
    },

    'déconnexion : la session ne vaut plus' => function (): void {
        $b = new Banc();
        $b->creer();
        $jeton = $b->cookies['__Host-piston'];
        egal(204, $b->appel('DELETE', '/api/session')->statut);
        $b->cookies = ['__Host-piston' => $jeton];
        egal(401, $b->appel('GET', '/api/compte')->statut);
    },

    'récupération : session limitée au changement de mot de passe' => function (): void {
        $b = new Banc();
        $cles = $b->creer();
        $b->cookies = [];
        $rep = $b->appel('POST', '/api/session/recuperation', ['identifiant' => 'ami.test', 'acces_recup' => $cles['acces_recup']]);
        egal(200, $rep->statut);
        egal($cles['cle_recup'], $rep->corps['cle_recup']);
        egal(true, $b->appel('GET', '/api/compte')->corps['recuperation']);
        egal(403, $b->appel('GET', '/api/coffre')->statut, 'pas de coffre en récupération');
        egal(403, $b->appel('DELETE', '/api/compte', ['acces' => $cles['acces']])->statut);
        $neuves = Banc::cles();
        $rep = $b->appel('PUT', '/api/compte/acces', array_intersect_key($neuves, array_flip(['derivation', 'acces', 'cle_mdp'])));
        egal(200, $rep->statut);
        egal(200, $b->appel('GET', '/api/coffre')->statut, 'session normale après le changement');
        $b->cookies = [];
        egal(401, $b->appel('POST', '/api/session', ['identifiant' => 'ami.test', 'acces' => $cles['acces']])->statut, 'ancien mot de passe mort');
        egal(200, $b->appel('POST', '/api/session', ['identifiant' => 'ami.test', 'acces' => $neuves['acces']])->statut);
    },

    'changer de mot de passe exige l\'ancien et ferme les autres sessions' => function (): void {
        $b = new Banc();
        $cles = $b->creer();
        $autre = $b->cookies;
        $b->cookies = [];
        $b->appel('POST', '/api/session', ['identifiant' => 'ami.test', 'acces' => $cles['acces']]);
        $neuves = Banc::cles();
        $sans = array_intersect_key($neuves, array_flip(['derivation', 'acces', 'cle_mdp']));
        egal(400, $b->appel('PUT', '/api/compte/acces', $sans)->statut, 'sans l\'ancien');
        egal(401, $b->appel('PUT', '/api/compte/acces', $sans + ['acces_actuel' => $neuves['acces']])->statut, 'mauvais ancien');
        egal(200, $b->appel('PUT', '/api/compte/acces', $sans + ['acces_actuel' => $cles['acces']])->statut);
        $b->cookies = $autre;
        egal(401, $b->appel('GET', '/api/compte')->statut, 'l\'autre appareil est déconnecté');
    },

    'nouvelle clé de récupération' => function (): void {
        $b = new Banc();
        $cles = $b->creer();
        $neuves = Banc::cles();
        $rep = $b->appel('PUT', '/api/compte/recuperation', ['acces_actuel' => $cles['acces'], 'acces_recup' => $neuves['acces_recup'], 'cle_recup' => $neuves['cle_recup']]);
        egal(200, $rep->statut);
        $b->cookies = [];
        egal(401, $b->appel('POST', '/api/session/recuperation', ['identifiant' => 'ami.test', 'acces_recup' => $cles['acces_recup']])->statut);
        egal(200, $b->appel('POST', '/api/session/recuperation', ['identifiant' => 'ami.test', 'acces_recup' => $neuves['acces_recup']])->statut);
    },

    'suppression du compte : tout part, après confirmation' => function (): void {
        $b = new Banc();
        $cles = $b->creer();
        $b->appel('PUT', '/api/coffre', ['version' => 0, 'contenu' => 'abc']);
        egal(401, $b->appel('DELETE', '/api/compte', ['acces' => Banc::cles()['acces']])->statut, 'mauvaise confirmation');
        egal(204, $b->appel('DELETE', '/api/compte', ['acces' => $cles['acces']])->statut);
        foreach (['comptes', 'coffres', 'sessions'] as $t) {
            egal(0, (int) $b->pdo->query("SELECT COUNT(*) FROM $t")->fetchColumn(), $t);
        }
        egal([], $b->cookies, 'cookie effacé');
    },

    'comptes inactifs effacés après le délai' => function (): void {
        $b = new Banc();
        $b->creer('ancien');
        $b->creer('recent');
        $b->pdo->exec("UPDATE comptes SET vu_le = '2020-01-01' WHERE identifiant = 'ancien'");
        egal(1, (new Comptes($b->pdo, $b->config))->purgerInactifs());
        egal(['recent'], $b->pdo->query('SELECT identifiant FROM comptes')->fetchAll(PDO::FETCH_COLUMN));
    },

    'trop de tentatives de connexion : 429' => function (): void {
        $b = new Banc();
        $b->creer();
        $codes = [];
        for ($i = 0; $i < 11; $i++) {
            $codes[] = $b->appel('POST', '/api/session', ['identifiant' => 'ami.test', 'acces' => Banc::cles()['acces']])->statut;
        }
        egal(401, $codes[9]);
        egal(429, $codes[10]);
        vrai(!str_contains(json_encode($b->pdo->query('SELECT * FROM limites')->fetchAll()), $b->ip), 'IP jamais stockée en clair');
    },
];
