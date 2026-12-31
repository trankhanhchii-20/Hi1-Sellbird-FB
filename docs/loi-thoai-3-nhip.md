# Lời thoại khâu C theo 3 nhịp

Chủ dự án tạm duyệt ngày 26/12/2026. Đã có trong mã, ở `app/loi-thoai-3-nhip.yaml`. Đổi câu nào thì sửa cả hai tệp, vì test đối chiếu hai bên.

Đây là lời agent nói với nhà bán ở từng nhịp, đi cùng [sơ đồ full luồng](workflow/so-do-full-luong.png). Mỗi câu có mã riêng để gọi khi cần sửa. Mã CH là câu tương ứng trong bộ câu hỏi nhà bán (đối soát 22/12/2026, không nằm trong repo).

## Còn thiếu thông tin

Chưa có câu trả lời thì agent không nói chi tiết các ý này.

1. **Hỗ trợ truyền thông gồm những gì:** [KÊNH NÀO, MẤY BÀI, TRONG BAO LÂU].
2. **Ưu đãi cho nhà bán mới:** [ƯU ĐÃI, THỜI HẠN, ĐIỀU KIỆN]. Câu "dựng shop miễn phí 10 sản phẩm" chưa có nguồn.
3. **Thời gian mở shop:** [SỐ NGÀY TỪ LÚC ĐỦ HỒ SƠ].

## Giá trị agent dùng để mời

Agent nói giá trị ngay từ tin đầu và nhắc lại đầy đủ sau bài mẫu. Bốn ý dưới đây đều có trong tài liệu của Hi1.

| Mã | Giá trị | Nguồn |
| --- | --- | --- |
| V1 | Mở gian hàng và dùng sàn miễn phí hoàn toàn trong suốt thời gian tham gia | Mẫu hợp đồng hợp tác 11.11.2026, Điều 4 |
| V2 | Hi1 hỗ trợ truyền thông miễn phí | Sổ tay nhà bán, mục Lợi ích; hợp đồng, Điều 2 |
| V3 | Nhân viên hỗ trợ tạo gian hàng, đăng bài và SEO | Hợp đồng, Điều 3; sổ tay |
| V4 | Có livestream và voucher để tự bán, giá do shop tự quyết | Sổ tay; hợp đồng, Điều 1 |

Khi có đơn vẫn có thể phát sinh phí cổng thanh toán và phí ship. Vì vậy agent nói “mở gian hàng miễn phí”, không nói “không mất khoản nào”, và nêu hai khoản này ở N2.3 trước khi mời nhà bán đăng ký.

Agent được tự nói V1, G1, G2 và G7 (ưu đãi, Khanni đồng ý 31/12/2026) đúng nguyên văn đã duyệt, chỉ bớt chữ "ạ" khi ghép nhiều câu thành một tin
(Khanni, 29/12/2026: mỗi tin nhiều nhất một chữ "ạ"; 31/12/2026: chữ "Dạ" chỉ ở đầu tin). Mọi câu khác về phí vẫn cần người trả lời.

## Nhịp 1: gợi quan tâm

Mục tiêu là nhà bán nói đang bán gì. Agent chưa xin số điện thoại.

| Mã | Khi nào | Lời agent | Nút |
| --- | --- | --- | --- |
| N1.1 | Tin đầu tiên | Chào mình, em là trợ lý tự động của Hi1. Mở gian hàng trên Hi1 hoàn toàn miễn phí, có nhân viên hỗ trợ dựng gian hàng và Hi1 hỗ trợ truyền thông cho sản phẩm. Mình đang bán sản phẩm gì ạ? | Nông sản, Đặc sản chế biến, Đồ thủ công, Khác |
| N1.2 | Bán nông sản | Dạ nông sản lên Hi1 thì mình bán thẳng tới người mua và tự quyết giá ạ. Hi1 còn hỗ trợ truyền thông miễn phí để giới thiệu sản phẩm. | Theo N2.3 |
| N1.3 | Bán đặc sản chế biến | Dạ đặc sản thì khách hay muốn xem tận mắt. Trên Hi1 mình livestream ngay trong app được, và Hi1 hỗ trợ truyền thông miễn phí ạ. | Theo N2.3 |
| N1.4 | Bán đồ thủ công | Dạ đồ thủ công cần kể được cách làm. Mình livestream cho khách xem được, Hi1 hỗ trợ đăng bài và truyền thông miễn phí ạ. | Theo N2.3 |
| N1.5 | Một lần, trong tin nêu quyền lợi (N2.3), trước câu mời mở gian hàng | Mình gửi em 1 ảnh sản phẩm, kèm tên, giá, quy cách và nơi sản xuất. Em làm thử bài đăng bán cho mình xem trước ạ. | Theo N2.3 |
| N1.6 | Chỉ muốn xem thử | Dạ mình cứ xem thoải mái. Mình đang bán sản phẩm gì để em gửi thông tin cho đúng ạ? | Như N1.1 |

Sản phẩm khác ba nhóm trên thì agent dùng câu chung: “Dạ trên Hi1 mình bán thẳng tới người mua, tự quyết giá, và được hỗ trợ truyền thông miễn phí ạ.”

Hai câu trong mã chưa nằm trong bản duyệt: hỏi tên khi khách chỉ gửi ảnh (`hoi_ten`), và hỏi chỗ cần sửa khi khách bấm "Cần sửa" ở N2.1 (`bai_mau.sua`).

**Lên nhịp 2** khi nhà bán đã cho biết đang bán gì. Ảnh chỉ để làm bài mẫu, không bắt buộc và không giữ khách lại ở
nhịp 1 (Khanni yêu cầu 28/12/2026).

## Nhịp 2: cho thấy giá trị

Mục tiêu là nhà bán hình dung được gian hàng của mình và hết băn khoăn chính.

| Mã | Khi nào | Lời agent | Nút |
| --- | --- | --- | --- |
| N2.1 | Đã có ảnh và thông tin | BẢN XEM TRƯỚC, chưa đăng lên sàn. [BÀI MẪU]. Mình thấy bài này đúng sản phẩm của mình chưa ạ? | Đúng rồi, Cần sửa |
| N2.2 | Chỉ khi khách bấm nút "Chưa có ảnh" ở tin cũ, nút này không còn hiện | Dạ không sao ạ, có ảnh lúc nào mình gửi em lúc đó. Em gửi mình xem trước quyền lợi khi mở gian hàng nhé. | Gửi tiếp N2.3 |
| N2.3 | Ngay khi biết khách bán gì, sau câu lợi ích N1.2 đến N1.4 | Mở gian hàng trên Hi1, mình được: (1) miễn phí mở gian hàng và dùng sàn suốt thời gian tham gia; (2) nhân viên hỗ trợ dựng gian hàng, đăng bài; (3) Hi1 hỗ trợ truyền thông miễn phí, có sẵn livestream và voucher. Chỉ khi có đơn mới có phí cổng thanh toán nếu khách trả trực tuyến, và phí ship nếu shop miễn phí ship. Mình muốn mở gian hàng luôn không ạ? | Muốn mở shop, Các bước mở shop, Hỏi thêm |
| N2.4 | Bấm “Hỏi thêm” | Dạ mình đang băn khoăn điều gì ạ? | Phí bán hàng, Đang bán sàn khác, Ngại công nghệ, Có đơn không |
| N2.5 | Bấm “Các bước mở shop”, hoặc hỏi thủ tục (khi đó nối câu hỏi nhịp 3) | Dạ mở shop có 4 bước: (1) mình gửi hồ sơ; (2) Hi1 kiểm tra hồ sơ; (3) hai bên ký hợp đồng; (4) Hi1 hỗ trợ tạo tài khoản và gian hàng. Cần gấp thì mình gọi hotline 1900 066 859. Mình muốn bắt đầu luôn, hay xem trước 9 mục hồ sơ cần chuẩn bị ạ? | Gửi hồ sơ ngay, Xem 9 mục hồ sơ, Hỏi thêm. Page chưa bật tự gửi link thì nút đầu là Muốn mở shop |
| N2.6 | Bấm “Gửi hồ sơ ngay” | Dạ mình nộp hồ sơ tại: https://hi1-thu-ho-so-nha-ban.vercel.app<br>- Số điện thoại quản trị không đổi được sau khi tạo shop, mình chọn số dùng lâu dài.<br>- Tài khoản ngân hàng đứng tên công ty hoặc hộ kinh doanh.<br>Vướng chỗ nào mình nhắn em hoặc gọi hotline 1900 066 859. Gian hàng chỉ mở khi hồ sơ được duyệt. | Nối câu hỏi còn thiếu của nhịp 3 |
| N2.7 | Bấm “Xem 9 mục hồ sơ” | Hồ sơ mở gian hàng gồm 9 mục:<br>1. Đăng ký kinh doanh (bản PDF)<br>2. Tên shop<br>3. Số điện thoại quản trị (không đổi được sau khi tạo shop)<br>4. Địa chỉ kho lấy hàng<br>5. Logo<br>6. Email<br>7. Tài khoản ngân hàng đứng tên công ty hoặc hộ kinh doanh, không dùng tài khoản cá nhân<br>8. Giấy tờ sản phẩm (công bố, chứng nhận)<br>9. Hợp đồng và phụ lục: Hi1 gửi, mình ký rồi gửi lại<br>Trang nộp hồ sơ còn cần bảng giá (có sẵn mẫu Excel) và ảnh sản phẩm. Mình đừng gửi giấy tờ hay số tài khoản trong tin nhắn này nhé.<br>Mình muốn làm hồ sơ luôn không ạ? | Gửi hồ sơ ngay, Hỏi thêm |

**Lên nhịp 3** khi nhà bán bấm “Muốn mở shop” hoặc “Gửi hồ sơ ngay”, hỏi giấy tờ, hỏi thủ tục hoặc cho số điện thoại.

### Câu gỡ băn khoăn

Mỗi câu chỉ trả lời một lần, rồi agent quay lại bước đang dở.

| Mã | Nhà bán nói | Lời agent | Nguồn |
| --- | --- | --- | --- |
| G1 | Sợ mất phí | Dạ mở gian hàng và dùng sàn Hi1 hoàn toàn miễn phí ạ. Khi có đơn, tiền hàng có thể trừ phí cổng thanh toán nếu khách trả trực tuyến, và phí ship nếu shop miễn phí ship cho khách. | CH-002; hợp đồng, Điều 4 |
| G2 | Đang bán Shopee, TikTok | Dạ Hi1 không thay kênh mình đang bán, chỉ thêm một kênh, mở miễn phí và được hỗ trợ truyền thông ạ. Giá bán trên Hi1 do shop tự quyết. | CH-014; hợp đồng, Điều 1 và 4 |
| G3 | Không rành công nghệ | Dạ mình yên tâm, nhân viên Hi1 hỗ trợ tạo tài khoản, gian hàng và hướng dẫn sử dụng ạ. | CH-015 |
| G4 | Sàn mới có đơn không | Dạ em không dám hứa số đơn. Hi1 hỗ trợ truyền thông miễn phí, có livestream và voucher để mình chủ động bán. Mở gian hàng miễn phí nên mình thử thêm một kênh ạ. | CH-013 |
| G5 | Hi1 có uy tín không | Dạ em hiểu mình cần kiểm tra kỹ. Đơn vị vận hành là Công ty Cổ phần Hi1 Việt Nam, mã số doanh nghiệp 0110882146. Mình có thể tra mã số này ạ. | CH-018 |
| G7 | Hỏi chung về ưu đãi, hỗ trợ cho nhà bán. Khanni đồng ý tự gửi 31/12/2026. Hỏi mức giảm, voucher, thời hạn thì chờ người | Dạ Hi1 hỗ trợ dựng gian hàng miễn phí cho tất cả nhà bán, không giới hạn số sản phẩm. | CH-005 |
| G6 | Hỏi phí chi tiết, hợp đồng, ngày nhận tiền | Dạ phần này em nhờ nhân viên Hi1 trả lời mình cho chính xác ạ. | Chuyển nhân viên (C9a) |

## Nhịp 3: chốt bước tiếp

Mục tiêu là đủ thông tin để nhân viên Merchant gọi. Điều nào nhà bán đã nói thì agent bỏ qua.

| Mã | Khi nào | Lời agent | Nút |
| --- | --- | --- | --- |
| N3.1 | Vừa vào nhịp 3 | Dạ em hỗ trợ mình luôn. Mình đã có đăng ký kinh doanh chưa ạ? | Có rồi, Chưa có |
| N3.2 | Có đăng ký kinh doanh | Mình cho em số điện thoại để nhân viên Hi1 gọi hướng dẫn hồ sơ mở shop ạ. Số này chỉ dùng cho việc đó. | Gửi số điện thoại |
| N3.3 | Đã có số | Hi1 gọi mình lúc nào tiện ạ? Chọn giờ là mình đồng ý để Hi1 gọi. | Gọi ngay, Gọi hotline, Sáng mai, Chiều mai, Tối mai, Không gọi |
| N3.4 | Đã chọn giờ | Dạ em đã ghi nhận. Nhân viên Hi1 sẽ gọi mình [GIỜ ĐÃ CHỌN] ạ. | Kèm link nộp hồ sơ nếu đủ điều kiện D1 |
| N3.5 | Chưa có đăng ký kinh doanh | Dạ em ghi nhận ạ. Nhân viên Hi1 sẽ tư vấn mình về điều kiện đăng ký trong giờ làm việc. | Chuyển nhân viên (C9b) |
| N3.6 | Chuyển nhân viên (khách bấm "Gặp nhân viên Hi1", chưa có đăng ký kinh doanh, sửa bài mẫu quá 3 lần) mà chưa có số | [Câu chuyển nhân viên] Mình cho em số điện thoại để được liên hệ nhanh nhất qua Zalo hoặc gọi điện ạ. Số này chỉ dùng để hỗ trợ mở gian hàng. | Gửi số điện thoại |
| N3.7 | Vừa cho số sau N3.6 | Dạ em nhận được số rồi. Nhân viên Hi1 sẽ liên hệ mình qua Zalo hoặc gọi điện trong giờ làm việc, mình để ý cả tin nhắn chờ trên Zalo ạ. | Lập phiếu, báo nhân viên Merchant |

**Câu thêm ngày 31/12/2026, Khanni đã duyệt câu nhắc Zalo N3.10, chưa duyệt các câu còn lại:**

| Mã | Khi nào | Lời agent |
| --- | --- | --- |
| N3.8 | Số khách gửi thừa hay thiếu chữ số, lần đầu | Dạ số này đang có [SỐ CHỮ SỐ] chữ số, còn số di động có 10 chữ số. Mình kiểm tra rồi gửi lại giúp em nhé, để nhân viên Hi1 gọi đúng số ạ. |
| N3.9 | Số vẫn sai | Dạ số này vẫn chưa đúng, em chuyển nhân viên Hi1 hỗ trợ mình trong giờ làm việc. Mình có số khác thì nhắn em nhé. |
| N3.10 | Vừa có số, một lần, đứng trước câu hỏi giờ gọi N3.3 | Nhân viên Hi1 sẽ gọi hoặc nhắn Zalo qua số này, mình để ý cả tin nhắn chờ trên Zalo giúp em nhé. Zalo dùng số khác thì mình nhắn em số đó. |
| N3.11 | Bấm "Gọi ngay" trong giờ làm việc | Dạ em đã báo nhân viên Hi1 gọi mình sớm nhất có thể ạ. |
| N3.12 | Bấm "Gọi ngay" ngoài giờ | Dạ bây giờ ngoài giờ làm việc, nhân viên Hi1 sẽ gọi mình từ 9h sáng mai ạ. Cần gấp thì mình gọi hotline 1900 066 859. |
| N3.13 | Bấm "Gọi hotline" | Dạ mình gọi hotline 1900 066 859 nhé. Muốn Hi1 gọi lại thì mình chọn giờ bên dưới ạ. |

Cách hỏi lại khi khách chưa trả lời đúng ý nằm ở mục `hoi_lai` trong `app/loi-thoai-3-nhip.yaml`: mỗi câu hỏi có hai cách nói khác.

Nhà bán cho số điện thoại ở nhịp nào thì phiếu cũng được lập và báo nhân viên Merchant ngay.

## Tin nhắc sau 20 giờ im lặng

Mỗi nhà bán chỉ nhận một tin, theo nhịp đang dừng. Tin nào cũng kết bằng: “Không muốn nhận tin nữa thì mình nhắn Dừng giúp em.”

| Mã | Dừng ở | Lời agent |
| --- | --- | --- |
| T1 | Nhịp 1 | Dạ mở gian hàng trên Hi1 miễn phí, và Hi1 hỗ trợ truyền thông cho sản phẩm ạ. Mình gửi 1 ảnh kèm tên và giá, em làm thử bài đăng bán cho mình xem. |
| T2 | Nhịp 2 | Dạ mở gian hàng trên Hi1 miễn phí, có nhân viên hỗ trợ dựng và đăng bài. Mình muốn làm tiếp, hay còn băn khoăn điều gì ạ? |
| T3 | Nhịp 3 | Dạ hồ sơ của mình chỉ còn thiếu [ĐIỀU CÒN THIẾU] ạ. Mình nhắn em là nhân viên Hi1 hỗ trợ bước tiếp theo. |

## Sau 24 giờ

- **Đã có số điện thoại:** nhân viên Merchant gọi theo phiếu.
- **Chưa có số:** agent ngừng nhắn và chờ nhà bán nhắn lại. Khi họ quay lại, agent tiếp tục từ nhịp đang dở.
- **Muốn chăm tiếp tự động:** Meta có [tin marketing trả phí](https://developers.facebook.com/documentation/business-messaging/messenger-platform/marketing-messages-on-messenger/faq.md), chỉ gửi được cho người đã bấm đồng ý nhận tin. Chưa thử với Page của Hi1, nên để thành việc riêng sau khi 3 nhịp chạy ổn.

## Agent không được nói

- Số khách hàng, số đơn hay doanh số của Hi1.
- So sánh phí với sàn khác, nói “rẻ nhất” hoặc “không mất khoản nào”.
- Ưu đãi hay thời gian mở shop khi chưa có câu được duyệt.
