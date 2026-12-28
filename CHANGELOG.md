# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- Connection snippets for Python (MariaDB Connector/Python, PyMySQL), Node.js (`mariadb`),
  PHP PDO, Go (go-sql-driver/mysql), Java (Connector/J), .NET (MySqlConnector), Ruby (mysql2)
  and Rust (sqlx): TLS with host verification, timeouts, pooling, failover retry,
  read/write split and a Vietnamese round trip.
- Scripts for a TLS-only primary + GTID replica and a throwaway CA.
- CI running every snippet against MariaDB 10.11, 11.4 and 11.8.
