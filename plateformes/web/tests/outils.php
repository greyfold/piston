<?php
// Outils des tests : assertions, base SQLite en mémoire, requêtes fabriquées. Sans dépendance.

declare(strict_types=1);

require __DIR__ . '/../serveur/amorce.php';

use Piston\Api;
use Piston\Base;
use Piston\Config;
use Piston\Relais;
use Piston\Reponse;
use Piston\Requete;
use Piston\Valider;

final class EchecTest extends \RuntimeException
{
}

function egal(mixed $attendu, mixed $obtenu, string $msg = ''): void
{
    if ($attendu !== $obtenu) {
        throw new EchecTest(sprintf("%s\n  attendu : %s\n  obtenu  : %s", $msg, var_export($attendu, true), var_export($obtenu, true)));
    }
}

function vrai(bool $v, string $msg = ''): void
{
    if (!$v) {
        throw new EchecTest($msg ?: 'condition fausse');
    }
}

/** @param array<string, mixed> $surcharges */
function config_test(array $surcharges = []): Config
{
    return new Config(array_replace_recursive([
        'base' => ['dsn' => 'sqlite::memory:'],
        'secret' => str_repeat('s', 64),
        'origine' => 'https://piston.test',
        'cookie_securise' => true,
        // Hachage léger : les tests n'ont pas à attendre Argon2id à pleine force.
        'hachage' => ['memory_cost' => 1024, 'time_cost' => 1, 'threads' => 1],
    ], $surcharges));
}

function base_test(): PDO
{
    $pdo = Base::ouvrir(['dsn' => 'sqlite::memory:']);
    Base::installer($pdo, __DIR__ . '/../sql/schema.sql');
    return $pdo;
}

final class Banc
{
    public PDO $pdo;
    public Config $config;
    public Api $api;
    /** @var array<string, string> */
    public array $cookies = [];
    /** @var list<array{0: string, 1: string, 2: ?string, 3: array<string, string>, 4: string}> */
    public array $appels = [];
    /** @var list<array{statut: int, entetes: array<string, string>, corps: string}> */
    public array $reponsesRelais = [];
    public string $ip = '203.0.113.7';

    /** @param array<string, mixed> $config */
    public function __construct(array $config = [])
    {
        $this->pdo = base_test();
        $this->config = config_test($config);
        $relais = new Relais(
            $this->config,
            function (string $m, string $u, ?string $c, array $e, string $ip): array {
                $this->appels[] = [$m, $u, $c, $e, $ip];
                return array_shift($this->reponsesRelais) ?? ['statut' => 200, 'entetes' => [], 'corps' => ''];
            },
            static fn (string $h): array => ['198.51.100.10'],
        );
        $this->api = new Api($this->pdo, $this->config, $relais);
    }

    /**
     * @param array<string, mixed>|null $json
     * @param array<string, string> $entetes
     */
    public function appel(string $methode, string $chemin, ?array $json = null, array $entetes = []): Reponse
    {
        $entetes = array_change_key_case($entetes + ['x-piston' => '1', 'content-type' => 'application/json']);
        $corps = $json === null ? '' : (string) json_encode($json);
        $rep = $this->api->traiter(new Requete($methode, $chemin, $entetes, $this->cookies, $corps, $this->ip));
        foreach ($rep->cookies as $c) {
            [$paire] = explode(';', $c, 2);
            [$nom, $valeur] = explode('=', $paire, 2);
            if ($valeur === '') {
                unset($this->cookies[$nom]);
            } else {
                $this->cookies[$nom] = $valeur;
            }
        }
        return $rep;
    }

    /** Ce que le navigateur enverrait à la création : des clés aléatoires, opaques pour le serveur. */
    public static function cles(): array
    {
        $b = static fn (int $n): string => Valider::b64url(random_bytes($n));
        return [
            'derivation' => ['algo' => 'PBKDF2-SHA256', 'iterations' => 600000, 'sel' => $b(16)],
            'acces' => $b(32),
            'acces_recup' => $b(32),
            'cle_mdp' => $b(60),
            'cle_recup' => $b(60),
        ];
    }

    /** @return array<string, mixed> les clés du compte créé */
    public function creer(string $identifiant = 'ami.test'): array
    {
        $cles = self::cles();
        $rep = $this->appel('POST', '/api/comptes', ['identifiant' => $identifiant] + $cles);
        egal(201, $rep->statut, 'création du compte');
        return $cles;
    }
}

function tests_fichier(string $fichier): array
{
    return require $fichier;
}
