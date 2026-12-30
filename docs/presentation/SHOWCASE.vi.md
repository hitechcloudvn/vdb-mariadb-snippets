<p align="center"><img src="images/banner-vi.png" alt="Mã kết nối vDB MariaDB bằng 8 ngôn ngữ"></p>

# Showcase: Mã kết nối vDB MariaDB bằng 8 ngôn ngữ

[English](SHOWCASE.md) · **Tiếng Việt** · [Về README](../../README.vi.md)

Chín chương trình nhỏ kết nối MariaDB đúng cách: TLS có kiểm tra, pool, thử lại, đọc replica.

Tải về: [PowerPoint](vdb-mariadb-snippets-vi.pptx) · [PDF](vdb-mariadb-snippets-vi.pdf)

## Chỉ có chuỗi kết nối là chưa đủ

| Trước đây | Với dự án này |
| --- | --- |
| ssl-mode=REQUIRED chấp nhận mọi chứng chỉ | Mỗi driver dùng chế độ xác minh danh tính với CA của vDB |
| Failover xảy ra là người dùng thấy lỗi | Mất kết nối và lỗi read-only được thử lại, giãn dần thời gian |
| Thử lại lệnh INSERT sinh ra dòng trùng | request_id duy nhất giúp INSERT lặp lại vẫn an toàn |

## Sáu việc đoạn mã nào cũng làm

<img src="images/features-vi.png" alt="TLS có kiểm tra; Timeout; Pool kết nối; Thử lại khi failover; Tách đọc/ghi; Văn bản tiếng Việt">

## Khi chạy một đoạn mã

<img src="images/flow-vi.png" alt="Kết nối → Ghi → Đọc → Kiểm tra → Báo kết quả">

## Mỗi ngôn ngữ một thư mục

| Thành phần | Nhiệm vụ |
| --- | --- |
| python/ | MariaDB Connector/Python và PyMySQL |
| node/, php/ | mariadb cho Node.js và PDO cho PHP 8.4 |
| go/, rust/ | go-sql-driver/mysql và sqlx |
| java/, dotnet/ | MariaDB Connector/J và MySqlConnector |
| ruby/ | mysql2 cùng connection_pool |
| scripts/ | CA cục bộ, primary chỉ nhận TLS và replica GTID |

## Chạy thử với dịch vụ của bạn

1. Lấy host, user và chứng chỉ CA từ cổng khách hàng
2. Đặt các biến VDB_*
3. Vào thư mục ngôn ngữ của bạn và chạy chương trình

```bash
export VDB_HOST=<your-vdb-host> VDB_PORT=3306
export VDB_USER=<user> VDB_PASSWORD=<password>
export VDB_DATABASE=appdb VDB_SSL_CA=/path/to/vdb-ca.pem
export VDB_REPLICA_HOST=<your-vdb-replica-host>
export VDB_REPLICA_PORT=3306

(cd go && go run .)
(cd node && npm ci && node vdb-mariadb.mjs)
(cd rust && cargo run)
php php/vdb-mariadb.php
```

## Đọc trước khi sao chép

- **Không có replica?.** Trỏ VDB_REPLICA_* về primary và bỏ bước kiểm tra replica từ chối ghi
- **Đừng thử lại mọi thứ.** Không chạy lại transaction nhiều câu lệnh từ giữa chừng
- **ơ khác o.** Với collation tiếng Việt, pho không khớp phở. Khi cần, dùng utf8mb4_uca1400_ai_ci

## Xem trước bài giới thiệu

[<img src="images/deck-vi.png" alt="Xem trước bài giới thiệu">](vdb-mariadb-snippets-vi.pdf)
