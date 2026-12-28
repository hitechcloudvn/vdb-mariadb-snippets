// vDB MariaDB from .NET with MySqlConnector: TLS with CA + host verification, timeouts,
// the built-in connection pool, retry on failover errors, read/write split to a read replica
// and a Vietnamese text round trip. Settings come from VDB_* environment variables.
using MySqlConnector;

const string Text = "Xin chào! Tiếng Việt: ă â đ ê ô ơ ư — Hà Nội, Đà Nẵng";
const string Table = "notes_dotnet";
// Transient errors after a failover: connection lost/killed, server is read-only.
int[] retryable = [2002, 2003, 2006, 2013, 1927, 1290, 1836, 4031];
int[] readOnlyErrors = [1290, 1836, 1142];

static string Env(string name, string? fallback = null) =>
    Environment.GetEnvironmentVariable(name) is { Length: > 0 } value
        ? value
        : fallback ?? throw new InvalidOperationException($"environment variable {name} is required");

static string ConnectionString(string hostVar, string portVar) => new MySqlConnectionStringBuilder
{
    Server = Env(hostVar),
    Port = uint.Parse(Env(portVar, "3306"), System.Globalization.CultureInfo.InvariantCulture),
    UserID = Env("VDB_USER"),
    Password = Env("VDB_PASSWORD"),
    Database = Env("VDB_DATABASE"),
    SslMode = MySqlSslMode.VerifyFull,   // verify the chain and the host name
    SslCa = Env("VDB_SSL_CA"),           // CA from the customer portal
    ConnectionTimeout = 5,
    DefaultCommandTimeout = 30,
    Pooling = true,                      // pool per distinct connection string
    MinimumPoolSize = 0,
    MaximumPoolSize = 10,
    ConnectionLifeTime = 300,            // recycle so failover DNS changes are picked up
    CharacterSet = "utf8mb4",
}.ConnectionString;

var primary = ConnectionString("VDB_HOST", "VDB_PORT");
var replica = ConnectionString("VDB_REPLICA_HOST", "VDB_REPLICA_PORT");

async Task<T> WithRetry<T>(string connectionString, Func<MySqlConnection, Task<T>> work)
{
    for (var attempt = 0; ; attempt++)
    {
        try
        {
            await using var connection = new MySqlConnection(connectionString);
            await connection.OpenAsync();
            return await work(connection);
        }
        catch (MySqlException e) when (attempt < 3 && (retryable.Contains(e.Number) || e.IsTransient))
        {
            await Task.Delay(200 << attempt);
        }
    }
}

static async Task<object?> Scalar(MySqlConnection c, string sql, params (string Name, object Value)[] args)
{
    await using var command = new MySqlCommand(sql, c);
    foreach (var (name, value) in args)
    {
        command.Parameters.AddWithValue(name, value);
    }
    return await command.ExecuteScalarAsync();
}

var tls = (string?)await WithRetry(primary, c => Scalar(c, "SELECT VARIABLE_VALUE FROM information_schema.SESSION_STATUS WHERE VARIABLE_NAME = 'Ssl_version'"));
if (string.IsNullOrEmpty(tls))
{
    throw new InvalidOperationException("connection is not encrypted");
}
await WithRetry(primary, c => Scalar(c, $"""
    CREATE TABLE IF NOT EXISTS {Table} (
      id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
      request_id CHAR(36) NOT NULL UNIQUE,
      body VARCHAR(255) NOT NULL
    ) DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_uca1400_vietnamese_ai_ci
    """));

// Idempotent insert: a retry with the same request_id returns the same row id.
var requestId = Guid.NewGuid().ToString();
var id = await WithRetry(primary, async c =>
{
    await using var command = new MySqlCommand(
        $"INSERT INTO {Table} (request_id, body) VALUES (@rid, @body) ON DUPLICATE KEY UPDATE id = LAST_INSERT_ID(id)", c);
    command.Parameters.AddWithValue("@rid", requestId);
    command.Parameters.AddWithValue("@body", Text);
    await command.ExecuteNonQueryAsync();
    return command.LastInsertedId;
});

// Reads go to the replica; replication is asynchronous, so poll briefly.
(string Body, bool ToneFree)? row = null;
var deadline = DateTime.UtcNow.AddSeconds(15);
while (row is null && DateTime.UtcNow < deadline)
{
    row = await WithRetry<(string, bool)?>(replica, async c =>
    {
        await using var command = new MySqlCommand(
            $"SELECT body, body LIKE 'xin chao%' FROM {Table} WHERE id = @id", c);
        command.Parameters.AddWithValue("@id", id);
        await using var reader = await command.ExecuteReaderAsync();
        return await reader.ReadAsync() ? (reader.GetString(0), reader.GetInt64(1) == 1) : null;
    });
    if (row is null)
    {
        await Task.Delay(300);
    }
}
if (row is not { Body: Text, ToneFree: true })
{
    throw new InvalidOperationException($"round trip failed: {row}");
}
try
{
    await WithRetry(replica, c => Scalar(c, $"DELETE FROM {Table}"));
    throw new InvalidOperationException("the replica accepted a write");
}
catch (MySqlException e) when (readOnlyErrors.Contains(e.Number))
{
    // expected: the replica is read-only
}
Console.WriteLine($"OK dotnet/mysqlconnector: {tls}, row {id} read back from the replica");
