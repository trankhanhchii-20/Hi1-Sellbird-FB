// Tải lại Hộp thư mỗi 5 giây, trừ khi đang sửa một bản soạn hoặc đang chọn ô nhập.
let dirty = false;
document.addEventListener("input", () => { dirty = true; });
setInterval(() => {
  const tag = document.activeElement && document.activeElement.tagName;
  if (!dirty && !["TEXTAREA", "SELECT", "INPUT"].includes(tag)) location.reload();
}, 5000);
