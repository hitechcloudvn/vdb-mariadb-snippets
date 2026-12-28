// vDB MariaDB from Node.js with the official `mariadb` driver.
// TLS with CA + host verification, timeouts, connection pools, retry on failover errors,
// read/write split to a read replica and a Vietnamese text round trip.
// Settings come from VDB_* environment variables (see README).
import { randomUUID } from "node:crypto";
import { readFileSync } from "node:fs";
import { setTimeout as sleep } from "node:timers/promises";
import mariadb from "mariadb";

// Transient errors after a failover: cannot connect, connection lost/killed, server read-only.
const RETRYABLE = new Set([2002, 2003, 2006, 2013, 2055, 1927, 1290, 1836, 4031, 45009, 45012]);
const TEXT = "Xin chào! Tiếng Việt: ă â đ ê ô ơ ư — Hà Nội, Đà Nẵng";
const TABLE = "notes_node";

function env(name) {
  const value = process.env[name];
  if (!value) throw new Error(`environment variable ${name} is required`);
  return value;
}

function makePool(hostVar, portVar) {
  return mariadb.createPool({
    host: env(hostVar),
    port: Number(process.env[portVar] ?? 3306),
    user: env("VDB_USER"),
    password: env("VDB_PASSWORD"),
    database: env("VDB_DATABASE"),
    // CA from the customer portal; rejectUnauthorized also checks the host name.
    ssl: { ca: readFileSync(env("VDB_SSL_CA")), rejectUnauthorized: true },
    connectTimeout: 5000,
    queryTimeout: 30000,
    acquireTimeout: 10000,
    connectionLimit: 5,
  });
}

function isRetryable(error) {
  return RETRYABLE.has(error?.errno) || ["ECONNREFUSED", "ECONNRESET"].includes(error?.code);
}

async function withRetry(pool, work) {
  for (let attempt = 0; ; attempt += 1) {
    try {
      return await work(pool);
    } catch (error) {
      if (!isRetryable(error) || attempt === 3) throw error;
      await sleep(200 * 2 ** attempt);
    }
  }
}

async function readFromReplica(replica, id) {
  // Replication is asynchronous: poll briefly until the row is visible.
  const deadline = Date.now() + 15000;
  while (Date.now() < deadline) {
    const rows = await withRetry(replica, (p) =>
      p.query(`SELECT body, body LIKE 'xin chao%' AS tone_free FROM ${TABLE} WHERE id = ?`, [id]),
    );
    if (rows.length === 1) return rows[0];
    await sleep(300);
  }
  throw new Error("row did not reach the replica");
}

async function main() {
  const primary = makePool("VDB_HOST", "VDB_PORT");
  const replica = makePool("VDB_REPLICA_HOST", "VDB_REPLICA_PORT");
  try {
    const [tls] = await withRetry(primary, (p) => p.query("SHOW SESSION STATUS LIKE 'Ssl_version'"));
    if (!tls?.Value) throw new Error("connection is not encrypted");
    await withRetry(primary, (p) =>
      p.query(
        `CREATE TABLE IF NOT EXISTS ${TABLE} (
           id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
           request_id CHAR(36) NOT NULL UNIQUE,
           body VARCHAR(255) NOT NULL
         ) DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_uca1400_vietnamese_ai_ci`,
      ),
    );
    // Idempotent insert: a retry with the same request_id returns the same row id.
    const requestId = randomUUID();
    const result = await withRetry(primary, (p) =>
      p.query(
        `INSERT INTO ${TABLE} (request_id, body) VALUES (?, ?)
         ON DUPLICATE KEY UPDATE id = LAST_INSERT_ID(id)`,
        [requestId, TEXT],
      ),
    );
    const id = Number(result.insertId);
    const row = await readFromReplica(replica, id);
    if (row.body !== TEXT || Number(row.tone_free) !== 1) {
      throw new Error(`round trip failed: ${JSON.stringify(row)}`);
    }
    const write = await replica.query(`DELETE FROM ${TABLE}`).then(
      () => "accepted",
      (error) => error.errno,
    );
    if (![1290, 1836, 1142].includes(write)) throw new Error(`replica write: ${write}`);
    console.log(`OK node/mariadb: ${tls.Value}, row ${id} read back from the replica`);
  } finally {
    await Promise.all([primary.end(), replica.end()]);
  }
}

await main();
