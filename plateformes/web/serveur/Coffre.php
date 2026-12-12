<?php

declare(strict_types=1);

namespace Piston;

use PDO;

/**
 * Le coffre d'un compte : un seul bloc chiffré dans le navigateur, avec un numéro de version.
 * Une écriture dit sur quelle version elle s'appuie ; si un autre appareil a écrit entre-temps,
 * elle est refusée (409) et le navigateur relit, fusionne et réessaie.
 */
final class Coffre
{
    public function __construct(private readonly PDO $pdo)
    {
    }

    /** @return array{version: int, contenu: string} */
    public function lire(int $compteId): array
    {
        $q = $this->pdo->prepare('SELECT version, contenu FROM coffres WHERE compte_id = ?');
        $q->execute([$compteId]);
        $c = $q->fetch();
        if (!$c) {
            throw new ErreurApi(404, 'coffre_introuvable');
        }
        return ['version' => (int) $c['version'], 'contenu' => (string) $c['contenu']];
    }

    /** @return int la nouvelle version */
    public function ecrire(int $compteId, int $versionAttendue, string $contenu): int
    {
        $q = $this->pdo->prepare('UPDATE coffres SET contenu = ?, version = version + 1 WHERE compte_id = ? AND version = ?');
        $q->execute([$contenu, $compteId, $versionAttendue]);
        if ($q->rowCount() !== 1) {
            throw new ErreurApi(409, 'version_depassee', ['version' => $this->lire($compteId)['version']]);
        }
        return $versionAttendue + 1;
    }
}
