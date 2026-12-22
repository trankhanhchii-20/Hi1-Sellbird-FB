# Hướng dẫn soạn kho kiến thức (cho nhân viên Hi1)

Mỗi tệp `.md` trong thư mục này là một chủ đề. **Agent chỉ dùng tệp đã có `nguoi_duyet` và còn hạn.** Các tệp mẫu đang để trống nên chưa được dùng.

## Một câu hỏi thường gặp (một tệp, ví dụ `10-faq-mo-shop.md`)

    ---
    id: faq-mo-shop
    chu_de: Cách mở shop
    nguon: Quy trình onboarding, bản 12/2026
    nguoi_duyet: Tên người duyệt
    hieu_luc_den: 2027-06-30
    tu_khoa: [mở shop, đăng ký, thủ tục]
    tu_dong: false
    tra_loi_mau: "Dạ để mở shop, mình gửi em..."
    ---

    Nội dung đầy đủ để agent hiểu và soạn câu trả lời.

- `tra_loi_mau`: câu được gửi **nguyên văn** khi agent tự trả lời.
- `tu_dong: true`: cho phép tự gửi câu đó (admin còn phải bật ở trang Thiết lập). Câu nhắc phí, giá, hợp đồng, khiếu nại... không bao giờ tự gửi.

## Cách làm

1. Gom câu hỏi thật từ hộp thư cũ vào `mau-thu-thap-cau-hoi.csv`. Xóa tên, SĐT của khách trước khi ghi.
2. Người phụ trách chính sách viết và duyệt câu trả lời.
3. Gửi bảng và tài liệu cho đội kỹ thuật chuyển thành tệp.
4. Viết 30–50 câu kiểm tra trong `eval/`.
5. Chạy `python -m app.evalrun` mỗi khi kho đổi.

Không cần fine-tune: sửa tệp là agent đổi câu trả lời.
