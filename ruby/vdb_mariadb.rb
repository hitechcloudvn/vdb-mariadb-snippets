# frozen_string_literal: true

# vDB MariaDB from Ruby with mysql2 + connection_pool: TLS with CA + host verification,
# timeouts, a connection pool, retry on failover errors, read/write split to a read replica
# and a Vietnamese text round trip. Settings come from VDB_* environment variables.
require "connection_pool"
require "mysql2"
require "securerandom"

TEXT = "Xin chào! Tiếng Việt: ă â đ ê ô ơ ư — Hà Nội, Đà Nẵng"
TABLE = "notes_ruby"
# Transient errors after a failover: connection lost/killed, server is read-only.
RETRYABLE = [2002, 2003, 2006, 2013, 1927, 1290, 1836, 4031].freeze
READ_ONLY = [1290, 1836, 1142].freeze

def env(name, fallback = nil)
  value = ENV.fetch(name, "")
  return value unless value.empty?
  raise ArgumentError, "environment variable #{name} is required" if fallback.nil?

  fallback
end

def make_pool(host_var, port_var)
  ConnectionPool.new(size: 5, timeout: 10) do
    Mysql2::Client.new(
      host: env(host_var),
      port: Integer(env(port_var, "3306")),
      username: env("VDB_USER"),
      password: env("VDB_PASSWORD"),
      database: env("VDB_DATABASE"),
      encoding: "utf8mb4",
      sslca: env("VDB_SSL_CA"),   # CA from the customer portal
      ssl_mode: :verify_identity, # verify the chain and the host name
      connect_timeout: 5,
      read_timeout: 30,
      write_timeout: 30,
      reconnect: false
    )
  end
end

def with_retry(pool, &)
  attempt = 0
  begin
    pool.with(&)
  rescue Mysql2::Error => e
    raise unless RETRYABLE.include?(e.error_number) && attempt < 3

    pool.reload(&:close) # drop connections that may point at the old primary
    sleep(0.2 * (2**attempt))
    attempt += 1
    retry
  end
end

primary = make_pool("VDB_HOST", "VDB_PORT")
replica = make_pool("VDB_REPLICA_HOST", "VDB_REPLICA_PORT")

tls = with_retry(primary) { |c| c.query("SHOW SESSION STATUS LIKE 'Ssl_version'").first&.fetch("Value") }
raise "connection is not encrypted" if tls.to_s.empty?

with_retry(primary) do |c|
  c.query(<<~SQL)
    CREATE TABLE IF NOT EXISTS #{TABLE} (
      id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
      request_id CHAR(36) NOT NULL UNIQUE,
      body VARCHAR(255) NOT NULL
    ) DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_uca1400_vietnamese_ai_ci
  SQL
end

# Idempotent insert: a retry with the same request_id returns the same row id.
request_id = SecureRandom.uuid
id = with_retry(primary) do |c|
  c.prepare("INSERT INTO #{TABLE} (request_id, body) VALUES (?, ?) " \
            "ON DUPLICATE KEY UPDATE id = LAST_INSERT_ID(id)").execute(request_id, TEXT)
  c.last_id
end

# Reads go to the replica; replication is asynchronous, so poll briefly.
row = nil
deadline = Process.clock_gettime(Process::CLOCK_MONOTONIC) + 15
while row.nil? && Process.clock_gettime(Process::CLOCK_MONOTONIC) < deadline
  row = with_retry(replica) do |c|
    c.prepare("SELECT body, body LIKE 'xin chao%' AS tone_free FROM #{TABLE} WHERE id = ?").execute(id).first
  end
  sleep 0.3 if row.nil?
end
raise "round trip failed: #{row.inspect}" unless row && row["body"] == TEXT && row["tone_free"] == 1

begin
  replica.with { |c| c.query("DELETE FROM #{TABLE}") }
  raise "the replica accepted a write"
rescue Mysql2::Error => e
  raise unless READ_ONLY.include?(e.error_number)
end
puts "OK ruby/mysql2: #{tls}, row #{id} read back from the replica"
