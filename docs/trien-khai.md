# Hướng dẫn triển khai

**Chưa chạy thử trên máy chủ thật.** Docker không có trên máy phát triển, nên lần đầu hãy làm cùng người biết Linux.

## Cần chuẩn bị

- VPS đặt tại Việt Nam: Ubuntu 24.04, khoảng 2 vCPU, 4 GB RAM, 40 GB đĩa. Cài Docker và Docker Compose.
- Một tên miền, ví dụ `sellbird.hi1.vn`, bản ghi A trỏ về VPS. Mở cổng 80 và 443.
- App Meta trong Business Manager của Hi1, khóa Claude API, (tùy chọn) bot Zalo, tài khoản SMTP.

## 1. Cài

Chép mã lên máy chủ, rồi trong thư mục mã:

```bash
cp .env.example .env && chmod 600 .env
```

Tự điền `.env` trên máy chủ. Không gửi tệp này cho ai, không commit. Cách tạo từng khóa ghi ngay trong tệp.
**Lưu `ENCRYPTION_KEY` ở nơi an toàn thứ hai:** mất khóa này là mất token Page và SĐT đã lưu.

```bash
docker compose up -d --build
```

Kiểm: `https://<tên miền>/healthz` trả `{"ok":true}`.

## 2. Tài khoản và Page

```bash
docker compose run --rm web python -m app.cli create-user ban@hi1.vn admin
```

Tạo thêm 2 tài khoản `seller_dev` và các tài khoản `merchant`.

```bash
docker compose run --rm web python -m app.cli add-page <PAGE_ID> "<Tên Page>"
```

Lệnh hỏi Page Access Token, gõ vào đó (không hiện trên màn hình).

## 3. Webhook Meta

Trong App Dashboard > Messenger: URL `https://<tên miền>/webhook`, Verify Token giống `META_VERIFY_TOKEN`.
Đăng ký: `messages`, `messaging_postbacks`, `messaging_referrals`, `message_echoes`, `feed`,
`messaging_policy_enforcement`, rồi chọn Page. Thêm `leadgen` khi làm Lead Ads.

Muốn chạy phễu tự động: xem [pheu-tu-dong.md](pheu-tu-dong.md).

## 4. Kho kiến thức

```bash
docker compose run --rm --user "$(id -u)" -v ./knowledge:/srv/knowledge web python -m app.cli import-faq knowledge/mau-thu-thap-cau-hoi.csv
```

```bash
docker compose run --rm web python -m app.evalrun
```

Lệnh thứ hai gọi Claude thật và tốn tiền.

## 5. Sao lưu

Thêm vào `crontab -e` (chạy 2 giờ sáng, giữ 30 ngày; sửa đường dẫn):

```
0 2 * * * cd /opt/hi1 && mkdir -p backups && docker compose exec -T db pg_dump -U hi1 hi1 | gzip > backups/hi1-$(date +\%F).sql.gz && find backups -name '*.sql.gz' -mtime +30 -delete
```

Bản sao lưu chứa dữ liệu cá nhân: chỉ admin đọc được, chép sang nơi thứ hai cũng đặt tại Việt Nam.
**Dữ liệu đã xóa vẫn còn trong bản sao lưu tối đa 30 ngày.** Ghi các lần xóa theo yêu cầu (ngày, mã liên hệ) ở
ngoài hệ thống; nếu phải khôi phục bản sao lưu thì xóa lại.

## 6. Cập nhật và sự cố

- Cập nhật: chép mã mới, `docker compose up -d --build`. Migration tự chạy.
- Log: `docker compose logs -f web worker`.
- Agent gửi sai: vào Thiết lập, bấm **Dừng tự gửi**. Dừng hẳn việc soạn: `docker compose stop worker`
  (tin đến vẫn được lưu; nhân viên trả lời trực tiếp trên Page).
