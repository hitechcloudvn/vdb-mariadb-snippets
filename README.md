<p align="center"><img src="docs/presentation/images/banner-en.png" alt="vDB MariaDB connection code in 8 languages: Nine small programs that connect to MariaDB correctly: verified TLS, pool, retry, replica reads"></p>

# vDB MariaDB connection code in 8 languages

**English** · [Tiếng Việt](README.vi.md)

Connection code to copy into your application when it uses HiTechCloud vDB MariaDB. There are nine runnable programs in eight languages: Python (two drivers), Node.js, PHP, Go, Java, .NET, Ruby and Rust. Each one does the same six things, so you can compare drivers or switch language without missing a step. CI runs all of them on MariaDB 10.11, 11.4 and 11.8.

> Independent project by HiTechCloud. Not an official product of, and not endorsed by, the MariaDB Foundation or MariaDB plc. MariaDB is a trademark of MariaDB plc / MariaDB Foundation.

**Showcase**: [features, flow, components](docs/presentation/SHOWCASE.md) · **Overview deck**: [PowerPoint](docs/presentation/vdb-mariadb-snippets-en.pptx), [PDF](docs/presentation/vdb-mariadb-snippets-en.pdf)

<p align="center"><img src="docs/presentation/images/features-en.png" alt="Six things every snippet does: Verified TLS; Timeouts; Connection pool; Failover retry; Read/write split; Vietnamese text"></p>

## How it works

<p align="center"><img src="docs/presentation/images/flow-en.png" alt="Connect → Write → Read → Check → Report"></p>

## What each snippet does

| | What the snippet does |
|---|---|
| **TLS** | Trusts only the CA certificate from the customer portal and verifies the host name |
| **Timeouts** | Connect, read/write (or query) timeouts |
| **Pooling** | Uses the driver's pool (or a minimal one where the driver has none) |
| **Failover retry** | Retries transient errors (lost connection, server killed, read-only after a role change) with exponential backoff; inserts are idempotent so a retry never duplicates a row |
| **Read/write split** | Writes go to the primary, reads to a read replica (with a short wait for replication lag); proves the replica refuses writes |
| **Vietnamese** | `utf8mb4` connection, table in `utf8mb4_uca1400_vietnamese_ai_ci`, exact round trip of `ă â đ ê ô ơ ư` and a tone-insensitive `LIKE 'xin chao%'` |

| Language | Driver | File |
|---|---|---|
| Python | [MariaDB Connector/Python](https://pypi.org/project/mariadb/) | [`python/vdb_mariadb_connector.py`](python/vdb_mariadb_connector.py) |
| Python | [PyMySQL](https://pypi.org/project/PyMySQL/) (pure Python) | [`python/vdb_pymysql.py`](python/vdb_pymysql.py) |
| Node.js | [`mariadb`](https://www.npmjs.com/package/mariadb) | [`node/vdb-mariadb.mjs`](node/vdb-mariadb.mjs) |
| PHP 8.4 | PDO (`pdo_mysql`) | [`php/vdb-mariadb.php`](php/vdb-mariadb.php) |
| Go | [go-sql-driver/mysql](https://github.com/go-sql-driver/mysql) + `database/sql` | [`go/main.go`](go/main.go) |
| Java 21 | [MariaDB Connector/J](https://mariadb.com/docs/connectors/mariadb-connector-j/) | [`java/src/main/java/…/VdbMariaDb.java`](java/src/main/java/vn/hitechcloud/snippets/VdbMariaDb.java) |
| .NET 8 | [MySqlConnector](https://mysqlconnector.net/) | [`dotnet/Program.cs`](dotnet/Program.cs) |
| Ruby | [mysql2](https://github.com/brianmario/mysql2) + connection_pool | [`ruby/vdb_mariadb.rb`](ruby/vdb_mariadb.rb) |
| Rust | [sqlx](https://github.com/launchbadge/sqlx) (MySQL driver, rustls) | [`rust/src/main.rs`](rust/src/main.rs) |

## Connect to your vDB MariaDB

Host, port, user, database and the CA certificate are in the
[customer portal](https://my.hitechcloud.vn) under your vDB MariaDB service. Every snippet reads:

```bash
export VDB_HOST=<your-vdb-host>
export VDB_PORT=3306
export VDB_USER=<user>
export VDB_PASSWORD=<password>          # keep it in a secret store, never in code
export VDB_DATABASE=appdb
export VDB_SSL_CA=/path/to/vdb-ca.pem
export VDB_REPLICA_HOST=<your-vdb-replica-host>   # if you have a read replica
export VDB_REPLICA_PORT=3306
```

No read replica? Point `VDB_REPLICA_*` at the primary and drop the "replica refuses writes" check
from the snippet you copy. Then run, for example:

```bash
cd python && pip install -r requirements.txt && python vdb_mariadb_connector.py
cd node && npm ci && node vdb-mariadb.mjs
cd go && go run .
cd java && mvn -q compile exec:java
cd dotnet && dotnet run
cd ruby && bundle install && bundle exec ruby vdb_mariadb.rb
cd rust && cargo run
php php/vdb-mariadb.php
```

Each prints one line such as `OK go/go-sql-driver: TLSv1.3, row 1 read back from the replica`.

## Run everything locally

You need Docker and OpenSSL. This starts a TLS-only primary on `127.0.0.1:3306` and a GTID replica on
`127.0.0.1:3307` with a throwaway CA (valid for 2 days):

```bash
scripts/gen-certs.sh certs
export VDB_PASSWORD=<local-password> DB_ROOT_PASSWORD=<local-root-password>
scripts/start-mariadb.sh 11.4      # or 10.11 / 11.8
export VDB_HOST=127.0.0.1 VDB_PORT=3306 VDB_REPLICA_HOST=127.0.0.1 VDB_REPLICA_PORT=3307 \
       VDB_USER=app VDB_DATABASE=appdb VDB_SSL_CA=$PWD/certs/ca.pem
```

Clean up with `docker rm -f primary replica && docker network rm vdb-snippets`.

## Notes that matter in production

* **Verify the host name, not just the chain.** `ssl-mode=REQUIRED` alone encrypts but accepts any
  certificate. The snippets use each driver's "verify identity" mode (`VerifyFull`,
  `verify_identity`, `sslMode=verify-full`, `ServerName` in Go, `rejectUnauthorized` in Node).
* **Retry only what is safe.** Retry connection errors and "read-only" errors right after a
  failover, with backoff and a small cap. Make writes idempotent (here: a unique `request_id` and
  `ON DUPLICATE KEY UPDATE id = LAST_INSERT_ID(id)`) so a retried write after a lost reply does not
  duplicate data. Do not blindly retry a multi-statement transaction from the middle.
* **Recycle pooled connections.** A max lifetime (Go, .NET, Rust) makes the pool reconnect after a
  failover instead of holding sockets to the old primary.
* **Replicas lag.** Read-your-own-write right after a write should go to the primary; the snippets
  poll the replica only to demonstrate the split.
* **Collations.** `utf8mb4_uca1400_vietnamese_ai_ci` sorts Vietnamese correctly and ignores tone marks
  and case (`xin chao` = `Xin chào`), but treats `ă â đ ê ô ơ ư` as separate letters (`pho` ≠ `phở`).
  For fully mark-free search use `utf8mb4_uca1400_ai_ci` on that column.

## Related

* [vdb-mariadb-workshop](https://github.com/hitechcloudvn/vdb-mariadb-workshop): hands-on labs
* [vdb-mariadb-slow-query-advisor](https://github.com/hitechcloudvn/vdb-mariadb-slow-query-advisor)
* Official MariaDB AI tooling (MCP and agent plugins): [mariadb/ai-plugins](https://github.com/mariadb/ai-plugins)

## CI

[![CI](https://github.com/hitechcloudvn/vdb-mariadb-snippets/actions/workflows/ci.yml/badge.svg)](https://github.com/hitechcloudvn/vdb-mariadb-snippets/actions/workflows/ci.yml)

CI runs **every snippet against MariaDB 10.11, 11.4 and 11.8** (the LTS versions vDB MariaDB
offers): a TLS-only primary plus a GTID read replica, with a throwaway CA generated in the job.

## License

[Apache-2.0](LICENSE) © 2026 HiTechCloud

## Project documents

[License](LICENSE) · [Security policy](SECURITY.md) · [Contributing](CONTRIBUTING.md) · [Code of conduct](CODE_OF_CONDUCT.md) · [Support](SUPPORT.md) · [Changelog](CHANGELOG.md)
