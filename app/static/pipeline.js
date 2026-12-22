// Kéo thẻ sang cột khác: điền ô "Chuyển tới" rồi gửi đúng biểu mẫu của thẻ đó.
let dragged = null;
document.addEventListener("dragstart", (e) => { dragged = e.target.closest("article"); });
for (const column of document.querySelectorAll(".col")) {
  column.addEventListener("dragover", (e) => e.preventDefault());
  column.addEventListener("drop", (e) => {
    e.preventDefault();
    const form = dragged && dragged.querySelector("form.move");
    if (!form || column.contains(dragged)) return;
    const stage = column.dataset.stage;
    if (stage === "tu_choi_lien_he") return;
    form.elements.to.value = stage;
    if (stage.startsWith("khong_") && !form.elements.reason.value) {
      form.elements.reason.focus();
      return;
    }
    form.requestSubmit();
  });
}
