package vn.hitechcloud.snippets;

import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.SQLNonTransientConnectionException;
import java.sql.SQLTransientConnectionException;
import java.sql.Statement;
import java.util.Set;
import java.util.UUID;
import org.mariadb.jdbc.MariaDbPoolDataSource;

/**
 * vDB MariaDB from Java with MariaDB Connector/J: TLS with CA + host verification, timeouts,
 * the built-in connection pool, retry on failover errors, read/write split to a read replica
 * and a Vietnamese text round trip. Settings come from VDB_* environment variables.
 */
public final class VdbMariaDb {
  private static final String TEXT = "Xin chào! Tiếng Việt: ă â đ ê ô ơ ư — Hà Nội, Đà Nẵng";
  private static final String TABLE = "notes_java";
  /** Transient errors after a failover: connection lost/killed, server is read-only. */
  private static final Set<Integer> RETRYABLE = Set.of(2002, 2003, 2006, 2013, 1927, 1290, 1836, 4031);

  @FunctionalInterface
  interface Work<T> {
    T run(Connection connection) throws SQLException;
  }

  private VdbMariaDb() {}

  private static String env(String name, String fallback) {
    String value = System.getenv(name);
    if (value != null && !value.isEmpty()) {
      return value;
    }
    if (fallback == null) {
      throw new IllegalStateException("environment variable " + name + " is required");
    }
    return fallback;
  }

  static MariaDbPoolDataSource pool(String hostVar, String portVar) throws SQLException {
    // sslMode=verify-full: verify the certificate chain against serverSslCert and the host name.
    String url = "jdbc:mariadb://" + env(hostVar, null) + ":" + env(portVar, "3306") + "/"
        + env("VDB_DATABASE", null)
        + "?sslMode=verify-full&serverSslCert=" + env("VDB_SSL_CA", null)
        + "&connectTimeout=5000&socketTimeout=30000"
        + "&maxPoolSize=5&minPoolSize=1&maxIdleTime=60"
        + "&pool=true&poolName=" + hostVar;
    MariaDbPoolDataSource pool = new MariaDbPoolDataSource(url);
    pool.setUser(env("VDB_USER", null));
    pool.setPassword(env("VDB_PASSWORD", null));
    return pool;
  }

  static boolean retryable(SQLException e) {
    return RETRYABLE.contains(e.getErrorCode())
        || e instanceof SQLTransientConnectionException
        || e instanceof SQLNonTransientConnectionException;
  }

  static <T> T withRetry(MariaDbPoolDataSource pool, Work<T> work) throws SQLException {
    for (int attempt = 0; ; attempt++) {
      try (Connection connection = pool.getConnection()) {
        return work.run(connection);
      } catch (SQLException e) {
        if (!retryable(e) || attempt == 3) {
          throw e;
        }
        try {
          Thread.sleep(200L << attempt);
        } catch (InterruptedException interrupted) {
          Thread.currentThread().interrupt();
          throw e;
        }
      }
    }
  }

  public static void main(String[] args) throws Exception {
    try (MariaDbPoolDataSource primary = pool("VDB_HOST", "VDB_PORT");
        MariaDbPoolDataSource replica = pool("VDB_REPLICA_HOST", "VDB_REPLICA_PORT")) {
      String tls = withRetry(primary, c -> {
        try (Statement s = c.createStatement();
            ResultSet r = s.executeQuery("SHOW SESSION STATUS LIKE 'Ssl_version'")) {
          return r.next() ? r.getString(2) : "";
        }
      });
      if (tls.isEmpty()) {
        throw new IllegalStateException("connection is not encrypted");
      }
      withRetry(primary, c -> {
        try (Statement s = c.createStatement()) {
          return s.executeUpdate("CREATE TABLE IF NOT EXISTS " + TABLE + " ("
              + " id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,"
              + " request_id CHAR(36) NOT NULL UNIQUE,"
              + " body VARCHAR(255) NOT NULL"
              + ") DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_uca1400_vietnamese_ai_ci");
        }
      });

      // Idempotent insert: a retry with the same request_id returns the same row id.
      String requestId = UUID.randomUUID().toString();
      long id = withRetry(primary, c -> {
        try (PreparedStatement p = c.prepareStatement(
            "INSERT INTO " + TABLE + " (request_id, body) VALUES (?, ?) "
                + "ON DUPLICATE KEY UPDATE id = LAST_INSERT_ID(id)",
            Statement.RETURN_GENERATED_KEYS)) {
          p.setString(1, requestId);
          p.setString(2, TEXT);
          p.executeUpdate();
          try (ResultSet keys = p.getGeneratedKeys()) {
            keys.next();
            return keys.getLong(1);
          }
        }
      });

      // Reads go to the replica; replication is asynchronous, so poll briefly.
      String body = null;
      boolean toneFree = false;
      long deadline = System.nanoTime() + 15_000_000_000L;
      while (body == null && System.nanoTime() < deadline) {
        String[] row = withRetry(replica, c -> {
          try (PreparedStatement p = c.prepareStatement(
              "SELECT body, body LIKE 'xin chao%' FROM " + TABLE + " WHERE id = ?")) {
            p.setLong(1, id);
            try (ResultSet r = p.executeQuery()) {
              return r.next() ? new String[] {r.getString(1), r.getString(2)} : null;
            }
          }
        });
        if (row == null) {
          Thread.sleep(300);
        } else {
          body = row[0];
          toneFree = "1".equals(row[1]);
        }
      }
      if (!TEXT.equals(body) || !toneFree) {
        throw new IllegalStateException("round trip failed: " + body);
      }
      try (Connection c = replica.getConnection(); Statement s = c.createStatement()) {
        s.executeUpdate("DELETE FROM " + TABLE);
        throw new IllegalStateException("the replica accepted a write");
      } catch (SQLException e) {
        if (!Set.of(1290, 1836, 1142).contains(e.getErrorCode())) {
          throw e;
        }
      }
      System.out.println("OK java/connector-j: " + tls + ", row " + id + " read back from the replica");
    }
  }
}
