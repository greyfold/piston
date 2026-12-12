<?php

declare(strict_types=1);

namespace Piston;

use PDO;

/**
 * Les comptes : un pseudonyme et de quoi vérifier une connexion, rien d'autre.
 *
 * Le navigateur ne livre jamais le mot de passe : il en dérive (paramètres de `derivation`) une
 * clé d'accès, que le serveur hache à son tour (`verif`), et une clé qui ne quitte pas le
 * navigateur et ouvre `cle_mdp` (la clé du coffre, chiffrée). La clé de récupération suit le
 * même chemin (`verif_recup`, `cle_recup`).
 */
final class Comptes
{
    private ?string $hachageLeurre = null;

    public function __construct(private readonly PDO $pdo, private readonly Config $config)
    {
    }

    /** Les paramètres de dérivation d'un compte ; pour un pseudonyme inconnu, des paramètres crédibles. */
    public function derivation(string $identifiant): string
    {
        $q = $this->pdo->prepare('SELECT derivation FROM comptes WHERE identifiant = ?');
        $q->execute([$identifiant]);
        $d = $q->fetchColumn();
        if (is_string($d)) {
            return $d;
        }
        $sel = substr(hash_hmac('sha256', 'derivation|' . $identifiant, (string) $this->config->get('secret'), true), 0, 16);
        return (string) json_encode($this->config->get('derivation_par_defaut') + ['sel' => Valider::b64url($sel)]);
    }

    /** @return int l'identifiant interne du compte créé */
    public function creer(string $identifiant, string $derivation, string $acces, string $accesRecup, string $cleMdp, string $cleRecup): int
    {
        $this->pdo->beginTransaction();
        try {
            $q = $this->pdo->prepare('INSERT INTO comptes (identifiant, derivation, verif, verif_recup, cle_mdp, cle_recup, vu_le)
                                      VALUES (?, ?, ?, ?, ?, ?, ?)');
            $q->execute([$identifiant, $derivation, $this->hacher($acces), $this->hacher($accesRecup), $cleMdp, $cleRecup, self::aujourdhui()]);
            $id = (int) $this->pdo->lastInsertId();
            $this->pdo->prepare('INSERT INTO coffres (compte_id, version, contenu) VALUES (?, 0, ?)')->execute([$id, '']);
            $this->pdo->commit();
            return $id;
        } catch (\PDOException $e) {
            $this->pdo->rollBack();
            if (Base::estDoublon($e)) {
                throw new ErreurApi(409, 'identifiant_pris');
            }
            throw $e;
        }
    }

    /**
     * Le compte si la clé d'accès (ou de récupération) est la bonne, sinon null. Un pseudonyme
     * inconnu coûte le même temps qu'un mauvais mot de passe : on ne devine pas qui existe.
     *
     * @return array<string, mixed>|null
     */
    public function verifier(string $identifiant, string $cle, bool $recuperation = false): ?array
    {
        $q = $this->pdo->prepare('SELECT * FROM comptes WHERE identifiant = ?');
        $q->execute([$identifiant]);
        $compte = $q->fetch();
        $hachage = $compte ? (string) $compte[$recuperation ? 'verif_recup' : 'verif'] : $this->leurre();
        if (!password_verify($cle, $hachage) || !$compte) {
            return null;
        }
        $this->toucher((int) $compte['id']);
        return $compte;
    }

    /** @return array<string, mixed>|null */
    public function parId(int $id): ?array
    {
        $q = $this->pdo->prepare('SELECT * FROM comptes WHERE id = ?');
        $q->execute([$id]);
        $c = $q->fetch();
        return $c ?: null;
    }

    public function verifierParId(int $id, string $acces): bool
    {
        $c = $this->parId($id);
        return $c !== null && password_verify($acces, (string) $c['verif']);
    }

    public function changerAcces(int $id, string $derivation, string $acces, string $cleMdp): void
    {
        $this->pdo->prepare('UPDATE comptes SET derivation = ?, verif = ?, cle_mdp = ? WHERE id = ?')
            ->execute([$derivation, $this->hacher($acces), $cleMdp, $id]);
    }

    public function changerRecuperation(int $id, string $accesRecup, string $cleRecup): void
    {
        $this->pdo->prepare('UPDATE comptes SET verif_recup = ?, cle_recup = ? WHERE id = ?')
            ->execute([$this->hacher($accesRecup), $cleRecup, $id]);
    }

    /** Efface le compte ; le coffre et les sessions partent avec lui (clés étrangères en cascade). */
    public function supprimer(int $id): void
    {
        $this->pdo->prepare('DELETE FROM coffres WHERE compte_id = ?')->execute([$id]);
        $this->pdo->prepare('DELETE FROM sessions WHERE compte_id = ?')->execute([$id]);
        $this->pdo->prepare('DELETE FROM comptes WHERE id = ?')->execute([$id]);
    }

    /** La date du jour seulement (pas l'heure) : de quoi effacer les comptes inactifs, sans plus. */
    public function toucher(int $id): void
    {
        $this->pdo->prepare('UPDATE comptes SET vu_le = ? WHERE id = ? AND vu_le <> ?')
            ->execute([self::aujourdhui(), $id, self::aujourdhui()]);
    }

    /** @return int le nombre de comptes effacés */
    public function purgerInactifs(?\DateTimeImmutable $maintenant = null): int
    {
        $mois = max(1, (int) $this->config->get('inactivite_mois'));
        $limite = ($maintenant ?? new \DateTimeImmutable('now', new \DateTimeZone('UTC')))
            ->modify("-{$mois} months")->format('Y-m-d');
        $q = $this->pdo->prepare('SELECT id FROM comptes WHERE vu_le < ?');
        $q->execute([$limite]);
        $ids = $q->fetchAll(PDO::FETCH_COLUMN);
        foreach ($ids as $id) {
            $this->supprimer((int) $id);
        }
        return count($ids);
    }

    private function hacher(string $cle): string
    {
        return password_hash($cle, PASSWORD_ARGON2ID, (array) $this->config->get('hachage'));
    }

    private function leurre(): string
    {
        return $this->hachageLeurre ??= $this->hacher(bin2hex(random_bytes(16)));
    }

    private static function aujourdhui(): string
    {
        return gmdate('Y-m-d');
    }
}
