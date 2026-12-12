<?php

declare(strict_types=1);

namespace Piston;

/** Une requête HTTP, construite depuis les superglobales de PHP ou à la main dans les tests. */
final class Requete
{
    /**
     * @param array<string, string> $entetes noms en minuscules
     * @param array<string, string> $cookies
     */
    public function __construct(
        public readonly string $methode,
        public readonly string $chemin,
        public readonly array $entetes = [],
        public readonly array $cookies = [],
        public readonly string $corps = '',
        public readonly string $ip = '',
    ) {
    }

    public static function depuisGlobales(Config $config): self
    {
        $entetes = [];
        foreach ($_SERVER as $k => $v) {
            if (str_starts_with((string) $k, 'HTTP_')) {
                $entetes[strtolower(str_replace('_', '-', substr((string) $k, 5)))] = (string) $v;
            }
        }
        if (isset($_SERVER['CONTENT_TYPE'])) {
            $entetes['content-type'] = (string) $_SERVER['CONTENT_TYPE'];
        }
        // L'adresse IP ne sert qu'à la limite de débit, hachée. Derrière un proxy de confiance,
        // `ip_depuis_entete` nomme l'en-tête qui la porte (ex. « x-forwarded-for »).
        $ip = (string) ($_SERVER['REMOTE_ADDR'] ?? '');
        $entete = $config->get('ip_depuis_entete');
        if (is_string($entete) && isset($entetes[strtolower($entete)])) {
            $ip = trim(explode(',', $entetes[strtolower($entete)])[0]);
        }
        $max = (int) $config->get('coffre_taille_max') + 65_536;
        $corps = (string) file_get_contents('php://input', false, null, 0, $max + 1);
        if (strlen($corps) > $max) {
            throw new ErreurApi(413, 'requete_trop_grande');
        }
        return new self(
            strtoupper((string) ($_SERVER['REQUEST_METHOD'] ?? 'GET')),
            (string) parse_url((string) ($_SERVER['REQUEST_URI'] ?? '/'), PHP_URL_PATH),
            $entetes,
            array_map('strval', $_COOKIE),
            $corps,
            $ip,
        );
    }

    public function entete(string $nom): ?string
    {
        return $this->entetes[strtolower($nom)] ?? null;
    }

    /** @return array<string, mixed> */
    public function json(): array
    {
        if ($this->corps === '') {
            return [];
        }
        $d = json_decode($this->corps, true, 32);
        if (!is_array($d) || array_is_list($d)) {
            throw new ErreurApi(400, 'json_invalide');
        }
        return $d;
    }
}
