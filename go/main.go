// Command vdb-mariadb connects to vDB MariaDB with database/sql + go-sql-driver/mysql:
// TLS with CA + host verification, timeouts, pool limits, retry on failover errors,
// read/write split to a read replica and a Vietnamese text round trip.
// Settings come from VDB_* environment variables (see README).
package main

import (
	"context"
	"crypto/rand"
	"crypto/tls"
	"crypto/x509"
	"database/sql"
	"encoding/hex"
	"errors"
	"fmt"
	"log"
	"net"
	"os"
	"strconv"
	"time"

	"github.com/go-sql-driver/mysql"
)

const (
	text  = "Xin chào! Tiếng Việt: ă â đ ê ô ơ ư — Hà Nội, Đà Nẵng"
	table = "notes_go"
)

// Transient errors after a failover: connection lost/killed, server is read-only.
var retryable = map[uint16]bool{1927: true, 1290: true, 1836: true, 4031: true, 2006: true, 2013: true}

func env(name, fallback string) string {
	if v := os.Getenv(name); v != "" {
		return v
	}
	if fallback == "" {
		log.Fatalf("environment variable %s is required", name)
	}
	return fallback
}

// registerTLS registers a tls.Config that trusts only the vDB CA and verifies the host name.
func registerTLS(name, caFile, serverName string) error {
	pem, err := os.ReadFile(caFile)
	if err != nil {
		return err
	}
	roots := x509.NewCertPool()
	if !roots.AppendCertsFromPEM(pem) {
		return errors.New("no certificate in " + caFile)
	}
	return mysql.RegisterTLSConfig(name, &tls.Config{
		RootCAs:    roots,
		ServerName: serverName,
		MinVersion: tls.VersionTLS12,
	})
}

func open(hostVar, portVar string) (*sql.DB, error) {
	host := env(hostVar, "")
	tlsName := "vdb-" + hostVar
	if err := registerTLS(tlsName, env("VDB_SSL_CA", ""), host); err != nil {
		return nil, err
	}
	cfg := mysql.NewConfig()
	cfg.Net = "tcp"
	cfg.Addr = net.JoinHostPort(host, env(portVar, "3306"))
	cfg.User = env("VDB_USER", "")
	cfg.Passwd = env("VDB_PASSWORD", "")
	cfg.DBName = env("VDB_DATABASE", "")
	cfg.TLSConfig = tlsName
	cfg.Timeout = 5 * time.Second
	cfg.ReadTimeout = 30 * time.Second
	cfg.WriteTimeout = 30 * time.Second
	cfg.Collation = "utf8mb4_general_ci" // handshake collation; tables use their own
	cfg.ParseTime = true
	connector, err := mysql.NewConnector(cfg)
	if err != nil {
		return nil, err
	}
	db := sql.OpenDB(connector)
	db.SetMaxOpenConns(10)
	db.SetMaxIdleConns(5)
	db.SetConnMaxLifetime(5 * time.Minute) // recycle connections so failover DNS changes are picked up
	db.SetConnMaxIdleTime(time.Minute)
	return db, nil
}

func isRetryable(err error) bool {
	var me *mysql.MySQLError
	if errors.As(err, &me) {
		return retryable[me.Number]
	}
	var ne net.Error
	return errors.Is(err, mysql.ErrInvalidConn) || errors.As(err, &ne)
}

func withRetry(ctx context.Context, work func(context.Context) error) error {
	for attempt := 0; ; attempt++ {
		err := work(ctx)
		if err == nil || !isRetryable(err) || attempt == 3 {
			return err
		}
		select {
		case <-ctx.Done():
			return ctx.Err()
		case <-time.After(time.Duration(200<<attempt) * time.Millisecond):
		}
	}
}

func newRequestID() string {
	b := make([]byte, 16)
	if _, err := rand.Read(b); err != nil {
		panic(err)
	}
	return hex.EncodeToString(b)
}

func run(ctx context.Context) error {
	primary, err := open("VDB_HOST", "VDB_PORT")
	if err != nil {
		return err
	}
	defer primary.Close()
	replica, err := open("VDB_REPLICA_HOST", "VDB_REPLICA_PORT")
	if err != nil {
		return err
	}
	defer replica.Close()

	var name, version string
	if err := withRetry(ctx, func(ctx context.Context) error {
		return primary.QueryRowContext(ctx, "SHOW SESSION STATUS LIKE 'Ssl_version'").Scan(&name, &version)
	}); err != nil {
		return err
	}
	if version == "" {
		return errors.New("connection is not encrypted")
	}
	if err := withRetry(ctx, func(ctx context.Context) error {
		_, err := primary.ExecContext(ctx, `CREATE TABLE IF NOT EXISTS `+table+` (
			id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
			request_id CHAR(32) NOT NULL UNIQUE,
			body VARCHAR(255) NOT NULL
		) DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_uca1400_vietnamese_ai_ci`)
		return err
	}); err != nil {
		return err
	}

	// Idempotent insert: a retry with the same request_id returns the same row id.
	requestID := newRequestID()
	var id int64
	if err := withRetry(ctx, func(ctx context.Context) error {
		res, err := primary.ExecContext(ctx, "INSERT INTO "+table+" (request_id, body) VALUES (?, ?) "+
			"ON DUPLICATE KEY UPDATE id = LAST_INSERT_ID(id)", requestID, text)
		if err != nil {
			return err
		}
		id, err = res.LastInsertId()
		return err
	}); err != nil {
		return err
	}

	// Reads go to the replica; replication is asynchronous, so poll briefly.
	var body string
	var toneFree bool
	deadline := time.Now().Add(15 * time.Second)
	for {
		err := withRetry(ctx, func(ctx context.Context) error {
			return replica.QueryRowContext(ctx,
				"SELECT body, body LIKE 'xin chao%' FROM "+table+" WHERE id = ?", id).Scan(&body, &toneFree)
		})
		if err == nil {
			break
		}
		if !errors.Is(err, sql.ErrNoRows) || time.Now().After(deadline) {
			return fmt.Errorf("read from replica: %w", err)
		}
		time.Sleep(300 * time.Millisecond)
	}
	if body != text || !toneFree {
		return fmt.Errorf("round trip failed: %q tone-free=%v", body, toneFree)
	}
	_, err = replica.ExecContext(ctx, "DELETE FROM "+table)
	var me *mysql.MySQLError
	if !errors.As(err, &me) || (me.Number != 1290 && me.Number != 1836 && me.Number != 1142) {
		return fmt.Errorf("replica write should be refused, got %v", err)
	}
	fmt.Println("OK go/go-sql-driver: " + version + ", row " + strconv.FormatInt(id, 10) + " read back from the replica")
	return nil
}

func main() {
	ctx, cancel := context.WithTimeout(context.Background(), 60*time.Second)
	defer cancel()
	if err := run(ctx); err != nil {
		log.Fatal(err)
	}
}
