# Hi1 Sellbird FB: đề xuất Bước 0 (chờ duyệt)

Ngày 23/12/2026. Chưa viết code, chưa tạo repo.

## 1. Những điểm khác với prompt

| # | Phát hiện | Ảnh hưởng | Độ chắc |
|---|---|---|---|
| 1 | Nghị định 13/2023 đã được thay bằng **Luật BVDLCN 91/2025/QH15** và **Nghị định 356/2025**, hiệu lực 01/01/2026 | Viết chính sách, đồng ý, xóa dữ liệu theo luật mới | Nhiều nguồn tư vấn khớp nhau, chưa đọc văn bản gốc |
| 2 | Gọi Claude API là **chuyển dữ liệu cá nhân ra nước ngoài**, kể cả khi VPS đặt ở Việt Nam | Có thể phải lập hồ sơ đánh giá tác động chuyển dữ liệu. Cần luật sư xác nhận | Suy luận của tôi |
| 3 | Meta đã **bỏ Handover Protocol** cho Messenger, thay bằng **Conversation Routing** | Dùng Conversation Routing khi chuyển hội thoại cho Merchant | Trang Meta |
| 4 | Thẻ **HUMAN_AGENT** (7 ngày) chỉ dành cho **người trả lời tay** | Agent tự gửi không được dùng thẻ này | Trang chính sách Meta |
| 5 | **Recurring notifications** ngừng từ 10/02/2026. Marketing Messages API thay thế, chưa rõ dùng được ở Việt Nam không | Bản pilot không có kênh nhắc qua Messenger sau 24 giờ | Trang Meta; phần Việt Nam chưa xác minh |
| 6 | Tin đầu từ quảng cáo **Click-to-Messenger** có thể mở cửa sổ tới **7 ngày** | Lợi cho chiến dịch pilot; code tính cửa sổ theo nguồn | Trang chính sách Meta |
| 7 | Lead Ads cần thêm quyền `pages_show_list`, `pages_manage_ads`, `ads_management` | Hồ sơ App Review dài hơn | Trang Meta |
| 8 | `vietnamese.opt_out` cũ **không nhận** "đừng nhắn" và "không nhận nữa". Câu "Không cần" (có thể chỉ là trả lời một câu hỏi) lại bị tính là từ chối | Không chép nguyên; viết bộ nhận mới cho hội thoại chat | Đã chạy thử |
| 9 | Có nguồn nói Meta tính phí theo tin trả lời trong cửa sổ từ 01/10/2026 | Nếu đúng, có thêm chi phí ngoài AI | **Chưa xác minh**, chỉ một nguồn thứ ba |

## 2. AGPL

- Repo cũ đang **công khai** trên GitHub.
- AGPL-3.0 điều 13: nếu bản sửa đổi phục vụ người dùng từ xa qua mạng thì phải cung cấp mã nguồn cho họ. Nhà bán nhắn tin với agent trên server có thể bị coi là trường hợp này. Đây không phải tư vấn pháp lý.
- **Đề xuất: viết mới, không chép mã Sellbird.** Phần thật sự cần dùng lại rất nhỏ. Repo mới private, không kèm ràng buộc AGPL.
- Cách khác: chép mã, giữ LICENSE/NOTICE, và chấp nhận công bố mã nguồn khi được yêu cầu.

## 3. Tái dùng và bỏ

So với bản mới nhất của `ethanplusai/sellbird`:

| Tệp | Nguồn gốc | Xử lý (theo phương án viết mới) |
|---|---|---|
| `onboarding.py` | Chỉ có ở bản Hi1 | Lấy ý tưởng phiếu bàn giao, viết lại trên Postgres |
| `vietnamese.py` | Chỉ có ở bản Hi1 | Lấy chức danh và cách bỏ dấu; viết lại phần opt-out |
| `zalo.py` | Chỉ có ở bản Hi1 | Lấy cách chia 4 nhóm; bỏ hàng chờ |
| `deals.py` | Hi1 sửa từ Sellbird | Giữ nguyên tắc chỉ tiến, không tự bàn giao |
| `events.py`, `untrusted.py` | Nguyên bản Sellbird | Viết lại (ngắn) |
| `handoff.py` | Nguyên bản Sellbird; là gọi MCP, không phải phiếu bàn giao | Bỏ |
| `skills/objection_handling`, `offer_strategy`, `lead_qualification` | Nguyên bản Sellbird, tiếng Anh, cho email lạnh | Bỏ |
| `skills/product_knowledge.md` | Chỉ có ở bản Hi1 | Làm nguyên liệu cho kho, **sau khi Hi1 xác nhận** (phí sàn, đối tác Viettel Post/VPBank, Cục XTTM) |

Bỏ: cold email, tìm kiếm Maps/OSM, verify email, hàng chờ Zalo, MCP cards, dashboard và bộ cài Windows.

## 4. Hạ tầng

| | (a) VPS tại VN + Docker | (b) Serverless + Postgres managed | (c) n8n nhận webhook, agent nội bộ |
|---|---|---|---|
| Dữ liệu | Lưu ở VN | Thường ở nước ngoài | Chia hai nơi |
| Vận hành | Tự lo cập nhật, sao lưu | Ít việc nhất | Phải giữ cả n8n lẫn máy nội bộ |
| Hàng đợi, tác vụ đêm | Một tiến trình worker | Phải ghép cron/queue | Phụ thuộc máy nội bộ bật |
| Đánh giá | **Đề xuất** | Được nếu chấp nhận dữ liệu ở ngoài | Không nên |

Chọn (a): Python 3.12, FastAPI, Postgres, SQLAlchemy/Alembic, hàng đợi trong Postgres, Caddy cho HTTPS, sao lưu mã hóa hằng ngày. Cần một tên miền con, ví dụ cho webhook và trang "Xóa dữ liệu".

## 5. Chi phí AI (ước tính, chưa đo)

Giá hiện hành, USD mỗi triệu token ([trang giá](https://platform.claude.com/docs/en/about-claude/pricing)):

| Model | Input | Đọc cache | Ghi cache 1 giờ | Output |
|---|---|---|---|---|
| `claude-haiku-5-5` (prompt ≤ 100k) | 0,10 | 0,01 | 0,20 | 0,50 |
| `claude-sonnet-5-6` | 2,00 | 0,10 | 4,00 | 10,00 |

Giả định: 200 lead/tháng; mỗi bản soạn 8k token đọc cache, 3k token mới, 1k token ra; khoảng 300 lần ghi cache mỗi tháng.

| Bản soạn mỗi lead | Ước tính mỗi tháng |
|---|---|
| 8 | khoảng 35–40 USD |
| 15 | khoảng 60–65 USD, **vượt 50** |

Cách giữ dưới 50: chỉ đưa đoạn kho liên quan vào prompt; gộp các tin đến liên tiếp rồi mới soạn; câu chào và câu mẫu không gọi Sonnet. Hạn mức cứng trong cấu hình, cảnh báo ở 80%.

Che SĐT trước khi gửi sang Claude để giảm dữ liệu chuyển ra ngoài.

## 6. Sơ đồ dữ liệu

```
pages(id, fb_page_id, name, token_enc, autonomy_level, auto_send_paused)
users(id, email, password_hash, role: seller_dev|merchant|admin)
contacts(id, page_id, psid, name, phone_enc, category, segment, stage, owner_id,
         first_cta_ref, first_source, consent_at, opted_out_at, retain_until)   UNIQUE(page_id, psid)
conversations(id, contact_id, window_expires_at, window_basis, handled_by)
messages(id, conversation_id, mid UNIQUE, direction, text, sent_by, created_at)
comments(id, page_id, comment_id UNIQUE, private_replied_at)
drafts(id, conversation_id, text, reason, sources[], confidence, needs_human, status,
       reviewed_by, reviewed_at)
stage_events(id, contact_id, from, to, actor, lost_reason, at)
handoffs(id, contact_id, summary, checklist_9, assignee_id, notified_at, accepted_at)
opt_outs(id, page_id, psid, phrase, at)
consents(id, contact_id, purpose, text_shown, at)
cta_refs(ref, campaign, note)
missing_questions(id, question, conversation_id, status)
webhook_events(id, dedupe_key UNIQUE, payload, processed_at)
jobs(id, kind, payload, run_at, attempts, status)
ai_usage(id, model, input, output, cache_read, cache_write, cost_usd, at)
settings(key, value)
audit_log(id, user_id, action, target, at)
```

Số gửi Hub đếm từ `stage_events`. Xóa dữ liệu theo yêu cầu sẽ ẩn danh bản ghi thay vì xóa dòng, để số đã gửi không lệch.

## 7. Quyền Meta

| Quyền | Để làm gì |
|---|---|
| `pages_messaging` | Nhận, gửi tin; trả lời riêng bình luận |
| `pages_manage_metadata` | Đăng ký webhook |
| `pages_show_list`, `pages_read_engagement` | Liệt kê Page, đọc bài và bình luận |
| `pages_manage_engagement` | Chỉ cần nếu trả lời công khai dưới bình luận; bản pilot có thể không xin |
| `leads_retrieval`, `pages_manage_ads`, `ads_management` | Lead Ads |

- Trả lời riêng: một tin mỗi bình luận, trong 7 ngày.
- App ở Standard Access chỉ đọc được dữ liệu của người có vai trò trong app. Muốn pilot với khách thật cần Advanced Access, nên **xin App Review và Business Verification sớm**. Yêu cầu hiện hành tôi chưa đọc được.
- Mã `ref` của link m.me với **người nhắn lần đầu** cần kiểm bằng Page thử (có thể đến trong `postback.referral` khi bấm "Bắt đầu").

## 8. Rủi ro

1. App Review chậm hoặc bị từ chối, làm lùi pilot.
2. Duyệt tay mọi tin mà người duyệt không kịp thì lỡ cửa sổ 24 giờ. Cần thông báo khi còn 4 giờ.
3. Agent nói sai phí hoặc cam kết. Chặn bằng nhóm "luôn cần người" và chỉ trả lời từ kho đã duyệt.
4. Prompt injection từ tin nhắn hoặc bình luận. Nội dung người gửi được rào là dữ liệu; model không có quyền gửi hay đổi giai đoạn.
5. Pháp lý dữ liệu (mục 1, dòng 1 và 2).
6. Zalo Bot: theo nguồn bên thứ ba, gói Basic có 3 bot, 50 người dùng mỗi bot, 3.000 tin mỗi tháng, 3 nhóm (Beta). Email là kênh dự phòng.
7. Luật yêu cầu công bố chat tự động ở một số nơi; nên nói rõ "trợ lý của Hi1" ở tin đầu.

## 9. Tài liệu Hi1 cần thu thập

1. Giới thiệu Hi1; ngành hàng nhận và không nhận.
2. Biểu phí, hoa hồng, hội viên Hi1; xác nhận "không thu phí sàn" và phạm vi.
3. Thanh toán, đối soát, vận chuyển, đổi trả, khiếu nại.
4. Điều kiện ưu đãi "dựng shop miễn phí 10 sản phẩm" (hạn, ai được, làm trong bao lâu).
5. Checklist 9 mục và giấy tờ mở shop; hợp đồng mẫu.
6. 30–50 câu hỏi nhà bán hay hỏi, kèm câu trả lời đã duyệt.
7. Trả lời cho các từ chối: phí, đã bán Shopee, không rành công nghệ, sàn mới chưa có đơn.
8. Giọng văn: xưng hô, độ dài, emoji, từ cấm.
9. Câu chuyện nhà bán thật, kèm văn bản đồng ý cho dùng.
10. Chính sách quyền riêng tư công khai, thời hạn lưu, người phụ trách dữ liệu.
11. Danh sách người duyệt, người Merchant, giờ trực, email dự phòng.

Gửi Word, PDF hay ghi chú đều được; tôi chuyển thành tệp kho và đánh dấu chỗ cần xác nhận.

## 10. Câu hỏi cho bạn

1. Ai duyệt tin, trong khung giờ nào?
2. Hi1 đã có Meta Business Manager và app Meta chưa? Đã xác minh doanh nghiệp chưa?
3. Page chính và Page phụ có chung Business Manager không?
4. `interested` gửi Hub có đúng là giai đoạn "Muốn mở shop" không? Ngày tính theo giờ Việt Nam?
5. Hạ tầng: (a)?
6. Mã nguồn: viết mới, repo private `Hi1-Sellbird-FB`?
