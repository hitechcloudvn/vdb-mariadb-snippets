<p align="center"><img src="docs/presentation/images/banner-vi.png" alt="Mã kết nối vDB MariaDB bằng 8 ngôn ngữ: Chín chương trình nhỏ kết nối MariaDB đúng cách: TLS có kiểm tra, pool, thử lại, đọc replica"></p>

# Mã kết nối vDB MariaDB bằng 8 ngôn ngữ

[English](README.md) · **Tiếng Việt**

Mã kết nối để bạn chép vào ứng dụng dùng HiTechCloud vDB MariaDB. Có chín chương trình chạy được bằng tám ngôn ngữ: Python (hai driver), Node.js, PHP, Go, Java, .NET, Ruby và Rust. Chương trình nào cũng làm đủ sáu việc giống nhau, nên bạn dễ so sánh driver hoặc đổi ngôn ngữ mà không sót bước. CI chạy tất cả trên MariaDB 10.11, 11.4 và 11.8.

> Dự án độc lập của HiTechCloud. Không phải sản phẩm chính thức của, và không được MariaDB Foundation hay MariaDB plc bảo trợ. MariaDB là nhãn hiệu của MariaDB plc / MariaDB Foundation.

**Showcase**: [tính năng, luồng xử lý, thành phần](docs/presentation/SHOWCASE.vi.md) · **Bài giới thiệu**: [PowerPoint](docs/presentation/vdb-mariadb-snippets-vi.pptx), [PDF](docs/presentation/vdb-mariadb-snippets-vi.pdf)

<p align="center"><img src="docs/presentation/images/features-vi.png" alt="Sáu việc đoạn mã nào cũng làm: TLS có kiểm tra; Timeout; Pool kết nối; Thử lại khi failover; Tách đọc/ghi; Văn bản tiếng Việt"></p>

## Cách hoạt động

<p align="center"><img src="docs/presentation/images/flow-vi.png" alt="Kết nối → Ghi → Đọc → Kiểm tra → Báo kết quả"></p>

## Mỗi đoạn mã làm gì

| | Đoạn mã làm gì |
|---|---|
| **TLS** | Chỉ tin chứng chỉ CA lấy từ cổng khách hàng và kiểm tra tên máy chủ |
| **Timeout** | Timeout kết nối, đọc/ghi (hoặc truy vấn) |
| **Pool** | Dùng pool của driver (hoặc pool tối giản khi driver không có) |
| **Thử lại khi failover** | Thử lại lỗi tạm thời (mất kết nối, bị kill, chuyển sang read-only khi đổi vai trò) với backoff luỹ thừa; lệnh INSERT idempotent nên thử lại không tạo dòng trùng |
| **Tách đọc/ghi** | Ghi vào primary, đọc từ read replica (chờ ngắn do trễ sao chép); kiểm tra replica từ chối ghi |
| **Tiếng Việt** | Kết nối `utf8mb4`, bảng dùng `utf8mb4_uca1400_vietnamese_ai_ci`, ghi rồi đọc lại đúng `ă â đ ê ô ơ ư` và `LIKE 'xin chao%'` không phân biệt dấu thanh |

| Ngôn ngữ | Driver | Tệp |
|---|---|---|
| Python | [MariaDB Connector/Python](https://pypi.org/project/mariadb/) | [`python/vdb_mariadb_connector.py`](python/vdb_mariadb_connector.py) |
| Python | [PyMySQL](https://pypi.org/project/PyMySQL/) (thuần Python) | [`python/vdb_pymysql.py`](python/vdb_pymysql.py) |
| Node.js | [`mariadb`](https://www.npmjs.com/package/mariadb) | [`node/vdb-mariadb.mjs`](node/vdb-mariadb.mjs) |
| PHP 8.4 | PDO (`pdo_mysql`) | [`php/vdb-mariadb.php`](php/vdb-mariadb.php) |
| Go | [go-sql-driver/mysql](https://github.com/go-sql-driver/mysql) + `database/sql` | [`go/main.go`](go/main.go) |
| Java 21 | [MariaDB Connector/J](https://mariadb.com/docs/connectors/mariadb-connector-j/) | [`java/src/main/java/…/VdbMariaDb.java`](java/src/main/java/vn/hitechcloud/snippets/VdbMariaDb.java) |
| .NET 8 | [MySqlConnector](https://mysqlconnector.net/) | [`dotnet/Program.cs`](dotnet/Program.cs) |
| Ruby | [mysql2](https://github.com/brianmario/mysql2) + connection_pool | [`ruby/vdb_mariadb.rb`](ruby/vdb_mariadb.rb) |
| Rust | [sqlx](https://github.com/launchbadge/sqlx) (driver MySQL, rustls) | [`rust/src/main.rs`](rust/src/main.rs) |

## Kết nối tới vDB MariaDB của bạn

Host, cổng, người dùng, cơ sở dữ liệu và chứng chỉ CA nằm trong
[cổng khách hàng](https://my.hitechcloud.vn), mục dịch vụ vDB MariaDB. Mọi đoạn mã đọc:

```bash
export VDB_HOST=<your-vdb-host>
export VDB_PORT=3306
export VDB_USER=<user>
export VDB_PASSWORD=<password>          # để trong kho bí mật, không ghi vào mã
export VDB_DATABASE=appdb
export VDB_SSL_CA=/path/to/vdb-ca.pem
export VDB_REPLICA_HOST=<your-vdb-replica-host>   # nếu có read replica
export VDB_REPLICA_PORT=3306
```

Không có read replica? Trỏ `VDB_REPLICA_*` vào primary và bỏ bước "replica từ chối ghi" trong đoạn
mã bạn sao chép. Sau đó chạy, ví dụ:

```bash
cd python && pip install -r requirements.txt && python vdb_mariadb_connector.py
cd node && npm ci && node vdb-mariadb.mjs
cd go && go run .
cd java && mvn -q compile exec:java
cd dotnet && dotnet run
cd ruby && bundle install && bundle exec ruby vdb_mariadb.rb
cd rust && cargo run
php php/vdb-mariadb.php
```

Mỗi chương trình in một dòng như `OK go/go-sql-driver: TLSv1.3, row 1 read back from the replica`.

## Chạy toàn bộ trên máy

Cần Docker và OpenSSL. Lệnh sau dựng primary chỉ nhận TLS ở `127.0.0.1:3306` và replica GTID ở
`127.0.0.1:3307` với CA dùng một lần (hiệu lực 2 ngày):

```bash
scripts/gen-certs.sh certs
export VDB_PASSWORD=<local-password> DB_ROOT_PASSWORD=<local-root-password>
scripts/start-mariadb.sh 11.4      # hoặc 10.11 / 11.8
export VDB_HOST=127.0.0.1 VDB_PORT=3306 VDB_REPLICA_HOST=127.0.0.1 VDB_REPLICA_PORT=3307 \
       VDB_USER=app VDB_DATABASE=appdb VDB_SSL_CA=$PWD/certs/ca.pem
```

Dọn dẹp: `docker rm -f primary replica && docker network rm vdb-snippets`.

## Những điều quan trọng khi chạy thật

* **Kiểm tra tên máy chủ, không chỉ chuỗi chứng chỉ.** Chỉ `ssl-mode=REQUIRED` thì có mã hoá nhưng
  chấp nhận mọi chứng chỉ. Các đoạn mã dùng chế độ "verify identity" của từng driver (`VerifyFull`,
  `verify_identity`, `sslMode=verify-full`, `ServerName` trong Go, `rejectUnauthorized` trong Node).
* **Chỉ thử lại khi an toàn.** Thử lại lỗi kết nối và lỗi "read-only" ngay sau failover, có backoff
  và giới hạn số lần. Làm lệnh ghi idempotent (ở đây: `request_id` duy nhất và
  `ON DUPLICATE KEY UPDATE id = LAST_INSERT_ID(id)`) để ghi lại sau khi mất phản hồi không tạo dữ liệu
  trùng. Đừng thử lại một giao dịch nhiều lệnh từ giữa chừng.
* **Làm mới kết nối trong pool.** Đặt thời gian sống tối đa (Go, .NET, Rust) để pool kết nối lại sau
  failover thay vì giữ socket tới primary cũ.
* **Replica có độ trễ.** Đọc lại dữ liệu vừa ghi nên đọc ở primary; các đoạn mã chờ replica chỉ để
  minh hoạ việc tách đọc/ghi.
* **Collation.** `utf8mb4_uca1400_vietnamese_ai_ci` sắp xếp đúng tiếng Việt, bỏ qua dấu thanh và hoa
  thường (`xin chao` = `Xin chào`), nhưng coi `ă â đ ê ô ơ ư` là chữ cái riêng (`pho` ≠ `phở`). Muốn
  tìm kiếm hoàn toàn không dấu, dùng `utf8mb4_uca1400_ai_ci` cho cột đó.

## Liên quan

* [vdb-mariadb-workshop](https://github.com/hitechcloudvn/vdb-mariadb-workshop): bài thực hành
* [vdb-mariadb-slow-query-advisor](https://github.com/hitechcloudvn/vdb-mariadb-slow-query-advisor)
* Công cụ AI chính thức của MariaDB (MCP và plugin cho agent): [mariadb/ai-plugins](https://github.com/mariadb/ai-plugins)

## CI

[![CI](https://github.com/hitechcloudvn/vdb-mariadb-snippets/actions/workflows/ci.yml/badge.svg)](https://github.com/hitechcloudvn/vdb-mariadb-snippets/actions/workflows/ci.yml)

CI chạy **mọi đoạn mã trên MariaDB 10.11, 11.4 và 11.8** (các bản LTS vDB MariaDB cung cấp): một
primary chỉ nhận TLS cùng một read replica GTID, CA dùng một lần được sinh ngay trong job.

## Giấy phép

[Apache-2.0](LICENSE) © 2026 HiTechCloud

## Tài liệu dự án

[Giấy phép](LICENSE) · [Chính sách bảo mật](SECURITY.md) · [Đóng góp](CONTRIBUTING.md) · [Quy tắc ứng xử](CODE_OF_CONDUCT.md) · [Hỗ trợ](SUPPORT.md) · [Nhật ký thay đổi](CHANGELOG.md)
