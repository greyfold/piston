<?php

declare(strict_types=1);

return [
    'coffre vide à la création, puis écrit et relu' => function (): void {
        $b = new Banc();
        $b->creer();
        egal(['version' => 0, 'contenu' => ''], $b->appel('GET', '/api/coffre')->corps);
        egal(['version' => 1], $b->appel('PUT', '/api/coffre', ['version' => 0, 'contenu' => 'Q2hpZmZyZQ'])->corps);
        egal(['version' => 1, 'contenu' => 'Q2hpZmZyZQ'], $b->appel('GET', '/api/coffre')->corps);
    },

    'écriture sur une version dépassée : 409 avec la version actuelle' => function (): void {
        $b = new Banc();
        $b->creer();
        $b->appel('PUT', '/api/coffre', ['version' => 0, 'contenu' => 'a']);
        $rep = $b->appel('PUT', '/api/coffre', ['version' => 0, 'contenu' => 'b']);
        egal(409, $rep->statut);
        egal(['erreur' => 'version_depassee', 'version' => 1], $rep->corps);
        egal('a', $b->appel('GET', '/api/coffre')->corps['contenu'], 'rien d\'écrasé');
    },

    'contenu refusé s\'il n\'est pas du base64url, ou trop grand' => function (): void {
        $b = new Banc(['coffre_taille_max' => 100]);
        $b->creer();
        foreach (['<script>', 'a b', 42, null] as $v) {
            egal(400, $b->appel('PUT', '/api/coffre', ['version' => 0, 'contenu' => $v])->statut, var_export($v, true));
        }
        egal(413, $b->appel('PUT', '/api/coffre', ['version' => 0, 'contenu' => str_repeat('a', 101)])->statut);
        egal(400, $b->appel('PUT', '/api/coffre', ['version' => -1, 'contenu' => 'a'])->statut);
    },

    'chacun son coffre' => function (): void {
        $b = new Banc();
        $b->creer('premier');
        $b->appel('PUT', '/api/coffre', ['version' => 0, 'contenu' => 'secretpremier']);
        $b->cookies = [];
        $b->creer('second');
        egal('', $b->appel('GET', '/api/coffre')->corps['contenu']);
    },

    'sans session : 401' => function (): void {
        $b = new Banc();
        egal(401, $b->appel('GET', '/api/coffre')->statut);
        egal(401, $b->appel('PUT', '/api/coffre', ['version' => 0, 'contenu' => 'a'])->statut);
        $b->cookies = ['__Host-piston' => str_repeat('A', 43)];
        egal(401, $b->appel('GET', '/api/coffre')->statut, 'jeton inventé');
    },
];
