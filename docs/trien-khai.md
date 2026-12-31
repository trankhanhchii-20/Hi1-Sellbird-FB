# Hướng dẫn triển khai

**Chưa chạy thử trên máy chủ thật.** Docker không có trên máy phát triển, nên lần đầu hãy làm cùng người biết Linux.

## Cần chuẩn bị

- VPS đặt tại Việt Nam: Ubuntu 24.04, khoảng 2 vCPU, 4 GB RAM, 40 GB đĩa. Cài Docker và Docker Compose.
- Một tên miền, dự kiến `sellbird.sichat.vn` (Khanni chọn sichat.vn ngày 26/12/2026, cần xác nhận đã đăng ký tên này), bản ghi A trỏ về VPS. Mở cổng 80 và 443.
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

Tạo thêm 2 tài khoản `seller_dev` và các tài khoản `merchant`. `seller_dev` (CSKH) xem mọi mục trừ Nhân viên, Kiểm tra và
phân phiếu cho nhân viên Merchant; `merchant` chỉ xem Bàn giao; `ceo` chỉ xem
Số liệu, Pipeline, danh sách Bàn giao, không thấy hội thoại hay SĐT; `sub_admin` là nhân viên Merchant kiêm thử nghiệm: nhận phiếu, đọc Hộp thư và
Số liệu, xem mục Kiểm tra, sửa và gửi bản agent soạn đang chờ duyệt, soạn câu trả lời mẫu chờ duyệt, thêm tài khoản (trừ
CSKH), cài bot Zalo; không đổi mật khẩu, vai trò hay khóa người khác. SĐT và email khách bị che với `sub_admin`, trừ
khách có phiếu giao cho họ; ảnh khách gửi thì không che được. `admin` làm được tất cả.

Mục **Câu trả lời**: câu mới hoặc bản sửa chỉ được agent dùng sau khi CSKH hoặc admin duyệt. Tệp trong `knowledge/` là
gốc: tệp đổi câu nào thì bản sửa trên web của câu đó hết tác dụng. Câu mới soạn trên web không tự gửi nguyên văn.

```bash
docker compose run --rm web python -m app.cli add-page <PAGE_ID> "<Tên Page>"
```

Lệnh hỏi Page Access Token, gõ vào đó (không hiện trên màn hình).

### Hoặc bấm Kết nối Page (thay cho dán token)

Mới thử với Meta giả lập, chưa thử với app Meta thật.

1. Trong app Meta, thêm Facebook Login và khai báo Valid OAuth Redirect URI: `https://<tên miền>/ket-noi-page/ve`.
2. Thêm vào cấu hình máy chủ: `META_APP_ID`, và `PUBLIC_URL=https://<tên miền>`. Nếu dùng Facebook Login for Business
   thì thêm `META_LOGIN_CONFIG_ID` (cấu hình loại user access token, đủ các quyền trong [app-review.md](app-review.md)).
3. Admin vào **Thiết lập > Kết nối Page**, đăng nhập Facebook, chọn Page. App tự lưu token và đăng ký sự kiện cho Page.
   Người đăng nhập phải có quyền nhắn tin và kiểm duyệt trên Page. Page mới luôn ở chế độ duyệt tất cả.

Bước 3 bên dưới vẫn cần làm một lần: khai báo URL webhook và Verify Token cho app.

### Trang chính sách và hướng dẫn xóa dữ liệu

`/chinh-sach-rieng-tu` và `/xoa-du-lieu` chỉ admin xem được (bản nháp) cho tới khi điền đủ `PRIVACY_COMPANY`,
`PRIVACY_ADDRESS`, `PRIVACY_CONTACT`, `PRIVACY_EMAIL`, `PRIVACY_HOST`, `PRIVACY_DOCUMENTS`, `PRIVACY_ERASE_DAYS` và đặt
`PRIVACY_APPROVED=true`. Chỉ đặt mục cuối khi luật sư đã duyệt.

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

Đặt `BACKUP_PASSPHRASE` trong `.env` (chuỗi dài ngẫu nhiên). **Giữ một bản ở nơi thứ hai, cùng `ENCRYPTION_KEY`:**
mất chuỗi này là không mở được bản sao lưu nào.

Dịch vụ `backup` tự chạy từ 2 giờ sáng mỗi ngày, ghi `backups/hi1-<ngày>.dump.enc` (mã hóa AES-256), đọc thử lại
rồi mới tính là xong, giữ 30 ngày. Hỏng thì một giờ sau làm lại; trễ quá 30 giờ thì có cảnh báo. Làm ngay một bản:

```bash
docker compose exec backup backup.sh now
```

Tệp vẫn nằm trên chính máy chủ này: **phải tự chép thư mục `backups/` sang nơi thứ hai tại Việt Nam** mỗi ngày.

### Khôi phục (thử ít nhất một lần trước pilot)

Trên máy chủ mới, sau khi có mã, `.env` cũ và thư mục `backups/`:

```bash
docker compose up -d db && docker compose build
```

```bash
docker compose run --rm --no-deps backup restore /backups/hi1-<ngày>.dump.enc
```

Xóa lại những người đã xóa dữ liệu sau ngày sao lưu đó, **trước khi** mở web và worker:

```bash
docker compose run --rm --no-deps -v ./backups/da-xoa.csv:/tmp/da-xoa.csv:ro --user root web python -m app.cli erase-again /tmp/da-xoa.csv
```

```bash
docker compose up -d
```

`da-xoa.csv` chỉ chứa mã số và thời điểm tạo, cập nhật mỗi giờ. Người được xóa trong giờ cuối trước sự cố có thể chưa
có trong tệp: đối chiếu với sổ ghi yêu cầu xóa (mục 6). Dữ liệu đã xóa vẫn còn trong bản sao lưu tối đa 30 ngày.

## 6. Yêu cầu xóa dữ liệu

1. Người gửi nhắn "xóa dữ liệu của tôi": agent im lặng, hội thoại vào hàng **Chờ người** với ghi chú yêu cầu xóa,
   kể cả khi người đó đã nhắn Dừng hoặc đã chuyển Merchant.
2. Admin xác minh đúng người, mở hội thoại, chọn **Xóa dữ liệu cá nhân**. Nhầm (họ nói chuyện khác) thì admin bấm **Đã xử lý**.
3. Ghi vào sổ ngoài hệ thống: ngày nhận, ngày xóa, mã liên hệ. Báo lại người gửi nếu còn trong cửa sổ 24 giờ.

Quá `RETENTION_DAYS` (mặc định 365) ngày không có tin nào, dữ liệu tự bị xóa theo cùng cách.

## 7. Cảnh báo

Đặt trong `.env`: `ALERT_EMAILS` (cách nhau bằng dấu phẩy, cần `SMTP_*`) và/hoặc `ALERT_ZALO_CHAT_IDS` (cần
`ZALO_BOT_TOKEN`). Web kiểm mỗi phút và báo khi: worker ngừng quá 10 phút hoặc lỗi liên tục, tin đến kẹt, có việc
hỏng hẳn, sao lưu trễ, mất cơ sở dữ liệu, Page bị hệ thống tự dừng ([chong-spam.md](chong-spam.md)). Nhắc lại sau 6 giờ, và báo khi đã hết. Dòng cảnh báo cũng hiện trong Hộp thư.

Web chết thì không tự báo được: dùng một dịch vụ theo dõi bên ngoài gọi `https://<tên miền>/healthz/worker`
(trả 503 khi có sự cố, không lộ chi tiết).

## 8. Khi Claude hoặc Meta lỗi tạm thời

- Claude quá tải, mất mạng: thử lại sau 30 giây, 2 phút, 5 phút; vẫn hỏng thì chuyển người.
- Meta từ chối vì giới hạn tốc độ hoặc không kết nối được: gửi lại sau 30 giây, 2 phút, 10 phút. Mỗi lần đều kiểm lại
  "Dừng", tin mới và cửa sổ 24 giờ.
- Máy chủ tắt rồi chạy lại: app tự đọc hộp thư Page qua Conversations API, 5 phút một lần (`CATCHUP_MINUTES`), và
  bù tin webhook bị lỡ, tối đa 20 tin mới nhất mỗi hội thoại trong 7 ngày. Tin trễ dưới 1 giờ thì agent trả lời tiếp,
  trễ hơn hoặc không có chữ thì chờ người. Không bù được bình luận. Địa chỉ webhook đổi thì vẫn phải khai lại trên
  Meta. Tài liệu Meta ghi cần thêm quyền `pages_read_engagement`. Kiểm bằng `python -m app.cli check-missed` (chỉ đếm).
- Không rõ tin đã đi chưa (đứt mạng giữa chừng): **không** gửi lại, giao nhân viên xem trên Page.

## 9. Cập nhật và sự cố

- Cập nhật: chép mã mới, `docker compose up -d --build`. Migration tự chạy.
- Log: `docker compose logs -f web worker`.
- Agent gửi sai: vào Thiết lập, bấm **Dừng tự gửi**. Dừng hẳn việc soạn: `docker compose stop worker`
  (tin đến vẫn được lưu; nhân viên trả lời trực tiếp trên Page).
