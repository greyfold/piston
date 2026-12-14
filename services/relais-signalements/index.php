<?php
/*
 * Relais des signalements de Piston (volet « Signaler » de l'application, src/jobsearch/signalement.py).
 *
 * L'application lui remet un signalement déjà anonymisé (titre, texte en Markdown, étiquette) et, si la personne
 * l'a joint, la capture redessinée de la page (PNG en base64). Le relais garde la capture ici (dossier `captures`,
 * nom tiré au sort), la cite dans le texte, puis publie l'issue dans le dépôt du projet avec son propre jeton
 * GitHub : la personne n'a besoin d'aucun compte, et l'application n'a aucun jeton.
 *
 * Gardes : une requête POST en JSON, l'en-tête « X-Piston: signalement », 12 Mo au plus ; un titre, un texte et
 * une étiquette bornés ; une capture qui est vraiment une image PNG (redessinée par GD pour n'en garder que les
 * pixels) ; les mentions « @quelqu'un » neutralisées ; au plus tant de signalements par adresse IP et par heure ou
 * par jour, et tant en tout par jour. L'adresse IP n'est jamais gardée telle quelle : une empreinte salée, oubliée
 * après 24 heures.
 *
 * Configuration : config.php (voir config.exemple.php et README.md), ou le fichier que nomme la variable
 * d'environnement PISTON_RELAIS_CONFIG.
 */
declare(strict_types=1);

const MAX_REQUETE = 12 * 1024 * 1024;
const MAX_CAPTURE = 8 * 1024 * 1024;
const MAX_TITRE = 200;
const MAX_CORPS = 60000;
const ETIQUETTES = ['bug', 'enhancement', 'question'];
const LIGNE_CAPTURE = '![Capture anonymisée](capture.png)';

function repondre(int $statut, array $donnees): never
{
    http_response_code($statut);
    header('Content-Type: application/json; charset=utf-8');
    header('Cache-Control: no-store');
    header('X-Content-Type-Options: nosniff');
    echo json_encode($donnees, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
    exit;
}

/** Un texte reçu : de l'UTF-8 valide, sans caractère de contrôle (hors tabulation et retour à la ligne). */
function texte(mixed $v): ?string
{
    if (!is_string($v) || !mb_check_encoding($v, 'UTF-8')) {
        return null;
    }
    return trim((string) preg_replace('/[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]/u', '', str_replace("\r\n", "\n", $v)));
}

/** Un dossier du relais, créé au besoin, avec son .htaccess (tenu à jour) ; `$public` : lisible par le serveur
 * web (les captures), sinon réservé au relais. */
function dossier(string $chemin, string $htaccess, bool $public): string
{
    $mode = $public ? 0755 : 0750;
    if (!is_dir($chemin) && !mkdir($chemin, $mode, true) && !is_dir($chemin)) {
        repondre(500, ['erreur' => 'relais mal configuré']);
    }
    @chmod($chemin, $mode);
    if (@file_get_contents("$chemin/.htaccess") !== $htaccess) {
        file_put_contents("$chemin/.htaccess", $htaccess);
        @chmod("$chemin/.htaccess", 0644);
    }
    return $chemin;
}

$fichier = getenv('PISTON_RELAIS_CONFIG') ?: __DIR__ . '/config.php';
if (!is_file($fichier)) {
    repondre(503, ['erreur' => 'relais non configuré']);
}
$c = require $fichier;
if (!is_array($c) || empty($c['jeton']) || !preg_match('#^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$#', (string) ($c['depot'] ?? ''))) {
    repondre(503, ['erreur' => 'relais non configuré']);
}
$limites = (array) ($c['limites'] ?? []) + ['heure' => 5, 'jour' => 20, 'total_jour' => 200];

// --- La demande ------------------------------------------------------------------------------------------
if (($_SERVER['REQUEST_METHOD'] ?? '') !== 'POST') {
    header('Allow: POST');
    repondre(405, ['erreur' => 'POST seulement']);
}
if (($_SERVER['HTTP_X_PISTON'] ?? '') !== 'signalement') {
    repondre(400, ['erreur' => 'demande inattendue']);
}
if ((int) ($_SERVER['CONTENT_LENGTH'] ?? 0) > MAX_REQUETE) {
    repondre(413, ['erreur' => 'signalement trop lourd']);
}
$brut = file_get_contents('php://input', false, null, 0, MAX_REQUETE + 1);
if ($brut === false || strlen($brut) > MAX_REQUETE) {
    repondre(413, ['erreur' => 'signalement trop lourd']);
}
$d = json_decode($brut, true);
if (!is_array($d)) {
    repondre(400, ['erreur' => 'demande illisible']);
}

$titre = texte($d['titre'] ?? null);
$corps = texte($d['corps'] ?? null);
if ($titre === null || $titre === '' || mb_strlen($titre) > MAX_TITRE || $corps === null || mb_strlen($corps) > MAX_CORPS) {
    repondre(400, ['erreur' => 'titre ou texte manquant, ou trop long']);
}
$etiquette = in_array($d['etiquette'] ?? null, ETIQUETTES, true) ? $d['etiquette'] : null;

$png = null;
if (($d['capture'] ?? null) !== null) {
    $png = is_string($d['capture']) ? base64_decode($d['capture'], true) : false;
    $info = is_string($png) ? @getimagesizefromstring($png) : false;
    if ($png === false || strlen($png) > MAX_CAPTURE || !str_starts_with($png, "\x89PNG\r\n\x1a\n")
        || !$info || $info[2] !== IMAGETYPE_PNG || $info[0] > 6000 || $info[1] > 6000) {
        repondre(400, ['erreur' => "la capture n'est pas une image PNG"]);
    }
    if (function_exists('imagecreatefromstring')) {           // les pixels seulement, sans rien d'autre
        $image = @imagecreatefromstring($png);
        if ($image === false) {
            repondre(400, ['erreur' => "la capture n'est pas une image PNG"]);
        }
        imagesavealpha($image, true);
        ob_start();
        imagepng($image, null, 9);
        $png = (string) ob_get_clean();
    }
}

// --- Les limites : par empreinte d'adresse IP, et en tout --------------------------------------------------
$donnees = dossier((string) ($c['donnees'] ?? __DIR__ . '/donnees'), "Require all denied\n", false);
$empreinte = hash('sha256', (string) ($c['sel'] ?? '') . '|' . ($_SERVER['REMOTE_ADDR'] ?? ''));
$maintenant = time();
$f = fopen("$donnees/limites.json", 'c+');
if ($f === false || !flock($f, LOCK_EX)) {
    repondre(500, ['erreur' => 'relais indisponible']);
}
$journal = json_decode(stream_get_contents($f) ?: '[]', true);
$journal = array_values(array_filter(is_array($journal) ? $journal : [],
    fn ($e) => is_array($e) && count($e) === 2 && $e[1] > $maintenant - 86400));
$miens = array_filter($journal, fn ($e) => $e[0] === $empreinte);
$heure = count(array_filter($miens, fn ($e) => $e[1] > $maintenant - 3600));
$trop = $heure >= $limites['heure'] || count($miens) >= $limites['jour'] || count($journal) >= $limites['total_jour'];
if (!$trop) {
    $journal[] = [$empreinte, $maintenant];
}
ftruncate($f, 0);
rewind($f);
fwrite($f, json_encode($journal));
fflush($f);
flock($f, LOCK_UN);
fclose($f);
if ($trop) {
    repondre(429, ['erreur' => 'trop de signalements, réessaie plus tard']);
}

// --- La capture, gardée ici et citée dans le texte -----------------------------------------------------------
$corps = (string) preg_replace('/@(?=[A-Za-z0-9])/', '&#64;', $corps);     // pas de mention « @quelqu'un »
$image = null;
if ($png !== null) {
    $captures = dossier((string) ($c['captures'] ?? __DIR__ . '/captures'),
        "Options -Indexes\n<FilesMatch \"\\.(php\\d?|phtml|phar|cgi|pl|py|s?html?|svg|js|htaccess)$\">\n"
        . "  Require all denied\n</FilesMatch>\n", true);
    $nom = bin2hex(random_bytes(16)) . '.png';
    if (file_put_contents("$captures/$nom", $png, LOCK_EX) === false) {
        repondre(500, ['erreur' => 'relais indisponible']);
    }
    @chmod("$captures/$nom", 0644);
    $image = "$captures/$nom";
    $base = (string) ($c['adresse_captures'] ?? '');
    if ($base === '') {
        $base = 'https://' . ($_SERVER['HTTP_HOST'] ?? '') . rtrim(dirname($_SERVER['SCRIPT_NAME'] ?? '/'), '/') . '/captures/';
    }
    $ligne = '![Capture anonymisée](' . rtrim($base, '/') . "/$nom)";
    $corps = str_contains($corps, LIGNE_CAPTURE) ? str_replace(LIGNE_CAPTURE, $ligne, $corps)
                                                 : $corps . "\n\n### Capture\n\n" . $ligne;
} else {
    $corps = str_replace(LIGNE_CAPTURE, '_(pas de capture)_', $corps);
}

// --- L'issue, publiée avec le jeton du relais ----------------------------------------------------------------
/** Un POST en JSON à l'API de GitHub : par curl s'il est là, sinon par les flux de PHP (un hébergement sans
 * l'extension curl ne doit pas répondre 500 à chaque signalement). Ni l'un ni l'autre ne suit de redirection. */
function github(array $c, string $chemin, array $charge): array
{
    $api = rtrim((string) ($c['api'] ?? 'https://api.github.com'), '/');
    $url = "$api/repos/{$c['depot']}/$chemin";
    $json = json_encode($charge, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
    $entetes = [
        'Authorization: Bearer ' . $c['jeton'],
        'Accept: application/vnd.github+json',
        'X-GitHub-Api-Version: 2022-11-28',
        'User-Agent: piston-relais-signalements',
        'Content-Type: application/json',
    ];
    if (function_exists('curl_init')) {
        $ch = curl_init($url);
        curl_setopt_array($ch, [
            CURLOPT_POST => true,
            CURLOPT_POSTFIELDS => $json,
            CURLOPT_RETURNTRANSFER => true,
            CURLOPT_TIMEOUT => 20,
            CURLOPT_HTTPHEADER => $entetes,
        ]);
        $reponse = curl_exec($ch);
        $code = (int) curl_getinfo($ch, CURLINFO_RESPONSE_CODE);
        curl_close($ch);
    } else {
        $contexte = stream_context_create(['http' => [
            'method' => 'POST',
            'header' => implode("\r\n", $entetes),
            'content' => $json,
            'timeout' => 20,
            'follow_location' => 0,
            'ignore_errors' => true,                 // le corps d'une réponse 4xx ou 5xx, et son code
        ]]);
        $reponse = @file_get_contents($url, false, $contexte);
        $lignes = function_exists('http_get_last_response_headers') ? (http_get_last_response_headers() ?? [])
                                                                    : ($http_response_header ?? []);
        $code = preg_match('#^HTTP/\S+\s+(\d{3})#', (string) ($lignes[0] ?? ''), $m) ? (int) $m[1] : 0;
    }
    return [$code, is_string($reponse) ? json_decode($reponse, true) : null];
}

[$code, $issue] = github($c, 'issues', ['title' => $titre, 'body' => $corps]);
if ($code !== 201 || !is_array($issue) || !is_string($issue['html_url'] ?? null)) {
    if ($image !== null) {
        @unlink($image);
    }
    error_log("relais des signalements : GitHub a répondu $code");
    repondre(502, ['erreur' => 'GitHub a refusé le signalement']);
}
// L'étiquette après coup : à la création, GitHub l'ignore sans un droit d'écriture sur le code, que le jeton n'a
// pas ; l'ajouter à une issue ne demande que la permission « Issues ». Sans elle, l'issue reste publiée.
if ($etiquette !== null) {
    github($c, 'issues/' . (int) ($issue['number'] ?? 0) . '/labels', ['labels' => [$etiquette]]);
}
repondre(201, ['numero' => (int) ($issue['number'] ?? 0), 'url' => $issue['html_url']]);
