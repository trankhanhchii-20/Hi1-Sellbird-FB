# Hồ sơ xin App Review (Meta)

Đối chiếu lại với tài liệu Meta ngày 26/12/2026. Kiểm lại trước khi nộp.

## Khi nào cần

- Người có vai trò trong app (admin, developer, tester) nhắn thử: **Standard Access** là đủ, không cần nộp.
- Người ngoài (nhà bán thật) nhắn Page: hai trang của Meta nói khác nhau.
  [Trang tổng quan Messenger](https://developers.facebook.com/documentation/business-messaging/messenger-platform/overview)
  ghi không cần App Review nếu chỉ nhắn tin cho Page của chính mình;
  [trang Webhooks](https://developers.facebook.com/documentation/business-messaging/messenger-platform/webhooks)
  ghi cần **Advanced Access** để nhận tin từ khách.
- **Thử trước khi nộp:** dùng Page phụ, tắt phễu tự động, Publish app, nhờ người không có vai trò trong app nhắn và
  bình luận. Tin và bình luận đều vào app, trả lời được, thì chưa cần nộp.
- Hi1 đã xác minh doanh nghiệp, là điều kiện bắt buộc.

## Nộp làm hai đợt

**Đợt 1, nhắn tin và bình luận:**

| Quyền | Dùng để | Màn hình cần quay |
|---|---|---|
| `pages_messaging` | Nhận và trả lời tin nhà bán; trả lời riêng bình luận | Gửi tin từ Messenger → agent tự hỏi theo kịch bản; hỏi hoa hồng, hợp đồng → câu hẹn → nhân viên trả lời ở Hộp thư → tin tới điện thoại |
| `pages_manage_metadata` | Đăng ký webhook cho Page | Bấm Kết nối ở màn chọn Page (app tự đăng ký webhook), rồi một tin mới về tới Hộp thư |
| `pages_show_list` | Lấy Page và token của Hi1 | Thiết lập > Kết nối Page: đăng nhập Facebook, cấp quyền, chọn Page |
| `business_management` | Meta bắt buộc kèm theo `pages_messaging` và `pages_show_list` | Quay chung với `pages_show_list`; ghi rõ là quyền phụ thuộc |
| `pages_read_user_content` | Đọc bình luận của người dùng trên bài của Page | Bình luận trên bài → agent tự gửi một tin riêng → người đó trả lời, agent hỏi tiếp; một bình luận không chắc → nhân viên gửi ở trang Bình luận |

`pages_read_engagement` chỉ để đọc bài của chính Page, Meta đòi quay cảnh bài đăng hiện trong app mà app không có. Chỉ xin
nếu form tự thêm vì là quyền phụ thuộc. `pages_read_user_content` chỉ xin nếu phép thử cho thấy bình luận không về.

**Đợt 2, Lead Ads** (`leads_retrieval`, `pages_manage_ads`, `ads_management`): để sau. Theo trang
[Permissions](https://developers.facebook.com/docs/permissions/reference), `ads_management` đòi video cho thấy
**dữ liệu hiệu quả quảng cáo hiển thị trong app**, mà app này không có. Trong lúc chờ, tải lead từ Meta Business Suite
và nhân viên gọi. Trước khi nộp đợt 2, hỏi lại xem quyền nào thật sự cần để đọc lead.

Phụ thuộc giữa các quyền ngoài `ads_management` lấy từ bản tóm tắt trang, chưa đọc nguyên văn.

## Mô tả dùng quyền (dán vào form, tiếng Anh)

- **pages_messaging:** Hi1 is a Vietnamese marketplace. Sellers message our own Page about opening a shop,
  or comment on its posts. An automated assistant, which introduces itself as automated, asks a few scripted questions
  (product, photo, business registration, phone, preferred call time) and sends pre-approved answers. Questions about
  commission, contracts or complaints, and anything outside the approved knowledge base, are answered by our staff from a
  shared inbox. When someone who appears to want to sell comments on our post, the assistant sends one private reply
  within 7 days and continues only if they answer. When a seller has given all the details and agreed to a call, the
  assistant may send a link to our own form for submitting shop documents. All other messages are sent within 24 hours of
  the person's last message, including at most one reminder. Users can ask for a
  person at any time, and stop at any time by sending "Dừng".
- **pages_manage_metadata:** Subscribe our own Page to webhooks so incoming messages and comments reach the inbox.
- **pages_show_list:** Identify the Pages we manage and obtain their access tokens.
- **business_management:** Requested only as a dependency of pages_messaging and pages_show_list. We do not use it to
  read or manage ad accounts or advertising data.
- **pages_read_user_content:** Show comments on our Page posts to our staff in the app, so that our automated assistant,
  or our staff, can send one private reply to people who ask about selling on Hi1.

Mô tả trên đúng khi Page bật **Phễu tự động**, **Tự nhắn người bình luận** và **Tự gửi link nộp hồ sơ**. Quay video với ba công tắc đang bật;
nếu quyết định không bật thì sửa lại mô tả trước khi nộp.

Nếu form hỏi loại trải nghiệm, khai là **kết hợp bot và người (hybrid)**, vì phí và hợp đồng do nhân viên trả lời.

## Việc cần có trước khi nộp

- [ ] URL chính sách quyền riêng tư công khai (app có sẵn trang `/chinh-sach-rieng-tu`, mở công khai khi đã điền đủ và luật sư duyệt; xem `trien-khai.md`).
- [ ] URL hướng dẫn xóa dữ liệu (trang `/xoa-du-lieu`).
- [ ] Biểu tượng app 1024x1024, không dùng logo hay nhãn hiệu Meta.
- [ ] Page đã xuất bản, máy chủ chạy HTTPS, webhook trả lời trong 5 giây.
- [ ] Đăng ký thêm sự kiện `messaging_policy_enforcement`. App tự dừng tự gửi của Page khi nhận
  `warning` hoặc `block` (xem chong-spam.md).
- [ ] Mỗi quyền đã có ít nhất một lệnh gọi API thành công trong 30 ngày.
- [ ] Tài khoản thử cho người duyệt của Meta (tạo riêng vai trò `seller_dev`, không đưa tài khoản cá nhân).
  Vai trò này xem được mọi hội thoại: nộp khi hệ thống chỉ có dữ liệu thử, khoá tài khoản khi có kết quả.

## Video

- Mỗi quyền một đoạn quay riêng, bắt đầu từ lúc chưa đăng nhập. Che token và SĐT thật.
- Quay 1080p trở lên, không tiếng, phụ đề tiếng Anh từng bước (giao diện app là tiếng Việt).
- Phải thấy người dùng **cấp quyền** và quyền được **dùng**. App không có nút Đăng nhập Facebook (token lấy từ
  Meta Business), nên quay cả bước tạo token cho Page và ghi phụ đề giải thích. Đây là điểm dễ bị hỏi lại nhất.

## Hướng dẫn cho người duyệt (mẫu)

1. Message the Page `<tên Page>`: "Tôi muốn mở shop".
2. Sign in at `https://<tên miền>` with the test account provided in the form.
3. In Messenger, ask "Hợp đồng có thời hạn bao lâu?" (How long is the contract?). The assistant says staff will answer.
4. In "Hộp thư" (Inbox), open the conversation, edit the draft if needed, click "Duyệt và gửi" (Approve and send).
5. Send "Dừng" from Messenger. The app stops messaging that user.
