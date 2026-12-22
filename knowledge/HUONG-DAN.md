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

1. Gom câu hỏi thật từ hộp thư cũ vào `mau-thu-thap-cau-hoi.csv`, mỗi ý một dòng. Xóa tên, SĐT của khách.
2. Người phụ trách chính sách viết câu trả lời, thay hết `[CẦN XÁC NHẬN]` và `{xưng hô}`, rồi ghi tên vào cột người duyệt.
3. Đội kỹ thuật chạy `python -m app.cli import-faq <tệp.csv>`. Mỗi dòng đã duyệt thành một tệp `faq-*.md`;
   lệnh in ra dòng bị bỏ qua và lý do. Bảng là bản gốc: đừng sửa tay tệp `faq-*.md`.
4. Viết 30–50 câu kiểm tra trong `eval/`.
5. Chạy `python -m app.evalrun` mỗi khi kho đổi.

## Các cột phân loại

| Cột | Giá trị | Dùng để |
|---|---|---|
| mã | `CH-001`, không đổi, không dùng lại | Truy nguồn câu trả lời, viết câu kiểm tra |
| chủ đề | `gioi_thieu` `uu_dai` `phi_hoa_hong` `ho_so` `san_pham` `van_hanh` `lo_ngai` `ho_tro` `chuyen_nguoi` `ngoai_pham_vi` | Phân cụm, chia người duyệt, tìm kiếm |
| giai đoạn | `moi` `tu_van` `du_dieu_kien` `muon_mo_shop` | Thống kê chỗ còn thiếu (máy chưa dùng để tìm) |
| từ khóa | cách nhau bằng `;` | Tìm kiếm khi kho lớn |
| hạn hiệu lực | `2027-06-30` | Hết hạn thì agent ngừng dùng |

Mỗi dòng chỉ một chủ đề. Muốn thêm chủ đề mới thì báo đội kỹ thuật.

Không cần fine-tune: sửa bảng rồi nhập lại là agent đổi câu trả lời.
