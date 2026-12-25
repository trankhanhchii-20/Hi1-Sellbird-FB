# Phễu tự động

Bật theo từng Page ở trang Thiết lập (mặc định tắt). Chạy một lần để Page có nút "Bắt đầu" và menu
"Gặp nhân viên Hi1":

    docker compose run --rm web python -m app.cli setup-messenger <PAGE_ID>

Lời agent nằm ở `playbooks/luong-tu-dong.yaml`.

## Cách chạy

- Cần lấy 5 điều: sản phẩm, ảnh, đăng ký kinh doanh, SĐT, giờ gọi. Khách đã nói điều nào thì bỏ qua.
- Khách hỏi ngang: trả lời trước, rồi hỏi một điều còn thiếu.
- Không theo: hỏi lại tối đa 2 lần, sau đó chuyển nhân viên.
- Ngừng ngay khi khách bấm "Gặp nhân viên", tỏ ý không muốn, nhắn "Dừng", hoặc nhân viên nhắn từ Page.
- **Khách vừa cho SĐT là lập phiếu và báo Merchant ngay**, dù còn thiếu điều khác. Agent vẫn hỏi tiếp.
- Có thêm thông tin thì cập nhật chính phiếu đó, không báo lại. Khách chọn giờ gọi hoặc Merchant bấm
  "Tôi đã nhận phiếu" thì chuyển giai đoạn "Đã chuyển Merchant" và agent thôi hỏi.
- Khách chọn "Không gọi", tỏ ý bực, nhắn "Dừng" hay xin xóa dữ liệu: phiếu ghi rõ; hai trường hợp sau ẩn luôn SĐT.
- Page tắt phễu hoặc đang "Dừng tự gửi": không tự lập phiếu, nhân viên bấm Chuyển Merchant.

## Gửi không chờ duyệt

Câu kịch bản, bài mẫu, tin nhắc một lần, câu xác nhận. Câu trả lời câu hỏi vẫn theo mức tự chủ của
Page; phí, hợp đồng, khiếu nại, câu ngoài kho luôn chờ người (khi đó agent chưa hỏi tiếp).
Nút "Dừng tự gửi" tắt cả phễu.

## Bài mẫu

Claude xem ảnh và viết tiêu đề, mô tả, luôn ghi "bản xem trước". Có từ công dụng, chứng nhận (OCOP,
hữu cơ...) mà khách không nói thì không gửi, chuyển nhân viên. Bộ lọc theo từ khóa không bắt được mọi
mô tả sai: tuần đầu nên đọc lại các bài đã gửi. Ảnh không được lưu trên máy chủ, chỉ lưu đường dẫn Meta.

## Cần thử khi có Page thật

Tên miền máy chủ ảnh của Meta (hiện chỉ nhận fbcdn.net, fbsbx.com, facebook.com), nút số điện thoại,
menu cố định, và việc bấm lại link `m.me` có mở cửa sổ 24 giờ.
