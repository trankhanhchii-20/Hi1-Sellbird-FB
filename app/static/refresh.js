// Mở hội thoại là thấy tin mới nhất. Điện thoại cuộn cả trang, máy tính chỉ cuộn khung tin.
const talk = document.querySelector(".talk");
const scroller = talk && (matchMedia("(max-width: 980px)").matches ? talk.closest(".inbox") : talk);
if (talk) {
  talk.scrollTop = talk.scrollHeight;
  if (scroller !== talk) document.querySelector(".reply").scrollIntoView({ block: "end" });
}
const start = scroller ? scroller.scrollTop : 0;

// Tải lại Hộp thư mỗi 5 giây, trừ khi đang sửa một bản soạn, đang chọn ô nhập hoặc đang đọc tin cũ.
let dirty = false;
document.addEventListener("input", () => { dirty = true; });
setInterval(() => {
  const tag = document.activeElement && document.activeElement.tagName;
  const reading = scroller && Math.abs(scroller.scrollTop - start) > 40;
  if (!dirty && !reading && !["TEXTAREA", "SELECT", "INPUT"].includes(tag)) location.reload();
}, 5000);
