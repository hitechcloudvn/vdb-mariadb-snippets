"""vDB MariaDB from Python with PyMySQL (pure Python, ``pip install PyMySQL``).

TLS with CA + host verification, timeouts, a small connection pool, retry on failover
errors, read/write split to a read replica and a Vietnamese text round trip.
Settings come from VDB_* environment variables (see README).
"""

from __future__ import annotations

import os
import queue
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any, TypeVar

import pymysql
from pymysql.connections import Connection

T = TypeVar("T")
RETRYABLE = {2002, 2003, 2006, 2013, 2055, 1927, 1290, 1836, 4031}
TEXT = "Xin chào! Tiếng Việt: ă â đ ê ô ơ ư — Hà Nội, Đà Nẵng"
TABLE = "notes_python_pymysql"


class Pool:
    """Minimal thread-safe pool (PyMySQL has none). In larger apps use SQLAlchemy's pool."""

    def __init__(self, host_var: str, port_var: str, size: int = 5) -> None:
        self._idle: queue.LifoQueue[Connection[Any]] = queue.LifoQueue(maxsize=size)
        self._params: dict[str, Any] = {
            "host": os.environ[host_var],
            "port": int(os.environ.get(port_var, "3306")),
            "user": os.environ["VDB_USER"],
            "password": os.environ["VDB_PASSWORD"],
            "database": os.environ["VDB_DATABASE"],
            "charset": "utf8mb4",
            "ssl": {"ca": os.environ["VDB_SSL_CA"]},  # CA from the customer portal
            "ssl_verify_cert": True,
            "ssl_verify_identity": True,  # host name must match the certificate
            "connect_timeout": 5,
            "read_timeout": 30,
            "write_timeout": 30,
            "autocommit": True,
        }

    @contextmanager
    def connection(self) -> Iterator[Connection[Any]]:
        try:
            conn = self._idle.get_nowait()
            conn.ping(reconnect=True)
        except queue.Empty:
            conn = pymysql.connect(**self._params)
        try:
            yield conn
        except pymysql.MySQLError:
            conn.close()  # never return a possibly broken connection
            raise
        try:
            self._idle.put_nowait(conn)
        except queue.Full:
            conn.close()


def errno(exc: pymysql.MySQLError) -> int:
    return int(exc.args[0]) if exc.args and isinstance(exc.args[0], int) else 0


def with_retry(pool: Pool, work: Callable[[Connection[Any]], T]) -> T:
    for attempt in range(4):
        try:
            with pool.connection() as conn:
                return work(conn)
        except pymysql.MySQLError as exc:
            if errno(exc) not in RETRYABLE or attempt == 3:
                raise
            time.sleep(0.2 * 2**attempt)
    raise AssertionError("unreachable")


def query_one(conn: Connection[Any], sql: str, args: tuple[Any, ...] = ()) -> Any:
    with conn.cursor() as cur:
        cur.execute(sql, args)
        return cur.fetchone()


def main() -> None:
    primary = Pool("VDB_HOST", "VDB_PORT")
    replica = Pool("VDB_REPLICA_HOST", "VDB_REPLICA_PORT")
    version = with_retry(primary, lambda c: query_one(c, "SHOW SESSION STATUS LIKE 'Ssl_version'"))
    if not version or not version[1]:
        raise RuntimeError("connection is not encrypted")
    with_retry(
        primary,
        lambda c: query_one(
            c,
            f"CREATE TABLE IF NOT EXISTS {TABLE} ("
            " id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,"
            " request_id CHAR(36) NOT NULL UNIQUE,"
            " body VARCHAR(255) NOT NULL"
            ") DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_uca1400_vietnamese_ai_ci",
        ),
    )
    request_id = str(uuid.uuid4())

    def insert(conn: Connection[Any]) -> int:
        # Idempotent: retrying with the same request_id returns the same row.
        with conn.cursor() as cur:
            cur.execute(
                f"INSERT INTO {TABLE} (request_id, body) VALUES (%s, %s) "
                "ON DUPLICATE KEY UPDATE id = LAST_INSERT_ID(id)",
                (request_id, TEXT),
            )
            return int(cur.lastrowid)

    row_id = with_retry(primary, insert)
    deadline = time.monotonic() + 15
    row = None
    while row is None and time.monotonic() < deadline:
        row = with_retry(
            replica,
            lambda c: query_one(
                c, f"SELECT body, body LIKE 'xin chao%%' FROM {TABLE} WHERE id = %s", (row_id,)
            ),
        )
        if row is None:
            time.sleep(0.3)
    if row is None:
        raise TimeoutError("row did not reach the replica")
    if row[0] != TEXT or not row[1]:
        raise RuntimeError(f"round trip failed: {row!r}")
    try:
        with_retry(replica, lambda c: query_one(c, f"DELETE FROM {TABLE}"))
        raise RuntimeError("the replica accepted a write")
    except pymysql.MySQLError as exc:
        if errno(exc) not in {1290, 1836, 1142}:
            raise
    print(f"OK python/pymysql: {version[1]}, row {row_id} read back from the replica")


if __name__ == "__main__":
    main()
