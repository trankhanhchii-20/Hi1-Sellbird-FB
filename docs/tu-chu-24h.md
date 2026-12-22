# Trả lời 24 giờ (thiết kế cho Bước 2)

Yêu cầu: 2 nhân viên duyệt trong 9h–17h, agent trả lời được cả ngày lẫn đêm.

| Loại tin | 9h–17h | Ngoài giờ |
|---|---|---|
| Câu thường gặp đã bật, lấy từ kho đã duyệt, đủ độ tin cậy | Tự gửi | Tự gửi |
| Hỏi thu thập thông tin theo kịch bản (sản phẩm, tỉnh) | Chờ duyệt (chưa làm tự gửi) | Chờ duyệt |
| Nhóm luôn cần người, hoặc ngoài kho | Chờ duyệt | Gửi một câu hẹn đã duyệt ("em ghi nhận, sáng mai nhân viên trả lời"), rồi chờ duyệt |
| Opt-out rõ ràng | Dừng ngay | Dừng ngay |

- Đây là mức `tu_gui_cau_mau`. Kho chưa duyệt thì chưa tự gửi được gì.
- Mỗi Page vẫn mặc định `duyet_tat_ca`; admin bấm chuyển, có nhật ký và nút "Dừng tự gửi".
- Tin đến sau 17h vẫn còn hạn 24 giờ: hàng duyệt buổi sáng xếp theo cửa sổ sắp hết trước.
- Tiêu chí pilot "100% tin đi qua duyệt" đổi thành: 100% tin thuộc nhóm cần người đi qua duyệt.
