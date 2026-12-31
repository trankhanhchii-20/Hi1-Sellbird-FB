# Phễu tự động

Bật theo từng Page ở trang Thiết lập (mặc định tắt). Chạy một lần để Page có nút "Bắt đầu" và menu
"Gặp nhân viên Hi1":

    docker compose run --rm web python -m app.cli setup-messenger <PAGE_ID>

Lời theo 3 nhịp nằm ở `app/loi-thoai-3-nhip.yaml`, Khanni tạm duyệt 26/12/2026 ([bản đầy đủ](loi-thoai-3-nhip.md)).
Lời chào, câu hỏi nhịp 3 và câu chuyển nhân viên vẫn ở `playbooks/luong-tu-dong.yaml`. Sửa câu đã duyệt thì sửa cả tệp
lời thoại lẫn tài liệu, vì test đối chiếu hai bên. Hai câu `hoi_ten` và `bai_mau.sua` chưa có trong bản duyệt.

## Ba nhịp

| Nhịp | Agent làm gì | Lên nhịp sau khi |
| --- | --- | --- |
| 1. Gợi quan tâm | Mời mở gian hàng miễn phí, hỏi sản phẩm. Chưa xin SĐT | Khách cho biết đang bán gì, không cần chờ ảnh |
| 2. Cho thấy giá trị | Nêu lợi ích hợp sản phẩm, nêu trọn quyền lợi kèm phí cổng thanh toán và phí ship, mời gửi ảnh một lần để làm bài mẫu (không bắt buộc), gỡ băn khoăn, mời mở shop | Bấm "Muốn mở shop", hỏi thủ tục, đồng ý mở, hoặc cho SĐT |
| 3. Chốt bước tiếp | Hỏi đăng ký kinh doanh, SĐT, giờ gọi, mỗi lượt một điều | Đủ thì chốt giờ gọi |

Khách nhảy thẳng tới nhịp 3 được và không bị hỏi lùi về sản phẩm hay ảnh. Khi đó link nộp hồ sơ không tự gửi (chưa mời gửi ảnh),
phiếu ghi lý do để nhân viên Merchant hỏi thêm.

## Agent được nói gì về phí

- Mỗi tin agent gửi nhiều nhất một chữ "ạ" (Khanni, 29/12/2026): ghép nhiều câu thì chỉ giữ chữ cuối.
- Chữ "Dạ" chỉ đứng ở đầu tin (Khanni, 31/12/2026), kể cả câu lấy từ kho và câu Claude soạn.
- Tự nói đúng nguyên văn: lời mời miễn phí, G1 (sợ mất phí), G2 (đang bán sàn khác), G7 (ưu đãi chung cho nhà
  bán, Khanni đồng ý 31/12/2026). Mỗi câu nói một lần. Khách hỏi hai điều đều có lời duyệt thì trả lời đủ hai.
- Chờ người: hoa hồng, phần trăm, hợp đồng, thuế, phí ship, thanh toán, ngày nhận tiền, câu có con số, câu Claude không
  chắc, hoặc hỏi lại câu đã đáp. Khách nhận câu G6.
- Người mua: Claude chắc thì agent ngừng hỏi, chuyển CSKH; khách có hỏi thì nhận câu G6. Chưa chắc thì coi như chưa rõ và
  phễu vẫn chạy.
- Không nói: ưu đãi ngoài câu G7, thời gian mở shop, chi tiết hỗ trợ truyền thông, số đơn. Hi1 chưa có thông tin.

## Cách chạy

- Khách đã nói điều nào thì bỏ qua điều đó.
- Khách hỏi ngang: trả lời trước, rồi hỏi một điều còn thiếu.
- Không theo: hỏi lại tối đa 2 lần, mỗi lần đổi cách nói, sau đó chuyển nhân viên.
- Số điện thoại thừa hay thiếu chữ số: nói rõ sai chỗ nào một lần, sai nữa thì chuyển nhân viên. Ghi chú không chép số
  khách gõ, nhân viên xem trong hội thoại. Số máy bàn 02 (11 chữ số) được nhận.
- Vừa có số thì nhắc khách để ý Zalo, một lần. Khách cho số Zalo khác thì phiếu hiện cả hai số.
- **Gọi ngay**: phiếu ghi GỌI NGAY và báo Zalo lại lần nữa với chữ GẤP, theo đúng người nhận phiếu của Page. Ngoài giờ
  (`REVIEW_HOUR_START`, `REVIEW_HOUR_END`) agent hẹn giờ mở cửa kế tiếp, không hứa gọi liền.
- **Gọi hotline**: agent gửi số kèm nút mở cuộc gọi của Messenger. Meta chỉ nhận số dạng +84, nên nút gọi
  +841900066859 (`HOTLINE_CALL`). Chưa thử đầu 1900 với +84 trên máy thật; không gọi được thì để trống biến này,
  tin vẫn ghi số. Meta từ chối nút thì agent tự gửi bản chỉ có chữ.
- Ngừng ngay khi khách bấm "Gặp nhân viên", tỏ ý không muốn, nhắn "Dừng", hoặc nhân viên nhắn từ Page.
- **Chuyển nhân viên mà chưa có SĐT thì xin số ngay trong tin chuyển** (Khanni, 29/12/2026), chỉ một lần. Không xin khi đã
  có số, vừa xin ở câu trước, khách chọn "Không gọi", hoặc khách không muốn. Khách không cho số vẫn được chuyển. Khách cho
  số thì agent báo đã nhận, lập phiếu, rồi ngừng.
- Lập phiếu tay trên web khi chưa có SĐT: màn hình cảnh báo và có nút "Xin số trước", gửi đúng câu xin số ở trên. Nhân
  viên vẫn lập phiếu được khi chưa có số.
- **Khách vừa cho SĐT là lập phiếu và báo Merchant ngay**, dù còn thiếu điều khác. Agent vẫn hỏi tiếp.
- Có thêm thông tin thì cập nhật chính phiếu đó, không báo lại. Khách chọn giờ gọi hoặc Merchant bấm
  "Tôi đã nhận phiếu" thì chuyển giai đoạn "Đã chuyển Merchant" và agent thôi hỏi.
- **Sau khi chuyển Merchant** (Khanni, 31/12/2026): agent vẫn trả lời câu có lời duyệt sẵn (phí mở shop, các bước, 9 mục hồ
  sơ, các câu gỡ băn khoăn), không hỏi hay kéo gì. Câu khác thì nhắn câu G6 và để bản soạn chờ người. Câu trong kho chỉ tự
  gửi khi Page cho phép, như trước khi chuyển. Nhân viên đã nhắn khách, khách từ chối, hoặc đã xin gặp
  người trước khi chuyển: agent im. Bản soạn ở bước này bỏ câu
  hỏi dẫn cuối tin. Câu hẹn gửi nhiều nhất mỗi giờ một lần.
- Khách chọn "Không gọi", tỏ ý bực, nhắn "Dừng" hay xin xóa dữ liệu: phiếu ghi rõ; hai trường hợp sau ẩn luôn SĐT.
- Page tắt phễu hoặc đang "Dừng tự gửi": không tự lập phiếu, nhân viên bấm Chuyển Merchant.

## Ai nhận phiếu

Admin chọn ở mục **Nhân viên**: thêm tài khoản, gắn mã Zalo của từng người, chọn các nhân viên Merchant phụ trách từng
Page (nhiều người cho một Page), và phiếu mới báo cho ai:

- **CSKH** (mặc định): họ mở mục **Bàn giao**, giao từng phiếu cho một nhân viên Merchant.
- **Cả đội nhân viên Merchant của Page**: ai bấm nhận trước thì phụ trách; CSKH vẫn giao hoặc chuyển được.

Người được giao nhận Zalo rồi bấm nhận phiếu. Không ai trong nhóm được báo có Zalo, hoặc Zalo lỗi, thì báo danh sách
chung (`ZALO_CHAT_IDS`, rồi email). Lấy mã Zalo: nhân viên nhắn "chào" cho bot, admin bấm
"Tìm Zalo vừa nhắn bot". Web nghe bot liên tục: nhân viên nhắn lúc nào bot cũng trả lại mã Zalo của họ. Bot cài hoặc thay ngay trong mục này
(khung **Bot Zalo**, dán Bot Token), không cần khởi động lại máy chủ; chưa cài thì dùng `ZALO_BOT_TOKEN`. Tài khoản admin chỉ tạo bằng `python -m app.cli create-user`.

## Gửi không chờ duyệt

Câu kịch bản, bài mẫu, tin nhắc một lần, câu xác nhận. Câu trả lời câu hỏi vẫn theo mức tự chủ của
Page; phí ngoài các câu đã duyệt, hợp đồng, khiếu nại, câu ngoài kho luôn chờ người (khi đó agent chưa hỏi tiếp).
Nút "Dừng tự gửi" tắt cả phễu.

## Câu hẹn khi phải chờ nhân viên

Hỏi phí chi tiết, hợp đồng thì khách nhận câu G6. Câu khác phải chờ người thì agent gửi ngay "Dạ em ghi nhận câu hỏi ạ. Nhân viên Hi1 trả
lời mình trong giờ làm việc.", mỗi giờ tối đa một lần. Ngoài giờ duyệt, nếu đã đặt `HOLDING_MESSAGE` thì dùng câu đó,
mỗi đêm một lần. Nhân viên đã vào trả lời thì agent không gửi nữa.
Đổi câu bằng `HOLDING_MESSAGE_FLOW`; để trống là tắt.

## Tự gửi link nộp hồ sơ

Khanni chốt ngày 25/12/2026. Công tắc riêng theo Page ở trang Thiết lập, mặc định tắt, chỉ chạy cùng Phễu tự động.

**Trước khi bật:** nộp thử một hồ sơ trên web và xem hồ sơ có tới nơi không. Ngày 25/12/2026 web đã cài địa chỉ
nhận hồ sơ (Google Apps Script, đẩy về Google Drive) nhưng chưa ai nộp thử.

Link gửi đi là link trơn, không gắn mã phiếu hay SĐT vì web không đọc tham số. Merchant đối chiếu hồ sơ với phiếu
bằng SĐT.

Nhà bán đủ 5 điều và chọn giờ gọi thì câu xác nhận kèm link, một lần, trong Messenger. Chỉ gửi khi:

- có đăng ký kinh doanh và đúng nhóm hàng Hi1 nhận;
- không còn việc hay câu hỏi nào chờ nhân viên;
- biết rõ sản phẩm: khách tự nói tên, không chỉ bấm nút nhóm hàng;
- không thấy dấu hiệu thực phẩm chức năng, thuốc, mỹ phẩm, rượu bia, hóa chất trong lời khách và bài mẫu.

Còn lại khách chỉ nhận câu xác nhận như cũ. Phiếu Merchant ghi giờ đã gửi link, hoặc vì sao chưa gửi để Merchant tự
quyết. Bộ lọc nhóm hàng dựa vào từ khóa và Claude nên có thể sót: Merchant vẫn kiểm khi gọi.
Đổi link bằng `ONBOARDING_URL` (phải là https), đổi lời bằng `ONBOARDING_TEXT` (giữ `{link}`).

## Tự nhắn người bình luận

Khanni chốt ngày 25/12/2026. Bật ở trang Thiết lập, theo từng Page, mặc định tắt. Nên bật cùng Phễu tự động; nếu
không, người bình luận trả lời rồi vẫn phải chờ nhân viên duyệt từng tin.

- Chỉ nhắn người có vẻ muốn bán hàng, qua tính năng trả lời riêng bình luận của Meta, trong 7 ngày.
- Mỗi người một tin, dù bình luận nhiều lần. Người đó trả lời thì agent mới nhắn tiếp, trong 24 giờ.
- Tin đầu nói rõ là trợ lý tự động và cách từ chối (nhắn "Dừng"). Đổi câu bằng `COMMENT_AUTO_TEXT`.
- Không chắc, có vẻ bực, không có chữ, hoặc người đã có hội thoại: để lại ở trang Bình luận, có ghi lý do.
- Người đã nhắn "Dừng": bỏ qua. ID ở bình luận có thể khác ID nhắn tin, nên chỉ nhận ra khi hai ID trùng nhau hoặc
  người đó từng được nhắn riêng qua bình luận.
- Không rõ tin đã đi chưa thì không gửi lại; nhân viên kiểm trên Page.
- "Dừng tự gửi" tắt cả phần này. Bình luận có từ trước khi bật không được nhắn tự động.

## Nối tiếp sau tin tự động của Meta

Khanni yêu cầu ngày 29/12/2026. Business Suite có thể tự nhắn người bình luận trúng từ khóa ("Comment to message").

- Dán nguyên câu đó vào ô **Tin tự động của Meta** ở Thiết lập, mỗi tin cách nhau một dòng trống, ít nhất 20 ký tự.
- Page gửi tin chứa trọn câu đã khai thì ghi là "Tự động của Meta", agent không dừng. Tin chèn tên khách thì chỉ dán
  phần không có tên. Đổi câu bên Meta mà quên khai lại thì agent dừng cho nhân viên, như trước.
- Khách trả lời thì agent tự giới thiệu là trợ lý tự động rồi hỏi tiếp. Người này được ghi nguồn "bình luận".
- Mỗi bài chỉ để một bên nhắn: chạy công cụ của Meta thì tắt "Tự nhắn người bình luận", vì mỗi bình luận chỉ nhận
  một tin riêng.

## Bài mẫu

Câu xin ảnh xin luôn tên, giá, quy cách, nơi sản xuất (Khanni yêu cầu 25/12/2026).
Bắt buộc chỉ ảnh và tên; điều khác thiếu thì để "…" trong bài, không hỏi thêm. Chỉ có ảnh thì agent hỏi tên, không
đoán theo ảnh. Tên, giá, quy cách, nơi sản xuất lấy đúng lời nhà bán; Claude chỉ viết phần mô tả. Ảnh khác hẳn tên
nhà bán nói thì chuyển nhân viên.

Cuối bài hỏi bài đã đúng chưa, có nút "Đúng rồi" và "Cần sửa". Nhà bán sửa thì làm lại bài, tối đa 3 lần rồi chuyển nhân viên. Nhà bán không
sửa mà trả lời câu tiếp theo thì coi như đúng.

Bài luôn ghi "bản xem trước". Có từ công dụng, chứng nhận (OCOP,
hữu cơ...) mà khách không nói thì không gửi, chuyển nhân viên. Bộ lọc theo từ khóa không bắt được mọi
mô tả sai: tuần đầu nên đọc lại các bài đã gửi. Ảnh không được lưu trên máy chủ, chỉ lưu đường dẫn Meta.

## Cần thử khi có Page thật

Tên miền máy chủ ảnh của Meta (hiện chỉ nhận fbcdn.net, fbsbx.com, facebook.com), nút số điện thoại,
menu cố định, và việc bấm lại link `m.me` có mở cửa sổ 24 giờ.
