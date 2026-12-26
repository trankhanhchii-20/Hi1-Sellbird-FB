# Chống spam cho agent

Giới hạn gửi tin được chặn bằng mã, vì hướng dẫn cho AI không bảo đảm được 100%. Mã lỗi đối chiếu với
[trang mã lỗi](https://developers.facebook.com/documentation/business-messaging/messenger-platform/error-codes) và
[sự kiện cảnh báo](https://developers.facebook.com/docs/messenger-platform/reference/webhook-events/messaging_policy_enforcement)
của Meta ngày 26/12/2026. Chưa thử với Page thật.

## Theo Meta

| Khi | Hệ thống làm |
| --- | --- |
| Webhook báo `warning` hoặc `block` | Dừng tự gửi cả Page, ghi lý do, báo qua `ALERT_*` |
| Webhook báo `unblock` | Báo cho người. Không tự bật lại |
| Lỗi gửi 10/1893063, 2022 hoặc 613/2018338, ở tin nhắn hay bình luận | Dừng cả Page như trên |
| Lỗi gửi 551, 10/2018108 hoặc 200/1545041 | Thôi tự gửi cho người đó tới khi họ nhắn lại |

Chỉ admin bật lại, bằng nút "Cho tự gửi lại" ở trang Thiết lập. Nhân viên vẫn gửi tay được. Bộ canh kiểm mỗi phút nên
cảnh báo tới trong khoảng một phút, nhắc lại sau 6 giờ. Chưa đặt `ALERT_EMAILS` hay `ALERT_ZALO_CHAT_IDS` thì cảnh báo chỉ
hiện trong Hộp thư. Cần đăng ký thêm sự kiện webhook `messaging_policy_enforcement`.

## Đề xuất, Khanni chưa duyệt con số

| Quy tắc | Cấu hình |
| --- | --- |
| Mỗi Page tự nhắn tối đa 20 người bình luận một ngày; phần vượt ở lại trang Bình luận kèm lý do | `COMMENT_DAILY_LIMIT` |
| 3 trong 20 người được tự nhắn gần nhất từ chối thì tắt Tự nhắn người bình luận và báo | `COMMENT_STOP_LIMIT`, `COMMENT_STOP_WINDOW` |
| Không tự gửi hai tin giống hệt liền nhau cho một người | `BLOCK_REPEATS` |

Quy tắc cuối không áp cho câu phễu hỏi lại: câu đó đã giới hạn 2 lần và chỉ gửi khi khách vừa nhắn. Sau khi admin bật lại
Tự nhắn người bình luận, 20 người gần nhất vẫn được tính, nên thêm một người từ chối có thể tắt lại ngay.
