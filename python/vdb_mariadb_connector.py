"""vDB MariaDB from Python with MariaDB Connector/Python (``pip install mariadb``).

TLS with CA + host verification, timeouts, a connection pool, retry on failover errors,
read/write split to a read replica and a Vietnamese text round trip.
Settings come from VDB_* environment variables (see README).
"""

from __future__ import annotations

import os
import time
import uuid
from collections.abc import Callable
from typing import TypeVar

import mariadb

T = TypeVar("T")
# Errors worth retrying after a failover: cannot connect, server gone / lost connection,
# connection killed, server is (now) read-only.
RETRYABLE = {2002, 2003, 2006, 2013, 2055, 1927, 1290, 1836, 4031}
TEXT = "Xin chào! Tiếng Việt: ă â đ ê ô ơ ư — Hà Nội, Đà Nẵng"
TABLE = "notes_python_connector"


def make_pool(name: str, host_var: str, port_var: str) -> mariadb.ConnectionPool:
    return mariadb.ConnectionPool(
        pool_name=name,
        pool_size=5,
        host=os.environ[host_var],
        port=int(os.environ.get(port_var, "3306")),
        user=os.environ["VDB_USER"],
        password=os.environ["VDB_PASSWORD"],
        database=os.environ["VDB_DATABASE"],
        ssl_ca=os.environ["VDB_SSL_CA"],  # CA certificate from the customer portal
        ssl_verify_cert=True,  # verify the certificate chain and the host name
        connect_timeout=5,
        read_timeout=30,
        write_timeout=30,
        autocommit=True,
    )


def with_retry(pool: mariadb.ConnectionPool, work: Callable[[mariadb.Connection], T]) -> T:
    """Run ``work`` on a pooled connection; retry transient failover errors with backoff."""
    for attempt in range(4):
        try:
            conn = pool.get_connection()
            try:
                return work(conn)
            finally:
                conn.close()  # returns the connection to the pool
        except mariadb.Error as exc:
            if exc.errno not in RETRYABLE or attempt == 3:
                raise
            time.sleep(0.2 * 2**attempt)
    raise AssertionError("unreachable")


def tls_version(conn: mariadb.Connection) -> str:
    cur = conn.cursor()
    cur.execute("SHOW SESSION STATUS LIKE 'Ssl_version'")
    row = cur.fetchone()
    if not row or not row[1]:
        raise RuntimeError("connection is not encrypted")
    return str(row[1])


def create_table(conn: mariadb.Connection) -> None:
    conn.cursor().execute(
        f"CREATE TABLE IF NOT EXISTS {TABLE} ("
        " id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,"
        " request_id CHAR(36) NOT NULL UNIQUE,"
        " body VARCHAR(255) NOT NULL"
        ") DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_uca1400_vietnamese_ai_ci"
    )


def insert_once(request_id: str) -> Callable[[mariadb.Connection], int]:
    """Idempotent insert: a retried request with the same key returns the same row id."""

    def work(conn: mariadb.Connection) -> int:
        cur = conn.cursor()
        cur.execute(
            f"INSERT INTO {TABLE} (request_id, body) VALUES (?, ?) "
            "ON DUPLICATE KEY UPDATE id = LAST_INSERT_ID(id)",
            (request_id, TEXT),
        )
        return int(cur.lastrowid)

    return work


def read_from_replica(replica: mariadb.ConnectionPool, row_id: int) -> str:
    """Replication is asynchronous: poll briefly until the row is visible."""
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:

        def work(conn: mariadb.Connection) -> tuple[str, int] | None:
            cur = conn.cursor()
            cur.execute(f"SELECT body, body LIKE 'xin chao%' FROM {TABLE} WHERE id = ?", (row_id,))
            found = cur.fetchone()
            return None if found is None else (str(found[0]), int(found[1]))

        row = with_retry(replica, work)
        if row:
            body, tone_insensitive = row
            if not tone_insensitive:
                raise RuntimeError("collation is not tone-insensitive")
            return str(body)
        time.sleep(0.3)
    raise TimeoutError("row did not reach the replica")


def main() -> None:
    primary = make_pool("primary", "VDB_HOST", "VDB_PORT")
    replica = make_pool("replica", "VDB_REPLICA_HOST", "VDB_REPLICA_PORT")
    version = with_retry(primary, tls_version)
    with_retry(primary, create_table)
    row_id = with_retry(primary, insert_once(str(uuid.uuid4())))  # writes -> primary
    body = read_from_replica(replica, row_id)  # reads -> replica
    if body != TEXT:
        raise RuntimeError(f"round trip changed the text: {body!r}")
    try:
        with_retry(replica, lambda c: c.cursor().execute(f"DELETE FROM {TABLE}"))
        raise RuntimeError("the replica accepted a write")
    except mariadb.Error as exc:
        if exc.errno not in {1290, 1836, 1142}:
            raise
    print(f"OK python/mariadb-connector: {version}, row {row_id} read back from the replica")


if __name__ == "__main__":
    main()
