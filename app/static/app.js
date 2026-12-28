// Bộ lọc tự gửi khi đổi, ô tìm nhanh trong danh sách, và nhãn số khi rê lên cột biểu đồ.
document.addEventListener("change", (e) => {
  const form = e.target.closest("form[data-auto]");
  if (form) form.requestSubmit();
});
const plain = (text) => text.normalize("NFD").replace(/\p{M}/gu, "").replace(/[đĐ]/g, "d").toLowerCase();
document.addEventListener("input", (e) => {
  if (!e.target.dataset.find) return;
  const words = plain(e.target.value);
  for (const row of document.querySelectorAll(e.target.dataset.find)) {
    row.classList.toggle("hide", !plain(row.textContent).includes(words));
  }
});
const tip = document.createElement("div");
tip.className = "tip";
for (const [on, off] of [["pointerover", "pointerout"], ["focusin", "focusout"]]) {
  document.addEventListener(on, (e) => {
    const mark = e.target.closest?.("[data-tip]");
    if (!mark) return;
    tip.textContent = mark.dataset.tip;
    document.body.append(tip);
    const box = mark.getBoundingClientRect();
    tip.style.left = `${Math.min(innerWidth - tip.offsetWidth - 8, Math.max(8, box.left + box.width / 2 - tip.offsetWidth / 2))}px`;
    tip.style.top = `${box.top - tip.offsetHeight - 6}px`;
  });
  document.addEventListener(off, () => tip.remove());
}
// Nút phải đợi lâu: đổi chữ để biết đang chạy, và bỏ qua lần bấm thứ hai.
document.addEventListener("click", (e) => {
  const link = e.target.closest("a[data-wait]");
  if (!link) return;
  if (link.ariaBusy) e.preventDefault();
  link.ariaBusy = "true";
  link.textContent = link.dataset.wait;
});
