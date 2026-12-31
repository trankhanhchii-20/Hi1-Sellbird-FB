# Hi1 Sellbird FB

Agent phát triển nhà bán cho sàn Hi1 qua Facebook Messenger. Thay thế Hi1-Sellbird bản email + Zalo.

## Sơ đồ full luồng

Từ dựng ads/content, điểm agent vào guồng, vòng lặp, đến bàn giao cho nhân viên Merchant. Gọi chỉnh sửa theo mã ô (A1, C5, D4...).

![Sơ đồ full luồng từ quảng cáo đến bàn giao](docs/workflow/so-do-full-luong.png)

[Bản trực tuyến](https://claude.ai/artifact/QAvrjVha3DvsWXYSfKE75a) · [Tệp HTML](docs/workflow/so-do-full-luong.html). Sơ đồ khớp mã tại 61dccde (26/12/2026).

Lời agent nói ở từng nhịp của khâu C: [lời thoại 3 nhịp](docs/loi-thoai-3-nhip.md), tạm duyệt 26/12/2026.

## Đã có (Bước 1 đến 6)

- Webhook Messenger có kiểm chữ ký, hàng đợi trong Postgres, Hộp thư, đăng nhập theo vai trò.
- Nhận "Dừng": dừng ngay, không gửi thêm. Câu mơ hồ ("không cần", "thôi") giữ cho người.
- Phân loại (Haiku) và soạn (Sonnet) từ kho đã duyệt; che SĐT, email trước khi gửi sang Claude.
- Duyệt, sửa, bỏ bản soạn; gửi qua Send API; chặn ngoài cửa sổ 24 giờ.
- Ba mức tự chủ theo Page, nút Dừng tự gửi, câu hẹn ngoài giờ, hạn mức AI theo tháng.
- Kho kiến thức, danh sách câu hỏi thiếu, bộ câu hỏi kiểm tra (`python -m app.evalrun`).

- Pipeline kéo thả. Agent chỉ tự tiến tới "Đủ điều kiện" và đề xuất "Muốn mở shop".
- Phiếu bàn giao (checklist 9 mục), báo Merchant qua Zalo Bot, email dự phòng; dừng tin tự động sau bàn giao.

## Báo nhân viên Merchant

1. Tạo bot tại Zalo Bot Platform, dán token ở mục Nhân viên, khung Bot Zalo (hoặc đặt `ZALO_BOT_TOKEN` trong `.env`).
2. Mỗi nhân viên nhắn một tin cho bot, bot trả lại mã Zalo để điền `ZALO_CHAT_IDS` hoặc trang Nhân viên. `python -m app.cli zalo-chats` chỉ dùng khi web đang tắt, vì hai nơi sẽ giành tin của nhau.
   Chat nhóm của Zalo Bot còn thử nghiệm, nên dùng chat riêng.
3. Đặt `PUBLIC_URL`, và `SMTP_*`, `MERCHANT_EMAILS` làm dự phòng.

- Mã CTA (`m.me?ref=`), trả lời riêng bình luận (người bấm gửi, hoặc agent tự gửi nếu Page bật), nhận Lead Ads, gửi số phễu về Marketing Hub.
- Nhập kho câu hỏi: `python -m app.cli import-faq <tệp.csv>`. Gửi lại số: `python -m app.cli send-hub`.

Webhook của Page cần đăng ký: `messages`, `messaging_postbacks`, `messaging_referrals`, `message_echoes`,
`feed`, `leadgen`. Quyền thêm cho bình luận và Lead Ads: `pages_read_engagement`, `pages_manage_metadata`,
`leads_retrieval`, `pages_manage_ads`, `ads_management`, `pages_show_list`.

- Nhắc một lần khi nhà bán im lặng (chờ duyệt); hết cửa sổ và đã đồng ý thì tạo việc gọi điện.
- Agent học từ bản soạn CSKH đã sửa: câu sửa vào khung "Chờ học" (mục Câu trả lời), duyệt rồi mới làm mẫu soạn nháp.
  Bản soạn theo mẫu này không tự gửi; câu về phí, hợp đồng, chính sách chỉ Quản trị duyệt (xem `app/learn.py`).
- Admin xóa dữ liệu theo yêu cầu; tự xóa sau `RETENTION_DAYS` ngày không tương tác.

- Phễu tự động theo kịch bản, bật theo từng Page (xem docs/pheu-tu-dong.md).
- Claude hoặc Meta lỗi tạm thời: tự thử lại, hết lượt mới chuyển người. Không gửi lại khi chưa rõ tin đã đi chưa.
- Cảnh báo khi worker hỏng, hàng đợi kẹt, sao lưu trễ. Sao lưu mã hóa mỗi ngày.

Chưa có: tên người nhắn Messenger.

Tài liệu: [triển khai](docs/trien-khai.md), [App Review](docs/app-review.md), [pilot](docs/pilot-2-tuan.md),
[chính sách quyền riêng tư (nháp)](docs/chinh-sach-rieng-tu-nhap.md).

## Chuẩn bị trước khi agent trả lời

1. Kho kiến thức đã duyệt: xem `knowledge/HUONG-DAN.md`. Tệp chưa có người duyệt không được dùng.
2. `ANTHROPIC_API_KEY` trong `.env` (tài khoản Claude Console, trả theo lượng dùng).
3. Page Access Token: nhập khi chạy `add-page`.

## Đã bỏ so với bản cũ

Cold email, tìm cơ sở trên Maps/OSM, verify email, hàng chờ Zalo, MCP cards, dashboard và bộ cài Windows.

## Triển khai trên VPS

1. Cài Docker. Trỏ tên miền về IP máy chủ.
2. `cp .env.example .env` rồi điền giá trị.
3. `docker compose up -d --build`
4. Tạo tài khoản (mỗi nhân viên một lần):

       docker compose run --rm web python -m app.cli create-user ten@example.com seller_dev

5. Khai báo Page:

       docker compose run --rm web python -m app.cli add-page <PAGE_ID> "Tên Page"

6. Trong Meta App Dashboard > Messenger: URL gọi lại `https://<DOMAIN>/webhook`, mã xác minh là `META_VERIFY_TOKEN`.
   Đăng ký các trường `messages`, `messaging_postbacks`, `messaging_referrals`, `message_echoes`, `standby`, rồi nối Page với app.

Khi app chưa có Advanced Access, chỉ tin từ người có vai trò trong app mới về webhook.

## Sao lưu

Dịch vụ `backup` tự chạy mỗi ngày, ghi tệp mã hóa vào `backups/`, giữ 30 ngày. Phải tự chép tệp sang nơi thứ hai.
Cách khôi phục: [triển khai, mục 5](docs/trien-khai.md).

## Phát triển

    uv sync --locked --extra dev      # đúng phiên bản trong uv.lock, tạo .venv với Python 3.12
    source .venv/bin/activate
    pytest
    ruff check .

Đổi phiên bản thư viện: sửa `pyproject.toml` hoặc chạy `uv lock --upgrade`, chạy lại test, rồi commit `uv.lock`.
GitHub Actions chạy lint, test và build Docker cho mỗi pull request và mỗi lần đẩy `main`.
