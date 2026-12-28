#!/usr/bin/env bash
# Start a TLS-only MariaDB primary (127.0.0.1:3306) and a GTID read replica (127.0.0.1:3307)
# for testing the snippets. usage: scripts/start-mariadb.sh [version]   (default 11.4)
# Needs: docker, certs from scripts/gen-certs.sh, env VDB_PASSWORD and DB_ROOT_PASSWORD.
set -euo pipefail
cd "$(dirname "$0")/.."
version=${1:-11.4}
: "${VDB_PASSWORD:?set VDB_PASSWORD}" "${DB_ROOT_PASSWORD:?set DB_ROOT_PASSWORD}"
certs=$(pwd)/certs
network=vdb-snippets

docker network inspect "$network" >/dev/null 2>&1 || docker network create "$network" >/dev/null

start() { # name port server-id extra-args...
  local name=$1 port=$2 id=$3
  shift 3
  docker rm -f "$name" >/dev/null 2>&1 || true
  docker run -d --name "$name" --hostname "$name" --network "$network" -p "127.0.0.1:$port:3306" \
    -v "$certs:/certs:ro" \
    -e MARIADB_ROOT_PASSWORD="$DB_ROOT_PASSWORD" -e MARIADB_DATABASE=appdb \
    -e MARIADB_USER=app -e MARIADB_PASSWORD="$VDB_PASSWORD" \
    --health-cmd "healthcheck.sh --connect --innodb_initialized" --health-interval 3s --health-retries 40 \
    "mariadb:$version" \
    --ssl-ca=/certs/ca.pem --ssl-cert=/certs/server-cert.pem --ssl-key=/certs/server-key.pem \
    --require-secure-transport=ON --server-id="$id" \
    --character-set-server=utf8mb4 --collation-server=utf8mb4_uca1400_vietnamese_ai_ci "$@" >/dev/null
}

wait_healthy() {
  for _ in $(seq 80); do
    [ "$(docker inspect -f '{{.State.Health.Status}}' "$1")" = healthy ] && return 0
    sleep 2
  done
  docker logs "$1"
  return 1
}

sql() { # container statement
  docker exec -e MYSQL_PWD="$DB_ROOT_PASSWORD" "$1" mariadb -uroot --default-character-set=utf8mb4 -e "$2"
}

start primary 3306 1 --log-bin=primary-bin --binlog-format=ROW
start replica 3307 2 --read-only=1 --relay-log=replica-relay
wait_healthy primary
wait_healthy replica

sql primary "CREATE USER IF NOT EXISTS 'repl'@'%' IDENTIFIED BY '$DB_ROOT_PASSWORD' REQUIRE SSL;
             GRANT REPLICATION SLAVE ON *.* TO 'repl'@'%';
             ALTER USER 'app'@'%' REQUIRE SSL;"
# Both servers ran the same image init (which the primary binlogged, e.g. CREATE USER app),
# so start replicating from the primary's current position instead of from the beginning.
pos=$(docker exec -e MYSQL_PWD="$DB_ROOT_PASSWORD" primary mariadb -uroot -N -B -e "SELECT @@gtid_binlog_pos")
sql replica "STOP SLAVE;
             SET GLOBAL gtid_slave_pos = '$pos';
             CHANGE MASTER TO MASTER_HOST='primary', MASTER_USER='repl', MASTER_PASSWORD='$DB_ROOT_PASSWORD',
               MASTER_SSL=1, MASTER_SSL_CA='/certs/ca.pem', MASTER_SSL_VERIFY_SERVER_CERT=1,
               MASTER_USE_GTID=slave_pos, MASTER_CONNECT_RETRY=2;
             START SLAVE;
             ALTER USER 'app'@'%' REQUIRE SSL;"

for _ in $(seq 30); do
  status=$(sql replica "SHOW SLAVE STATUS\G")
  if grep -q "Slave_SQL_Running: Yes" <<<"$status" && grep -q "Slave_IO_Running: Yes" <<<"$status"; then
    echo "primary 127.0.0.1:3306 + replica 127.0.0.1:3307 ready (MariaDB $version, TLS only)"
    exit 0
  fi
  sleep 2
done
sql replica "SHOW SLAVE STATUS\G"
exit 1
