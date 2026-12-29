import pytest

from app.learn import SAME_QUESTION, likeness, scrub, worth_learning


@pytest.mark.parametrize("text, name, clean", [
    ("Chị Lan ơi, gọi 0912 345 678 nhé", "Nguyễn Thị Lan", "Chị ơi, gọi [SĐT] nhé"),
    ("Nguyễn thị lan bán chè", "Nguyễn Thị Lan", "[tên] bán chè"),
    ("Em ở 12 đường Lê Lợi, phường Bến Nghé", None, "Em ở [địa chỉ], [địa chỉ]"),
    ("CCCD 001 234 567 890, mail a@b.vn", None, "CCCD [số], mail [email]"),
    ("Hotline 1900 066 859, 1900066859", None, "Hotline 1900 066 859, 1900066859"),
    ("Gửi chị Lan Hương nhé, anh Nam", None, "Gửi chị nhé, anh"),
    ("Mình tên là Trần Văn Bình", None, "Mình tên là [tên]"),
    ("Anh Chị gửi ảnh, bên em lên sàn Shopee", None, "Anh Chị gửi ảnh, bên em lên sàn Shopee"),
    ("Chị cần đăng ký kinh doanh", None, "Chị cần đăng ký kinh doanh"),
    ("Hoa quả sấy và hoa tươi", "Trần Mai", "Hoa quả sấy và hoa tươi"),
])
def test_scrub(text, name, clean):
    assert scrub(text, name) == clean


@pytest.mark.parametrize("before, after, reason, learn", [
    ("Dạ em chào chị ạ.", "Em chào anh", "", False),
    ("Trả tiền sau 5 ngày", "Trả tiền sau 7 ngày", "", True),
    ("Mở gian hàng có mất phí", "Mở gian hàng không mất phí", "", True),
    ("Hi1 hỗ trợ đăng bài", "Hi1 hỗ trợ đăng bài", "sai_giong", False),
    ("Hi1 hỗ trợ mình đăng bài ạ", "Hi1 hỗ trợ mình đăng bài", "sai_giong", True),
    ("Trả sau 5 ngày", "Trả sau 9 ngày cho riêng chị", "rieng_khach", False),
    ("Em kiểm tra rồi báo lại sau nhé", "Mình cần căn cước và ảnh sản phẩm để mở gian hàng", "", True),
])
def test_worth_learning(before, after, reason, learn):
    assert worth_learning(before, after, reason) is learn


def test_likeness():
    assert likeness("Mở shop cần giấy tờ gì vậy em?", "mo shop can giay to gi a") >= SAME_QUESTION
    assert likeness("Mở shop cần giấy tờ gì?", "Bao lâu nhận được tiền hàng?") < 0.3
    assert likeness("ạ", "dạ") == 0
