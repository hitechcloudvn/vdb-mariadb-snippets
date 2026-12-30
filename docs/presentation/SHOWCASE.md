<p align="center"><img src="images/banner-en.png" alt="vDB MariaDB connection code in 8 languages"></p>

# vDB MariaDB connection code in 8 languages: showcase

**English** · [Tiếng Việt](SHOWCASE.vi.md) · [Back to README](../../README.md)

Nine small programs that connect to MariaDB correctly: verified TLS, pool, retry, replica reads.

Download: [PowerPoint](vdb-mariadb-snippets-en.pptx) · [PDF](vdb-mariadb-snippets-en.pdf)

## A connection string is not enough

| Before | With this project |
| --- | --- |
| ssl-mode=REQUIRED accepts any certificate | Each driver uses its verify-identity mode with the vDB CA |
| A failover shows errors to users | Lost connections and read-only errors are retried with backoff |
| A retried insert creates a duplicate row | A unique request_id makes the insert safe to repeat |

## Six things every snippet does

<img src="images/features-en.png" alt="Verified TLS; Timeouts; Connection pool; Failover retry; Read/write split; Vietnamese text">

## What happens when a snippet runs

<img src="images/flow-en.png" alt="Connect → Write → Read → Check → Report">

## One folder per language

| Part | What it does |
| --- | --- |
| python/ | MariaDB Connector/Python and PyMySQL |
| node/, php/ | mariadb for Node.js and PDO for PHP 8.4 |
| go/, rust/ | go-sql-driver/mysql and sqlx |
| java/, dotnet/ | MariaDB Connector/J and MySqlConnector |
| ruby/ | mysql2 with connection_pool |
| scripts/ | Local CA, TLS-only primary and GTID replica |

## Run a snippet against your service

1. Take host, user and CA certificate from the customer portal
2. Export the VDB_* variables
3. Open the folder for your language and run the program

```bash
export VDB_HOST=<your-vdb-host> VDB_PORT=3306
export VDB_USER=<user> VDB_PASSWORD=<password>
export VDB_DATABASE=appdb VDB_SSL_CA=/path/to/vdb-ca.pem
export VDB_REPLICA_HOST=<your-vdb-replica-host>
export VDB_REPLICA_PORT=3306

(cd go && go run .)
(cd node && npm ci && node vdb-mariadb.mjs)
(cd rust && cargo run)
php php/vdb-mariadb.php
```

## Read before you copy

- **No replica?.** Point VDB_REPLICA_* at the primary and remove the check that writes are refused
- **Do not retry everything.** Never repeat a multi-statement transaction from the middle
- **ơ is not o.** pho does not match phở with the Vietnamese collation. Use utf8mb4_uca1400_ai_ci for that

## Deck preview

[<img src="images/deck-en.png" alt="Deck preview">](vdb-mariadb-snippets-en.pdf)
