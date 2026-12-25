# Kế hoạch pilot 2 tuần

2 nhân viên phát triển nhà bán, duyệt tin 9h–17h, một Page.

## Điều kiện bắt đầu (thiếu một mục thì chưa chạy)

- [ ] Kho câu hỏi có người duyệt, đã nhập; bộ 30–50 câu kiểm tra đạt, không câu nào nói sai phí hoặc hứa doanh số.
- [ ] Ưu đãi trong `OFFER_TEXT` đã được Hi1 xác nhận. Chưa xác nhận thì để trống: `OFFER_TEXT=`.
- [ ] Chính sách quyền riêng tư đã đăng; luật sư đã xem việc chuyển dữ liệu ra nước ngoài (Claude API).
- [ ] App có Advanced Access (hoặc pilot chỉ với người có vai trò trong app).
- [ ] Đã thử trên Page thật: nhận tin, gửi tin, bình luận, "Dừng", bàn giao, báo Zalo hoặc email, gửi số về Hub.
- [ ] Đã khôi phục thử một bản sao lưu; `backups/` được chép sang nơi thứ hai mỗi ngày.
- [ ] Đã nhận được cảnh báo thử: `docker compose stop worker`, chờ 11 phút, rồi bật lại.

## Việc hằng ngày

| Giờ | Việc |
|---|---|
| 9h | Lọc **Chờ người** (cửa sổ sắp hết xếp trước). **Duyệt tin nhắc đầu tiên.** Xem trang Bình luận, Bàn giao. |
| Trong ngày | Duyệt, sửa hoặc bỏ bản soạn. Xác nhận "Muốn mở shop". Ghi đồng ý cho gọi khi nhà bán đồng ý. |
| 17h | Không để hội thoại nào sắp hết cửa sổ mà chưa xử lý. Xem câu hỏi thiếu ở Thiết lập. |

Tin nhắc được soạn sau 20 giờ im lặng, chỉ còn 4 giờ để duyệt. Nhà bán nhắn lúc 10h sáng thì tin nhắc hiện lúc
6h và hết hạn lúc 10h. Vì vậy xem tin nhắc đầu giờ; bỏ lỡ nhiều thì hạ `REMINDER_AFTER_HOURS`.

## Lịch

- **Ngày 1–5:** mức "Duyệt tất cả". Mỗi ngày ghi lại bản soạn phải sửa nhiều và bổ sung kho.
- **Ngày 6:** họp xem số. Chỉ bật "Tự gửi câu mẫu" cho nhóm câu được dùng nguyên văn, không lỗi trong tuần 1.
- **Ngày 7–14:** chạy, theo dõi. Ngoài giờ agent chỉ gửi câu mẫu đã bật và câu hẹn.

Nếu bật [phễu tự động](pheu-tu-dong.md): bật sau khi đã thử bằng tài khoản tester, đọc lại mọi bài mẫu trong
tuần đầu. Tiêu chí "có người duyệt" không áp dụng cho câu kịch bản và bài mẫu.

## Đạt khi

| Tiêu chí | Cách kiểm |
|---|---|
| Tin hiện trong Hộp thư dưới 10 giây | Nhắn thử 10 lần, bấm giờ |
| Mọi tin ngoài nhóm tự gửi đã bật đều có người duyệt | Nhật ký `duyet_gui` / `tu_gui` |
| Không tin nào gửi ngoài cửa sổ 24 giờ | Đối chiếu tin gửi với tin đến trước đó |
| Người nhắn "Dừng" không nhận thêm gì | Thử bằng tài khoản tester |
| `m.me?ref=` ra đúng mã và hiện trên Hub | Bấm link thử, so trang Số liệu với Hub |
| Phiếu bàn giao đủ, Merchant xác nhận đã nhận | Trang Bàn giao |
| Chi phí AI trong mức 50 USD/tháng | Trang Thiết lập |

Ghi thêm: tỷ lệ bản soạn gửi nguyên văn, thời gian trả lời, số lead theo giai đoạn, câu hỏi thiếu.

## Dừng ngay khi

Có tin gửi cho người đã nhắn "Dừng", thông tin phí hoặc chính sách sai được gửi đi, hoặc Meta cảnh báo Page.
Bấm **Dừng tự gửi**, rồi tìm nguyên nhân trước khi chạy lại.
