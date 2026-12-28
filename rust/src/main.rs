//! vDB MariaDB from Rust with sqlx (MySQL driver): TLS with CA + host verification, timeouts,
//! a connection pool, retry on failover errors, read/write split to a read replica and a
//! Vietnamese text round trip. Settings come from VDB_* environment variables.

use std::future::Future;
use std::time::{Duration, Instant};

use sqlx::mysql::{
    MySqlConnectOptions, MySqlDatabaseError, MySqlPool, MySqlPoolOptions, MySqlSslMode,
};
use sqlx::Row;

const TEXT: &str = "Xin chào! Tiếng Việt: ă â đ ê ô ơ ư — Hà Nội, Đà Nẵng";
const TABLE: &str = "notes_rust";
/// Transient errors after a failover: connection lost/killed, server is read-only.
const RETRYABLE: [u16; 6] = [2006, 2013, 1927, 1290, 1836, 4031];
const READ_ONLY: [u16; 3] = [1290, 1836, 1142];

type Result<T> = std::result::Result<T, Box<dyn std::error::Error + Send + Sync>>;

fn env(name: &str, fallback: Option<&str>) -> Result<String> {
    match std::env::var(name) {
        Ok(value) if !value.is_empty() => Ok(value),
        _ => fallback
            .map(str::to_owned)
            .ok_or_else(|| format!("environment variable {name} is required").into()),
    }
}

async fn pool(host_var: &str, port_var: &str) -> Result<MySqlPool> {
    let options = MySqlConnectOptions::new()
        .host(&env(host_var, None)?)
        .port(env(port_var, Some("3306"))?.parse()?)
        .username(&env("VDB_USER", None)?)
        .password(&env("VDB_PASSWORD", None)?)
        .database(&env("VDB_DATABASE", None)?)
        .ssl_mode(MySqlSslMode::VerifyIdentity) // verify the chain and the host name
        .ssl_ca(env("VDB_SSL_CA", None)?) // CA from the customer portal
        .charset("utf8mb4");
    Ok(MySqlPoolOptions::new()
        .max_connections(5)
        .acquire_timeout(Duration::from_secs(5))
        .idle_timeout(Duration::from_secs(60))
        .max_lifetime(Duration::from_secs(300)) // recycle so failover DNS changes are picked up
        .connect_lazy_with(options))
}

fn error_number(error: &sqlx::Error) -> Option<u16> {
    match error {
        sqlx::Error::Database(db) => db
            .try_downcast_ref::<MySqlDatabaseError>()
            .map(MySqlDatabaseError::number),
        _ => None,
    }
}

fn retryable(error: &sqlx::Error) -> bool {
    matches!(error, sqlx::Error::Io(_) | sqlx::Error::PoolTimedOut)
        || error_number(error).is_some_and(|n| RETRYABLE.contains(&n))
}

async fn with_retry<T, F, Fut>(mut work: F) -> std::result::Result<T, sqlx::Error>
where
    F: FnMut() -> Fut,
    Fut: Future<Output = std::result::Result<T, sqlx::Error>>,
{
    let mut attempt = 0;
    loop {
        match work().await {
            Err(error) if attempt < 3 && retryable(&error) => {
                tokio::time::sleep(Duration::from_millis(200 << attempt)).await;
                attempt += 1;
            }
            result => return result,
        }
    }
}

#[tokio::main]
async fn main() -> Result<()> {
    let primary = pool("VDB_HOST", "VDB_PORT").await?;
    let replica = pool("VDB_REPLICA_HOST", "VDB_REPLICA_PORT").await?;

    let tls: String = with_retry(|| {
        sqlx::query_scalar(
            "SELECT VARIABLE_VALUE FROM information_schema.SESSION_STATUS WHERE VARIABLE_NAME = 'Ssl_version'",
        )
        .fetch_one(&primary)
    })
    .await?;
    if tls.is_empty() {
        return Err("connection is not encrypted".into());
    }
    let ddl = format!(
        "CREATE TABLE IF NOT EXISTS {TABLE} (
           id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
           request_id CHAR(36) NOT NULL UNIQUE,
           body VARCHAR(255) NOT NULL
         ) DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_uca1400_vietnamese_ai_ci"
    );
    with_retry(|| sqlx::query(&ddl).execute(&primary)).await?;

    // Idempotent insert: a retry with the same request_id returns the same row id.
    let request_id = uuid::Uuid::new_v4().to_string();
    let insert = format!(
        "INSERT INTO {TABLE} (request_id, body) VALUES (?, ?) ON DUPLICATE KEY UPDATE id = LAST_INSERT_ID(id)"
    );
    let id = with_retry(|| {
        sqlx::query(&insert)
            .bind(&request_id)
            .bind(TEXT)
            .execute(&primary)
    })
    .await?
    .last_insert_id();

    // Reads go to the replica; replication is asynchronous, so poll briefly.
    let select =
        format!("SELECT body, body LIKE 'xin chao%' AS tone_free FROM {TABLE} WHERE id = ?");
    let deadline = Instant::now() + Duration::from_secs(15);
    let row = loop {
        if let Some(row) =
            with_retry(|| sqlx::query(&select).bind(id).fetch_optional(&replica)).await?
        {
            break row;
        }
        if Instant::now() > deadline {
            return Err("row did not reach the replica".into());
        }
        tokio::time::sleep(Duration::from_millis(300)).await;
    };
    let body: String = row.try_get("body")?;
    let tone_free: i64 = row.try_get("tone_free")?;
    if body != TEXT || tone_free != 1 {
        return Err(format!("round trip failed: {body:?} tone_free={tone_free}").into());
    }

    let write = sqlx::query(&format!("DELETE FROM {TABLE}"))
        .execute(&replica)
        .await;
    match write {
        Err(ref error) if error_number(error).is_some_and(|n| READ_ONLY.contains(&n)) => {}
        other => return Err(format!("replica write should be refused, got {other:?}").into()),
    }
    println!("OK rust/sqlx: {tls}, row {id} read back from the replica");
    primary.close().await;
    replica.close().await;
    Ok(())
}
