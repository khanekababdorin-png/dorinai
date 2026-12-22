<?php
// T-079/T-080 — READ-ONLY feed of website comments and visit statistics for the owner dashboard (app server).
// Reads the same files that submit.php / track.php write (messages.jsonl, events.jsonl). Never writes anything.
// Access: GET + HTTPS + header «X-Dorin-Key» equal to the key in the owner's private config file.
// The key is NEVER in this file, in git or in a URL. Contract: host-only/SITE-FEED-CONTRACT.md (not uploaded).
declare(strict_types=1);

const KEY_MIN_LEN = 32;          // shorter / missing key in the config = the endpoint refuses everything
const MAX_LIMIT = 200;           // comments per request
const DEFAULT_LIMIT = 50;
const MAX_DAYS = 366;            // statistics window
const MAX_EVENT_BYTES = 209715200;   // read at most the last 200 MB of events.jsonl
const MAX_LINE = 65536;          // longer lines are broken data and are skipped
const BRANCHES = ['shahrara', 'fatemi', 'shahin'];
const CLICKS = ['tel', 'gmaps', 'neshan'];

date_default_timezone_set('Asia/Tehran');
ini_set('display_errors', '0');
@set_time_limit(20);

function send(int $code, array $body): never
{
    if (!headers_sent()) {
        http_response_code($code);
        header('Content-Type: application/json; charset=utf-8');
        header('X-Robots-Tag: noindex, nofollow, noarchive');
        header('Cache-Control: no-store, no-cache, must-revalidate, private, max-age=0');
        header('Pragma: no-cache');
        header('Expires: 0');
        header('X-Content-Type-Options: nosniff');
    }
    echo json_encode($body, JSON_UNESCAPED_UNICODE | JSON_INVALID_UTF8_SUBSTITUTE);
    exit;
}
function fail(int $code, string $error): never { send($code, ['ok' => false, 'error' => $error]); }

set_exception_handler(static function (Throwable $e): void { fail(500, 'error'); });
register_shutdown_function(static function (): void {
    $e = error_get_last();
    if ($e && in_array($e['type'], [E_ERROR, E_PARSE, E_CORE_ERROR, E_COMPILE_ERROR], true) && !headers_sent()) {
        http_response_code(500);
        header('Content-Type: application/json; charset=utf-8');
        header('Cache-Control: no-store');
        echo '{"ok":false,"error":"error"}';
    }
});

// 1) Configuration: the key file the owner creates. Outside httpdocs first; inside it as a fallback.
//    The file is PHP that returns an array, so even if the web could reach it, it prints nothing.
function load_key(): string
{
    foreach ([dirname(__DIR__) . '/dorin-private/site-feed-key.php', __DIR__ . '/dorin-private/site-feed-key.php'] as $f) {
        if (!@is_file($f) || !@is_readable($f)) continue;
        $cfg = @include $f;
        $key = is_array($cfg) ? (string)($cfg['key'] ?? '') : '';
        return trim($key);
    }
    return '';
}
$key = load_key();
if (strlen($key) < KEY_MIN_LEN) fail(503, 'unavailable');

// 2) Method, transport, key.
if (($_SERVER['REQUEST_METHOD'] ?? '') !== 'GET') { header('Allow: GET'); fail(405, 'method'); }
$https = (($_SERVER['HTTPS'] ?? '') !== '' && strtolower((string)$_SERVER['HTTPS']) !== 'off')
    || ((string)($_SERVER['SERVER_PORT'] ?? '') === '443')
    || (strtolower((string)($_SERVER['HTTP_X_FORWARDED_PROTO'] ?? '')) === 'https');
if (!$https) fail(403, 'forbidden');
$given = (string)($_SERVER['HTTP_X_DORIN_KEY'] ?? '');
if ($given === '' || !hash_equals($key, $given)) { usleep(300000); fail(403, 'forbidden'); }
unset($key, $given);

// 3) Same storage folder as submit.php / track.php / inbox.php (inbox.php store_dir()).
function store_dir(): string
{
    $d = dirname(__DIR__) . '/dorin-messages';
    if (is_dir($d) && is_writable($d)) return $d;
    return __DIR__ . '/m-' . substr(hash('sha256', __DIR__ . 'dorin-83fa'), 0, 12);
}
$dir = store_dir();

// 4) Parameters (clamped, never an error).
$int = static fn(string $k, int $def): int => (isset($_GET[$k]) && is_string($_GET[$k]) && preg_match('/^\d{1,9}$/', $_GET[$k])) ? (int)$_GET[$k] : $def;
$limit = max(1, min(MAX_LIMIT, $int('limit', DEFAULT_LIMIT)));
$after = $int('after', 0);
$before = $int('before', 0);            // 0 = no upper bound
$days = max(1, min(MAX_DAYS, $int('days', 365)));

// 5) Comments: id = line number in messages.jsonl (append-only, so it never changes). Newest first.
function comments(string $file, int $after, int $before, int $limit): array
{
    $out = ['items' => [], 'total' => 0, 'has_more' => false];
    $fh = @fopen($file, 'rb');
    if (!$fh) return $out;
    $buf = [];
    $matched = 0;
    $n = 0;
    while (($line = fgets($fh, MAX_LINE + 2)) !== false) {
        $n++;
        if (strlen($line) > MAX_LINE) {                 // over-long line: skip the rest of it
            while ($line !== false && substr($line, -1) !== "\n") $line = fgets($fh, MAX_LINE + 2);
            continue;
        }
        $line = trim($line);
        if ($line === '') continue;
        $r = json_decode($line, true);
        if (!is_array($r) || !isset($r['message'])) continue;
        $out['total']++;
        if ($n <= $after || ($before > 0 && $n >= $before)) continue;
        $matched++;
        $buf[] = [
            'id' => $n,
            'time' => (string)($r['time'] ?? ''),
            'kind' => (string)($r['kind'] ?? ''),
            'branch' => (string)($r['branch'] ?? ''),
            'name' => (string)($r['name'] ?? ''),
            'phone' => (string)($r['phone'] ?? ''),
            'message' => (string)$r['message'],
        ];
        if (count($buf) > $limit) array_shift($buf);
    }
    fclose($fh);
    $out['items'] = array_reverse($buf);
    $out['has_more'] = $matched > count($buf);
    return $out;
}

// 6) Statistics: daily visits and daily clicks per branch, for the last $days days (Asia/Tehran dates).
function first_event(string $file): ?string
{
    $fh = @fopen($file, 'rb');
    if (!$fh) return null;
    for ($i = 0; $i < 1000 && ($line = fgets($fh, MAX_LINE + 2)) !== false; $i++) {
        if (preg_match('/"t"\s*:\s*"(\d{4}-\d{2}-\d{2})/', $line, $m)) { fclose($fh); return $m[1]; }
    }
    fclose($fh);
    return null;
}
function stats(string $file, int $days): array
{
    $to = date('Y-m-d');
    $from = date('Y-m-d', strtotime('-' . ($days - 1) . ' days'));
    $res = ['first_event' => first_event($file), 'from' => $from, 'to' => $to, 'days' => []];
    $fh = @fopen($file, 'rb');
    if (!$fh) return $res;
    $size = (int)@filesize($file);
    if ($size > MAX_EVENT_BYTES) { fseek($fh, $size - MAX_EVENT_BYTES); fgets($fh, MAX_LINE + 2); }
    $empty = ['visits' => 0, 'clicks' => []];
    foreach (array_merge(BRANCHES, ['unknown']) as $b) $empty['clicks'][$b] = array_fill_keys(CLICKS, 0);
    $day = [];
    while (($line = fgets($fh, MAX_LINE + 2)) !== false) {
        if (strlen($line) > MAX_LINE) {
            while ($line !== false && substr($line, -1) !== "\n") $line = fgets($fh, MAX_LINE + 2);
            continue;
        }
        if (!preg_match('/"t"\s*:\s*"(\d{4}-\d{2}-\d{2})/', $line, $m) || $m[1] < $from || $m[1] > $to) continue;
        $r = json_decode($line, true);
        if (!is_array($r)) continue;
        $e = (string)($r['e'] ?? '');
        $d = $m[1];
        if ($e === 'visit') {
            $day[$d] ??= $empty;
            $day[$d]['visits']++;
        } elseif (in_array($e, CLICKS, true)) {
            $b = (string)($r['b'] ?? '');
            if (!in_array($b, BRANCHES, true)) $b = 'unknown';
            $day[$d] ??= $empty;
            $day[$d]['clicks'][$b][$e]++;
        }
    }
    fclose($fh);
    ksort($day);
    foreach ($day as $d => $v) $res['days'][] = ['date' => $d] + $v;
    return $res;
}

send(200, [
    'ok' => true,
    'version' => 1,
    'generated_at' => date('c'),
    'timezone' => 'Asia/Tehran',
    'comments' => comments($dir . '/messages.jsonl', $after, $before, $limit),
    'stats' => stats($dir . '/events.jsonl', $days),
]);
