<?php

declare(strict_types=1);

namespace Piston;

use PDO;

/**
 * Les sessions : un jeton aléatoire dans un cookie, dont la base ne garde que l'empreinte.
 * Une session de récupération (ouverte par la clé de récupération) ne sert qu'à choisir un
 * nouveau mot de passe, et pas longtemps.
 */
final class Sessions
{
    public function __construct(private readonly PDO $pdo, private readonly Config $config)
    {
    }

    public function ouvrir(int $compteId, bool $recuperation = false): string
    {
        $jeton = Valider::b64url(random_bytes(32));
        $duree = (int) $this->config->get($recuperation ? 'session_recuperation_duree' : 'session_duree');
        $this->pdo->prepare('INSERT INTO sessions (empreinte, compte_id, recuperation, expire_le) VALUES (?, ?, ?, ?)')
            ->execute([self::empreinte($jeton), $compteId, $recuperation ? 1 : 0, time() + $duree]);
        return $jeton;
    }

    /** @return array{compte_id: int, recuperation: bool}|null */
    public function trouver(string $jeton): ?array
    {
        if (!preg_match('/^[A-Za-z0-9_-]{43}$/', $jeton)) {
            return null;
        }
        $q = $this->pdo->prepare('SELECT compte_id, recuperation FROM sessions WHERE empreinte = ? AND expire_le > ?');
        $q->execute([self::empreinte($jeton), time()]);
        $s = $q->fetch();
        return $s ? ['compte_id' => (int) $s['compte_id'], 'recuperation' => (bool) $s['recuperation']] : null;
    }

    public function fermer(string $jeton): void
    {
        $this->pdo->prepare('DELETE FROM sessions WHERE empreinte = ?')->execute([self::empreinte($jeton)]);
    }

    public function fermerTout(int $compteId): void
    {
        $this->pdo->prepare('DELETE FROM sessions WHERE compte_id = ?')->execute([$compteId]);
    }

    public function purger(): int
    {
        $q = $this->pdo->prepare('DELETE FROM sessions WHERE expire_le <= ?');
        $q->execute([time()]);
        return $q->rowCount();
    }

    private static function empreinte(string $jeton): string
    {
        return hash('sha256', $jeton);
    }
}
