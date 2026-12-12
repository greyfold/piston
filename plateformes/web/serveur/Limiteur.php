<?php

declare(strict_types=1);

namespace Piston;

use PDO;

/**
 * Limite de débit par fenêtre fixe. Le sujet (adresse IP, pseudonyme, compte) n'est jamais
 * stocké en clair : seulement un HMAC avec le secret de l'installation, effacé après un jour.
 */
final class Limiteur
{
    public function __construct(private readonly PDO $pdo, private readonly Config $config)
    {
    }

    /** Compte une tentative ; lève 429 au-delà de la limite de `limites.<action>` : [nombre, secondes]. */
    public function compter(string $action, string $sujet): void
    {
        $limite = ((array) $this->config->get('limites'))[$action] ?? null;
        if (!is_array($limite) || count($limite) !== 2) {
            throw new \LogicException("Limite inconnue : $action");
        }
        [$max, $secondes] = array_map('intval', $limite);
        $cle = hash_hmac('sha256', $action . '|' . $sujet, (string) $this->config->get('secret'));
        $fenetre = intdiv(time(), $secondes) * $secondes;
        try {
            $this->pdo->prepare('INSERT INTO limites (cle, fenetre, nombre) VALUES (?, ?, 1)')->execute([$cle, $fenetre]);
            return;
        } catch (\PDOException $e) {
            if (!Base::estDoublon($e)) {
                throw $e;
            }
        }
        $this->pdo->prepare('UPDATE limites SET nombre = nombre + 1 WHERE cle = ? AND fenetre = ?')->execute([$cle, $fenetre]);
        $q = $this->pdo->prepare('SELECT nombre FROM limites WHERE cle = ? AND fenetre = ?');
        $q->execute([$cle, $fenetre]);
        if ((int) $q->fetchColumn() > $max) {
            throw new ErreurApi(429, 'trop_de_requetes', ['reessayer_dans' => $fenetre + $secondes - time()]);
        }
    }

    public function purger(): int
    {
        $q = $this->pdo->prepare('DELETE FROM limites WHERE fenetre < ?');
        $q->execute([time() - 86_400]);
        return $q->rowCount();
    }
}
