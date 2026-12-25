# Quy tắc đếm số gửi Hi1 Marketing Hub

Định dạng gói tin và chữ ký giữ đúng hợp đồng đã cố định. Tài liệu này chỉ chốt **cách đếm**. Mã: `app/hub.py`.

Trạng thái: đã dùng để làm Bước 4.

## Ánh xạ trường

| Trường | Đếm khi | Ai tạo mốc |
|---|---|---|
| `new_leads` | Liên hệ được phân loại **nhà bán**, tính vào ngày chạm đầu tiên | Hệ thống |
| `qualified` | Lần đầu vào `du_dieu_kien` | Nhân viên hoặc agent |
| `interested` | Lần đầu vào `muon_mo_shop`, tức lúc **nhân viên xác nhận**, hoặc phễu tự động bàn giao | Nhân viên / Agent |
| `handed_to_merchant` | Lần đầu vào `da_chuyen_merchant`: đủ thông tin, hoặc Merchant bấm nhận phiếu. Phiếu lập sớm khi mới có SĐT chưa tính | Nhân viên / Agent |
| `opted_out` | Lần đầu từ chối liên hệ, chỉ với người đã nằm trong `new_leads` | Hệ thống |

## Quy tắc

1. Ngày tính theo giờ Việt Nam (UTC+7).
2. Mỗi người đếm **một lần cho mỗi trường**. Lùi giai đoạn rồi tiến lại không đếm thêm.
3. Nhảy cóc (ví dụ `moi` thẳng tới `muon_mo_shop`): các giai đoạn bị bỏ qua được tính cùng ngày, để phễu luôn có `qualified >= interested >= handed_to_merchant` (cộng dồn).
4. `cta_ref` và `source` lấy theo lần chạm đầu tiên. Chạm đầu không có mã thì là `organic`, bấm link có mã sau đó không đổi.
5. Mã sai khuôn `^[a-z0-9_-]{4,40}$` tính là `organic`. Chữ hoa được đổi thành chữ thường.
6. `source`: `messenger`, `comment`, `lead_ads`; nhập tay và CSV là `other`.
7. Người mua, đối tác, spam và người chưa phân loại không được đếm. Phân loại muộn thì ngày cũ được tính lại.
8. Một người nhắn hai Page là hai liên hệ. Khi trùng SĐT thì gộp, giữ lần chạm sớm nhất.
9. Mỗi đêm tính lại và gửi toàn bộ các ngày (Hub ghi đè). Dòng đã gửi mà nay bằng 0 vẫn phải gửi số 0, vì Hub ghi đè.
10. Xóa dữ liệu theo yêu cầu là ẩn danh bản ghi, giữ mốc giai đoạn để số không đổi.

## Kiểm tra lại logic ví dụ

`new_leads 12, qualified 8, interested 4, handed 2` hợp lệ. Số **theo ngày** có thể có `handed_to_merchant` lớn hơn `new_leads` (người vào từ hôm trước), nên Hub không nên coi đó là lỗi.
