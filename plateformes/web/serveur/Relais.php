<?php

declare(strict_types=1);

namespace Piston;

/**
 * Le relais : lit pour le navigateur une page ou une route publique d'un site d'emploi, que le
 * navigateur ne peut pas lire lui-même (CORS). Il ne garde rien, ne transmet aucun cookie, ne
 * suit une redirection que vers un hôte permis, et n'atteint jamais une adresse privée.
 *
 * Seuls les hôtes de `relais.hotes` sont permis (« *.exemple.ch » : tout sous-domaine).
 */
final class Relais
{
    private const METHODES = ['GET', 'POST'];
    private const ACCEPT = 'application/json, text/html;q=0.9, application/xml;q=0.8, */*;q=0.5';
    private const REDIRECTIONS_MAX = 3;

    /** @var callable(string, string, ?string, array<string, string>, string): array{statut: int, entetes: array<string, string>, corps: string} */
    private $transport;

    /** @var callable(string): list<string> */
    private $resoudre;

    public function __construct(private readonly Config $config, ?callable $transport = null, ?callable $resoudre = null)
    {
        $this->transport = $transport ?? [$this, 'transportCurl'];
        $this->resoudre = $resoudre ?? static fn (string $hote): array => gethostbynamel($hote) ?: [];
    }

    /**
     * @param array<string, mixed>|list<mixed>|null $json
     * @return array{statut: int, entetes: array<string, string>, corps: string}
     */
    public function executer(string $methode, string $url, array|null $json = null): array
    {
        $methode = strtoupper($methode);
        if (!in_array($methode, self::METHODES, true)) {
            throw new ErreurApi(400, 'methode_refusee');
        }
        $corps = null;
        if ($json !== null) {
            if ($methode !== 'POST') {
                throw new ErreurApi(400, 'corps_refuse');
            }
            $corps = (string) json_encode($json, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE);
            if (strlen($corps) > (int) $this->relais('corps_max')) {
                throw new ErreurApi(413, 'corps_trop_grand');
            }
        }
        for ($i = 0; $i <= self::REDIRECTIONS_MAX; $i++) {
            $ip = $this->verifierAdresse($url);
            $entetes = ['Accept' => self::ACCEPT];
            if ($corps !== null) {
                $entetes['Content-Type'] = 'application/json';
            }
            $r = ($this->transport)($methode, $url, $corps, $entetes, $ip);
            $lieu = $r['entetes']['location'] ?? null;
            if ($r['statut'] >= 300 && $r['statut'] < 400 && is_string($lieu) && $lieu !== '') {
                $url = self::absolue($url, $lieu);
                if ($r['statut'] !== 307 && $r['statut'] !== 308) {
                    $methode = 'GET';
                    $corps = null;
                }
                continue;
            }
            return [
                'statut' => $r['statut'],
                'entetes' => array_intersect_key($r['entetes'], array_flip(['content-type', 'x-total-count'])),
                'corps' => $r['corps'],
            ];
        }
        throw new ErreurApi(502, 'trop_de_redirections');
    }

    /** L'adresse est-elle permise ? Rend l'IP publique à laquelle se connecter (épinglée, contre le DNS rebinding). */
    public function verifierAdresse(string $url): string
    {
        $p = parse_url($url);
        $hote = strtolower((string) ($p['host'] ?? ''));
        if (($p['scheme'] ?? '') !== 'https' || $hote === '' || isset($p['user']) || isset($p['pass'])
            || (isset($p['port']) && $p['port'] !== 443) || !$this->hotePermis($hote)) {
            throw new ErreurApi(403, 'adresse_refusee');
        }
        foreach (($this->resoudre)($hote) as $ip) {
            if (filter_var($ip, FILTER_VALIDATE_IP, FILTER_FLAG_NO_PRIV_RANGE | FILTER_FLAG_NO_RES_RANGE)) {
                return $ip;
            }
        }
        throw new ErreurApi(502, 'hote_injoignable');
    }

    public function hotePermis(string $hote): bool
    {
        if (filter_var($hote, FILTER_VALIDATE_IP) || !preg_match('/^[a-z0-9.-]+$/', $hote)) {
            return false;
        }
        foreach ((array) $this->relais('hotes') as $permis) {
            $permis = strtolower((string) $permis);
            if (str_starts_with($permis, '*.')) {
                $suffixe = substr($permis, 1);
                if (str_ends_with($hote, $suffixe) && strlen($hote) > strlen($suffixe)) {
                    return true;
                }
            } elseif ($hote === $permis) {
                return true;
            }
        }
        return false;
    }

    public static function absolue(string $base, string $lieu): string
    {
        if (preg_match('#^https?://#i', $lieu)) {
            return $lieu;
        }
        $p = parse_url($base);
        $racine = 'https://' . ($p['host'] ?? '');
        if (str_starts_with($lieu, '//')) {
            return 'https:' . $lieu;
        }
        if (str_starts_with($lieu, '/')) {
            return $racine . $lieu;
        }
        $dossier = rtrim(dirname($p['path'] ?? '/'), '/\\');
        return $racine . $dossier . '/' . $lieu;
    }

    /**
     * @param array<string, string> $entetes
     * @return array{statut: int, entetes: array<string, string>, corps: string}
     */
    public function transportCurl(string $methode, string $url, ?string $corps, array $entetes, string $ip): array
    {
        $hote = (string) parse_url($url, PHP_URL_HOST);
        $max = (int) $this->relais('taille_max');
        $recu = '';
        $entetesRecus = [];
        $c = curl_init($url);
        $lignes = ['User-Agent: Piston-web (relais)'];
        foreach ($entetes as $k => $v) {
            $lignes[] = $k . ': ' . $v;
        }
        curl_setopt_array($c, [
            CURLOPT_CUSTOMREQUEST => $methode,
            CURLOPT_HTTPHEADER => $lignes,
            CURLOPT_RESOLVE => [$hote . ':443:' . $ip],
            CURLOPT_FOLLOWLOCATION => false,
            CURLOPT_PROTOCOLS => CURLPROTO_HTTPS,
            CURLOPT_TIMEOUT => (int) $this->relais('delai'),
            CURLOPT_CONNECTTIMEOUT => 5,
            CURLOPT_ENCODING => '',
            CURLOPT_SSL_VERIFYPEER => true,
            CURLOPT_HEADERFUNCTION => static function ($_, string $ligne) use (&$entetesRecus): int {
                if (str_contains($ligne, ':')) {
                    [$k, $v] = explode(':', $ligne, 2);
                    $entetesRecus[strtolower(trim($k))] = trim($v);
                }
                return strlen($ligne);
            },
            CURLOPT_WRITEFUNCTION => static function ($_, string $bloc) use (&$recu, $max): int {
                $recu .= $bloc;
                return strlen($recu) > $max ? 0 : strlen($bloc);
            },
        ]);
        if ($corps !== null) {
            curl_setopt($c, CURLOPT_POSTFIELDS, $corps);
        }
        $ok = curl_exec($c);
        $statut = (int) curl_getinfo($c, CURLINFO_RESPONSE_CODE);
        if ($ok === false) {
            throw new ErreurApi(strlen($recu) > $max ? 502 : 504, strlen($recu) > $max ? 'reponse_trop_grande' : 'site_injoignable');
        }
        return ['statut' => $statut, 'entetes' => $entetesRecus, 'corps' => $recu];
    }

    private function relais(string $cle): mixed
    {
        return ((array) $this->config->get('relais'))[$cle] ?? null;
    }
}
