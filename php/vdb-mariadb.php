<?php
// vDB MariaDB from PHP 8.4+ with PDO (pdo_mysql / mysqlnd).
// TLS with CA + host verification, timeouts, persistent connections, retry on failover errors,
// read/write split to a read replica and a Vietnamese text round trip.
// Settings come from VDB_* environment variables (see README).

declare(strict_types=1);

const RETRYABLE = [2002, 2003, 2006, 2013, 2055, 1927, 1290, 1836, 4031];
const TEXT = 'Xin chào! Tiếng Việt: ă â đ ê ô ơ ư — Hà Nội, Đà Nẵng';
const TABLE = 'notes_php';

function env(string $name, ?string $default = null): string
{
    $value = getenv($name);
    if ($value === false || $value === '') {
        if ($default === null) {
            throw new RuntimeException("environment variable $name is required");
        }
        return $default;
    }
    return $value;
}

function connect(string $hostVar, string $portVar): PDO
{
    $dsn = sprintf(
        'mysql:host=%s;port=%d;dbname=%s;charset=utf8mb4',
        env($hostVar),
        (int) env($portVar, '3306'),
        env('VDB_DATABASE'),
    );
    return new PDO($dsn, env('VDB_USER'), env('VDB_PASSWORD'), [
        PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION,
        PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC,
        PDO::ATTR_EMULATE_PREPARES => false,
        PDO::ATTR_TIMEOUT => 5,                         // connect timeout (seconds)
        // PHP has no in-process pool: under PHP-FPM, persistent connections are reused
        // per worker. Enable only with a bounded number of workers.
        PDO::ATTR_PERSISTENT => env('VDB_PERSISTENT', '0') === '1',
        Pdo\Mysql::ATTR_SSL_CA => env('VDB_SSL_CA'),   // CA from the customer portal
        Pdo\Mysql::ATTR_SSL_VERIFY_SERVER_CERT => true, // verify chain and host name
    ]);
}

function errorNumber(PDOException $e): int
{
    return (int) ($e->errorInfo[1] ?? 0) ?: (int) preg_replace('/\D.*/', '', (string) $e->getCode());
}

/**
 * Run $work with a fresh connection on transient failover errors (exponential backoff).
 * @template T
 * @param callable(PDO): T $work
 * @return T
 */
function withRetry(callable $connect, callable $work): mixed
{
    for ($attempt = 0; ; $attempt++) {
        try {
            return $work($connect());
        } catch (PDOException $e) {
            if (!in_array(errorNumber($e), RETRYABLE, true) || $attempt === 3) {
                throw $e;
            }
            usleep(200_000 * 2 ** $attempt);
        }
    }
}

function main(): void
{
    $primary = static fn (): PDO => connect('VDB_HOST', 'VDB_PORT');
    $replica = static fn (): PDO => connect('VDB_REPLICA_HOST', 'VDB_REPLICA_PORT');

    $tls = withRetry($primary, fn (PDO $db) => $db->query("SHOW SESSION STATUS LIKE 'Ssl_version'")->fetch());
    if (empty($tls['Value'])) {
        throw new RuntimeException('connection is not encrypted');
    }
    withRetry($primary, fn (PDO $db) => $db->exec(
        'CREATE TABLE IF NOT EXISTS ' . TABLE . ' (
           id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
           request_id CHAR(36) NOT NULL UNIQUE,
           body VARCHAR(255) NOT NULL
         ) DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_uca1400_vietnamese_ai_ci'
    ));

    // Idempotent insert: a retry with the same request_id returns the same row id.
    $requestId = bin2hex(random_bytes(18));
    $id = (int) withRetry($primary, function (PDO $db) use ($requestId): string {
        $db->prepare('INSERT INTO ' . TABLE . ' (request_id, body) VALUES (?, ?)
                      ON DUPLICATE KEY UPDATE id = LAST_INSERT_ID(id)')
           ->execute([$requestId, TEXT]);
        return $db->lastInsertId();
    });

    // Reads go to the replica; replication is asynchronous, so poll briefly.
    $row = false;
    for ($deadline = microtime(true) + 15; $row === false && microtime(true) < $deadline; usleep(300_000)) {
        $row = withRetry($replica, function (PDO $db) use ($id): array|false {
            $stmt = $db->prepare('SELECT body, body LIKE \'xin chao%\' AS tone_free FROM ' . TABLE . ' WHERE id = ?');
            $stmt->execute([$id]);
            return $stmt->fetch();
        });
    }
    if ($row === false || $row['body'] !== TEXT || (int) $row['tone_free'] !== 1) {
        throw new RuntimeException('round trip failed: ' . json_encode($row, JSON_UNESCAPED_UNICODE));
    }
    try {
        $replica()->exec('DELETE FROM ' . TABLE);
        throw new RuntimeException('the replica accepted a write');
    } catch (PDOException $e) {
        if (!in_array(errorNumber($e), [1290, 1836, 1142], true)) {
            throw $e;
        }
    }
    printf("OK php/pdo: %s, row %d read back from the replica\n", $tls['Value'], $id);
}

main();
