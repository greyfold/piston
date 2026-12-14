<?php

declare(strict_types=1);

namespace Piston;

/** La configuration de l'installation (`config.php`, hors du dossier public), avec ses défauts. */
final class Config
{
    private const DEFAUTS = [
        'base' => ['dsn' => '', 'utilisateur' => null, 'mot_de_passe' => null],
        'secret' => '',
        'origine' => '',
        // Qui exploite cette installation (pages Conditions et Confidentialité) : public, rien d'une personne inscrite.
        'exploitant' => ['nom' => '', 'contact' => '', 'hebergement' => ''],
        'cookie_securise' => true,
        'ip_depuis_entete' => null,
        'inactivite_mois' => 12,
        'coffre_taille_max' => 6_000_000,
        'session_duree' => 43_200,
        'session_recuperation_duree' => 900,
        'hachage' => ['memory_cost' => 19_456, 'time_cost' => 2, 'threads' => 1],
        'derivation_par_defaut' => ['algo' => 'PBKDF2-SHA256', 'iterations' => 600_000],
        // Limites anti-abus : [nombre, fenêtre en secondes], par IP hachée, pseudonyme ou compte.
        // Derrière une même IP (famille, école, réseau d'entreprise), plusieurs personnes partagent la limite.
        'limites' => [
            'derivation' => [60, 900],
            'creation' => [10, 3600],
            'connexion-ip' => [30, 900],
            'connexion-id' => [10, 900],
            'recuperation-ip' => [10, 3600],
            'recuperation-id' => [5, 3600],
            'coffre' => [240, 3600],
            'relais' => [600, 3600],
            'confirmation' => [10, 900],
        ],
        'relais' => [
            'hotes' => [
                'www.job-room.ch',
                'www.jobup.ch',
                'www.jobs.ch',
                'boards-api.greenhouse.io',
                'api.lever.co',
                'api.eu.lever.co',
                'api.smartrecruiters.com',
                'jobs.smartrecruiters.com',
                'ats.johdisuite.ch',
                '*.recruitee.com',
                '*.jobs.personio.de',
                '*.jobs.personio.com',
                '*.myworkdayjobs.com',
            ],
            'delai' => 15,
            'taille_max' => 3_000_000,
            'corps_max' => 65_536,
        ],
    ];

    /** @var array<string, mixed> */
    private array $valeurs;

    /** @param array<string, mixed> $valeurs */
    public function __construct(array $valeurs)
    {
        $this->valeurs = self::fusionner(self::DEFAUTS, $valeurs);
        if (strlen((string) $this->valeurs['secret']) < 32) {
            throw new \InvalidArgumentException('config.php : « secret » doit faire au moins 32 caractères (openssl rand -hex 32).');
        }
    }

    public static function charger(string $fichier): self
    {
        if (!is_file($fichier)) {
            throw new \RuntimeException('Configuration introuvable : copier config.exemple.php en config.php.');
        }
        return new self(require $fichier);
    }

    public function get(string $cle): mixed
    {
        return $this->valeurs[$cle] ?? null;
    }

    /**
     * Les listes (hôtes du relais) se remplacent ; les tableaux associatifs se fusionnent.
     *
     * @param array<string, mixed> $base
     * @param array<string, mixed> $ajout
     * @return array<string, mixed>
     */
    private static function fusionner(array $base, array $ajout): array
    {
        foreach ($ajout as $cle => $valeur) {
            if (is_array($valeur) && isset($base[$cle]) && is_array($base[$cle]) && !array_is_list($valeur)) {
                $base[$cle] = self::fusionner($base[$cle], $valeur);
            } else {
                $base[$cle] = $valeur;
            }
        }
        return $base;
    }
}
