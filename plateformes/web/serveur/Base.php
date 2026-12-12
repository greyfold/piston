<?php

declare(strict_types=1);

namespace Piston;

use PDO;

/** Connexion à MariaDB (ou à SQLite pour les tests) et installation du schéma. */
final class Base
{
    /** @param array{dsn: string, utilisateur?: ?string, mot_de_passe?: ?string} $c */
    public static function ouvrir(array $c): PDO
    {
        $pdo = new PDO($c['dsn'], $c['utilisateur'] ?? null, $c['mot_de_passe'] ?? null, [
            PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION,
            PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC,
            PDO::ATTR_EMULATE_PREPARES => false,
        ]);
        if (self::estSqlite($pdo)) {
            $pdo->exec('PRAGMA foreign_keys = ON');
        }
        return $pdo;
    }

    public static function estSqlite(PDO $pdo): bool
    {
        return $pdo->getAttribute(PDO::ATTR_DRIVER_NAME) === 'sqlite';
    }

    public static function installer(PDO $pdo, string $fichier): void
    {
        $sql = (string) preg_replace('/--[^\n]*/', '', (string) file_get_contents($fichier));
        if (self::estSqlite($pdo)) {
            $sql = self::versSqlite($sql);
        }
        foreach (explode(';', $sql) as $ordre) {
            if (trim($ordre) !== '') {
                $pdo->exec($ordre);
            }
        }
    }

    /** Le dialecte MariaDB de schema.sql, ramené à ce que SQLite comprend. */
    public static function versSqlite(string $sql): string
    {
        $sql = str_replace('BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY', 'INTEGER PRIMARY KEY AUTOINCREMENT', $sql);
        return (string) preg_replace('/\)\s*ENGINE=[^;]*;/', ');', $sql);
    }

    public static function estDoublon(\PDOException $e): bool
    {
        return $e->getCode() === '23000';
    }
}
