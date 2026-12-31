# Hồ sơ xin App Review (Meta)

Đối chiếu tài liệu Meta ngày 31/12/2026, khớp nhánh `ho-so-app-review`. Kiểm lại trước khi nộp. App: Hi1 Sellbird,
ID 1762199845261369.

## Việc phải xong trước khi nộp

| # | Việc | Ai làm | Vì sao |
|---|---|---|---|
| 1 | Máy chủ chạy 24/24 với tên miền cố định, HTTPS (`trien-khai.md`) | Khanni thuê, Claude hướng dẫn cài | Người duyệt mở app bất cứ lúc nào trong khoảng một tuần; địa chỉ tạm đổi là hỏng hồ sơ |
| 2 | Tìm người giữ Business Manager đã xác minh của Hi1, gắn app và Page vào đó | Khanni | Advanced Access đòi doanh nghiệp đã xác minh; app đang chưa gắn doanh nghiệp nào |
| 3 | Điền 7 mục `PRIVACY_*`, luật sư duyệt, đặt `PRIVACY_APPROVED=true` | Khanni, luật sư | Trang chính sách và xóa dữ liệu chưa mở công khai |
| 4 | Biểu tượng 1024x1024, không có logo hay nhãn hiệu Meta | Khanni gửi logo | Meta bắt buộc |
| 5 | Page phụ đã xuất bản, thuộc doanh nghiệp Hi1, chỉ có dữ liệu thử; cơ sở dữ liệu riêng, trống | Khanni tạo Page | Người duyệt đọc được Hộp thư, không để họ thấy khách thật |
| 6 | Thêm `pages_read_engagement` vào app; thêm quyền này và `business_management` vào cấu hình đăng nhập; gỡ `ads_management` | Khanni đồng ý, Claude thao tác được | Quyền xin phải khớp quyền app dùng |
| 7 | Mỗi quyền có ít nhất một lệnh gọi API thành công trong 30 ngày | Kết nối lại Page là có phần lớn; còn lại dùng Graph API Explorer | Meta đếm; có thể mất tới 2 ngày mới hiện |
| 8 | Quay 5 video theo kịch bản dưới | Khanni quay | Mỗi quyền một video riêng |
| 9 | Tạo tài khoản cho người duyệt, điền form, đồng ý điều khoản, bấm Submit | Khanni | Cam kết của doanh nghiệp, chỉ người của Hi1 được làm |

Chỉ chuyển app sang Live sau khi có kết quả. Đã nộp thì đừng đổi cài đặt app, có thể bị xét lại.
Nguồn: [hướng dẫn nộp](https://developers.facebook.com/documentation/resp-plat-initiatives/individual-processes/app-review/submission-guide.md).

Tài liệu Meta nói khác nhau về việc có phải nộp không:
[trang tổng quan Messenger](https://developers.facebook.com/documentation/business-messaging/messenger-platform/overview)
ghi không bắt buộc nếu chỉ nhắn cho Page của chính mình;
[trang Webhooks](https://developers.facebook.com/documentation/business-messaging/messenger-platform/webhooks)
ghi cần Advanced Access để nhận tin từ người không có vai trò trong app. Hồ sơ này theo trang Webhooks.

## Quyền xin: 5

| Quyền | App dùng để | Ghi chú |
|---|---|---|
| `pages_messaging` | Nhận, trả lời tin; một tin riêng cho người bình luận | Quyền chính |
| `pages_manage_metadata` | Đăng ký webhook tin nhắn, bình luận; đặt nút Bắt đầu và menu | |
| `pages_read_engagement` | Hiện bài của Page ở trang Bình luận; đọc bù tin bị lỡ (Conversations API) | |
| `pages_show_list` | Hiện danh sách Page để chọn | Các quyền trên phụ thuộc quyền này |
| `business_management` | App không gọi riêng | Meta bắt buộc kèm, ghi rõ là quyền phụ thuộc |

Không xin: `pages_read_user_content` (webhook `feed` chỉ cần `pages_manage_metadata` và `pages_show_list`), Human Agent (app
không gửi ngoài 24 giờ), `ads_management`, `leads_retrieval`, `pages_manage_ads`. Xin quyền không cần là lý do từ chối thường gặp
([trang Permissions](https://developers.facebook.com/documentation/development/permissions)).

## Cài đặt app

| Ô | Điền |
|---|---|
| App domains | tên miền của máy chủ |
| Privacy Policy URL | `https://<tên miền>/chinh-sach-rieng-tu` |
| User data deletion | Data deletion instructions URL: `https://<tên miền>/xoa-du-lieu` |
| Terms of Service URL | bỏ trống nếu Hi1 chưa có bản tiếng Anh hoặc tiếng Việt công khai |
| Category | Business and pages, hoặc mục gần nhất trong danh sách |
| Platform | Website, `https://<tên miền>/` |
| App purpose | Yourself or your own business |
| Valid OAuth Redirect URIs | `https://<tên miền>/ket-noi-page/ve` |
| Webhook callback URL | `https://<tên miền>/webhook` |
| Loại trải nghiệm, nếu hỏi | Hybrid: bot và người |

## Mô tả từng quyền (dán vào form)

### pages_messaging

```text
Hi1 is an e-commerce marketplace in Vietnam. Sellers message our own Facebook Page to ask how to open a shop. Our app, Hi1 Sellbird, is the internal tool our staff use to answer them.

How we use pages_messaging:
1. Receive messages sent to our Page and show them in a shared staff inbox.
2. An automated assistant, which introduces itself as automated, asks a few scripted questions (product, business registration, phone number, preferred call time) and sends answers our team approved in advance, such as the steps and the list of documents needed to open a shop. It may also send a link to our own document submission form.
3. Questions about fees, commission, contracts or complaints go to our staff. The app prepares a draft, and a staff member edits and approves it in the inbox before it is sent.
4. If a person who appears to want to sell comments on our Page's post, the app sends one private reply within 7 days. We message again only if the person answers.

Every other message is sent within 24 hours of the person's last message, including at most one reminder. A person can ask for a human at any time, and can stop all messages by sending "Dừng" (Stop).

Value for the user: sellers get an answer right away, including outside office hours, and reach the right staff member without repeating themselves. Without this permission the app cannot receive or answer messages.

Drafts are prepared with a third-party AI service (Anthropic). Phone numbers and email addresses are masked before text is sent to it. A product photo that a seller sends may also be processed by this service to prepare a sample listing. We do not sell this data or use it for advertising.
```

### pages_manage_metadata

```text
When an administrator connects our Page in Hi1 Sellbird, the app uses pages_manage_metadata to subscribe that Page to webhooks (messages, postbacks, referrals, message echoes, feed and messaging policy enforcement). This is how new messages and comments reach our staff inbox in real time, and how the app stops automatic sending at once if Meta reports a messaging policy problem.

On the same screen the administrator can tick a box to set the Page's Messenger "Get Started" button and a menu item for talking to a staff member, so that people can always reach a human.

Value for the user: people who write to our Page are answered quickly. Without this permission the app would not be told about new messages. We do not change any other Page setting.
```

### pages_read_engagement

```text
We use pages_read_engagement only on the Page we own and connect, for two things:

1. In the Comments screen, the app shows the text of our Page's post, with a link to it, above each comment waiting for an answer. Our staff need to see which post a person commented on in order to write a relevant private reply.
2. If our server was offline, the app reads our Page's recent conversations through the Conversations API, which requires this permission, so that messages received during the outage are not lost.

Value for the user: replies match what the person asked about, and nobody is left without an answer after an outage. From Page posts, we store only the text and link of our own posts, not posts written by other people. We do not build profiles or share this data.
```

### pages_show_list

```text
An administrator of our business signs in with Facebook in Hi1 Sellbird. The app uses pages_show_list to list the Pages that person manages, so that they can choose which Hi1 Page to connect. Only the Pages they tick are connected; the others are not stored.

This permission is also a dependency of pages_messaging, pages_manage_metadata and pages_read_engagement, which are the main permissions of our app. Without it, the administrator could not select the Page and the app could not obtain that Page's access token.
```

### business_management

```text
We request business_management only as a dependency of pages_messaging and pages_show_list, because our Page is owned by our business portfolio in Meta Business Suite. It lets the administrator grant the app access to a Page owned by the business during Facebook Login.

Our main permission is pages_messaging: answering sellers who message our own Page. We do not use business_management to read or change ad accounts, advertising data, people or any other business asset.
```

Mô tả đúng khi Page bật **Phễu tự động**, **Tự nhắn người bình luận** và **Tự gửi link nộp hồ sơ**. Bật cả ba lúc quay và suốt thời gian xét duyệt.

## Khai báo xử lý dữ liệu

| Meta hỏi | Trả lời nháp | Còn thiếu |
|---|---|---|
| Có bên xử lý dữ liệu không | Có | |
| Danh sách bên xử lý | Anthropic (dịch vụ AI, soạn câu trả lời; SĐT và email đã che, ảnh sản phẩm gửi nguyên); công ty cho thuê máy chủ | Tên công ty máy chủ |
| Nơi xử lý | Máy chủ: Việt Nam. Anthropic: Hoa Kỳ | Luật sư xác nhận nước xử lý của Anthropic theo hợp đồng |
| Bên chịu trách nhiệm dữ liệu | Công ty Cổ phần Hi1 Việt Nam, Việt Nam | Khanni xác nhận đúng tên pháp nhân |
| 12 tháng qua có giao dữ liệu cho cơ quan nhà nước vì an ninh quốc gia | Để trống | Khanni hỏi pháp chế, không đoán |
| Quy trình khi cơ quan nhà nước yêu cầu dữ liệu | Để trống | Pháp chế chọn đúng những gì công ty đang có |

Zalo và email chỉ nhận đường dẫn tới phiếu, không nhận dữ liệu khách.

## Hướng dẫn cho người duyệt (dán vào form)

Điền mật khẩu vào form của Meta, không ghi vào tài liệu này hay GitHub. Tạo tài khoản admin trên máy chủ sạch, khoá ngay khi có kết quả.

```text
Hi1 Sellbird is a web app used by our staff. The interface is in Vietnamese; English translations are given below.

SIGN IN
1. Open https://<domain>/dang-nhap
2. Enter the email and password provided in this form. No two-factor code is needed.

CONNECT A PAGE (pages_show_list, pages_manage_metadata, business_management)
3. Open "Thiết lập" (Settings), then "Kết nối Page" (Connect Page).
4. Click the Facebook button and sign in with your Meta test account. Grant the requested permissions and select a Page.
5. Tick the Page and click "Kết nối" (Connect). The Page now appears in Settings as connected.
Our test Page "<Page name>" is already connected, so you can skip steps 3 to 5.

MESSAGING (pages_messaging)
6. In Messenger, send "Tôi muốn mở shop" (I want to open a shop) to https://m.me/<page>. The assistant replies and asks what you sell.
7. Send "Hợp đồng có thời hạn bao lâu?" (How long is the contract?). The assistant says that staff will answer.
8. In the app, open "Hộp thư" (Inbox), select your conversation. A draft reply is waiting. Edit it if you wish, then click "Duyệt và gửi" (Approve and send). The reply arrives in Messenger.
9. Send "Dừng" (Stop). The app stops messaging you.

COMMENTS (pages_read_engagement)
10. Open "Bình luận" (Comments). Each card shows "Bài của Page" (the Page's post) above the person's comment. "Gửi tin riêng" (Send private reply) sends one private message.

If your account's messages do not reach the app because the app does not have Advanced Access yet, please use the sample conversations and comments already in the Inbox and Comments screens. They contain test data only. The screen recordings show the full flow.
```

## Kịch bản quay

Chung cho cả 5 video: quay riêng từng cái, 1080p trở lên, màn hình rộng tối đa 1440, không tiếng, con trỏ to, dùng chuột. Phụ đề tiếng
Anh từng bước vì giao diện là tiếng Việt. Chỉ dùng Page phụ và dữ liệu thử; che token, SĐT thật. Không cắt đoạn đăng nhập.

**Mở đầu, lặp lại ở cả 5 video:**

| Quay | Phụ đề |
|---|---|
| Đăng nhập web app bằng tài khoản admin | `An administrator signs in to Hi1 Sellbird` |
| Thiết lập, bấm Kết nối Page. Facebook đang ở trạng thái đăng xuất | `Settings > Connect Page` |
| Đăng nhập Facebook, chọn doanh nghiệp và Page, dừng 3 giây ở màn liệt kê quyền, bấm đồng ý | `The administrator grants the requested permissions` |

**Video 1, pages_show_list**

| Quay | Phụ đề |
|---|---|
| Màn Chọn Page để kết nối, rê chuột qua từng Page | `pages_show_list: the app lists the Pages this person manages` |
| Tích Page phụ, bấm Kết nối | `Only the selected Page is connected` |
| Thiết lập hiện Page đã kết nối | `The Page is now connected in the app` |

**Video 2, pages_manage_metadata**

| Quay | Phụ đề |
|---|---|
| Tích Page phụ và ô đặt nút Bắt đầu, menu; bấm Kết nối | `pages_manage_metadata: subscribe the Page to webhooks and set the Messenger menu` |
| Mở Messenger, thấy nút Bắt đầu và menu Gặp nhân viên | `The Get Started button and menu were set by the app` |
| Gửi một tin từ Messenger, tin hiện ở Hộp thư | `The new message arrives through the webhook` |

**Video 3, pages_messaging**

| Quay | Phụ đề |
|---|---|
| Messenger bên trái, Hộp thư bên phải. Gửi "Tôi muốn mở shop" | `A seller messages our Page` |
| Agent tự giới thiệu là trợ lý tự động và hỏi bán gì; trả lời, đi tiếp hai câu | `The automated assistant introduces itself and asks scripted questions` |
| Gửi "Hợp đồng có thời hạn bao lâu?" | `Contract questions go to our staff` |
| Hộp thư: nhân viên sửa bản soạn, bấm Duyệt và gửi; tin tới Messenger | `pages_messaging: staff approve the reply in the app, and it arrives in Messenger` |
| Người thử thứ hai bình luận "Tôi muốn bán hàng trên Hi1", nhận một tin riêng | `One private reply to a person who commented on our post` |
| Gửi "Dừng", mở Pipeline, thấy người đó ở mục Đã dừng | `The person sends Stop, and the app stops messaging them` |
| Trong trang quản trị app, mở API Integration Helper ở phần Messenger, tạo và gửi một lệnh cURL; che token | `Sending a test message with the API Integration Helper` |

**Video 4, pages_read_engagement**

| Quay | Phụ đề |
|---|---|
| Mở bài trên Page phụ, thấy nội dung bài và một bình luận thử | `A post on our own Page, with a comment` |
| Trang Bình luận trong app: khung Bài của Page hiện đúng nội dung đó | `pages_read_engagement: the app shows our Page's post above the comment` |
| Bấm Xem trên Facebook, rồi quay lại, sửa câu và bấm Gửi tin riêng | `Staff see the post, then send a relevant private reply` |

Dùng một bình luận agent để lại cho nhân viên, ví dụ chỉ viết "quan tâm". Bình luận agent đã tự nhắn thì không còn ở trang này.
Đợi khoảng một phút để nội dung bài hiện ra.

**Video 5, business_management**

| Quay | Phụ đề |
|---|---|
| Trong cửa sổ Facebook, dừng ở bước chọn doanh nghiệp | `Our Page is owned by our business portfolio` |
| Màn liệt kê quyền, bấm đồng ý | `business_management is requested only as a dependency of pages_messaging and pages_show_list` |
| Page của doanh nghiệp hiện trong app, bấm Kết nối | `The Page owned by the business can now be connected` |

## Lúc nộp

1. Ở trường hợp sử dụng Messenger, bấm Hành động cạnh từng quyền, chọn thêm vào yêu cầu Xét duyệt ứng dụng. Đủ 5 quyền.
2. Vào Xét duyệt > Xét duyệt ứng dụng > Chỉnh sửa. Điền lần lượt: cài đặt app, khai báo dữ liệu, hướng dẫn người duyệt, từng quyền (mô tả
   và video).
3. Đọc điều khoản, bấm Submit. Meta thường trả kết quả trong khoảng một tuần.
4. Trong lúc chờ: giữ máy chủ chạy, không đổi mật khẩu tài khoản duyệt, không đổi cài đặt app, xem email liên hệ mỗi ngày.
5. Được duyệt: chuyển app sang Live, khoá tài khoản duyệt, nối Page chính. Bị trả lại: đọc lý do từng quyền, sửa đúng chỗ rồi nộp lại.
