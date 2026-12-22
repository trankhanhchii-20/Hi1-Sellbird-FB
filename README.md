# Hi1 Sellbird FB

Agent phát triển nhà bán cho sàn Hi1 qua Facebook Messenger. Thay thế Hi1-Sellbird bản email + Zalo.

## Đã có (Bước 1)

- Webhook Messenger có kiểm chữ ký, hàng đợi trong Postgres, khử trùng sự kiện.
- Lưu liên hệ, hội thoại, tin nhắn; mã CTA lần chạm đầu; hạn cửa sổ 24 giờ.
- Hộp thư chỉ đọc, đăng nhập theo vai trò.

Chưa có: phân loại, soạn, duyệt, **gửi tin**, nhận "Dừng", pipeline, bàn giao, bình luận, Lead Ads, gửi số về Hub.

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

## Sao lưu (chạy hằng ngày, tệp ra phải được mã hóa và giữ ngoài máy chủ)

    docker compose exec -T db pg_dump -U hi1 hi1 | gzip > hi1-$(date +%F).sql.gz

## Phát triển

    pip install -e ".[dev]"
    pytest
    ruff check .
