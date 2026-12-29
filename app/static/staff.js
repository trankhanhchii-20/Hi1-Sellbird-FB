// Tìm Zalo vừa nhắn bot: hỏi lại danh sách mỗi 2 giây, tới 5 phút, và hiện người mới ngay trên trang.
const WAIT = 5 * 60 * 1000;
const find = document.getElementById("find-zalo");
const people = document.getElementById("zalo-people");
const say = (text) => { document.getElementById("zalo-status").textContent = text; };
const pause = (ms) => new Promise((done) => setTimeout(done, ms));

function show({ id, name }) {
  const list = people.querySelector("ul");
  for (const old of list.children) if (old.dataset.id === id) old.remove();
  const row = document.createElement("li");
  const text = document.createElement("span");
  const code = document.createElement("small");
  row.dataset.id = id;
  code.textContent = `Mã Zalo: ${id}`;
  text.append(name || "Không rõ tên", code);
  row.append(text);
  list.prepend(row);
  document.getElementById("zalo-chats").append(new Option(name, id));
  people.classList.remove("hide");
}

async function search() {
  const end = Date.now() + WAIT;
  const known = new Set([...people.querySelectorAll("li")].map((row) => row.dataset.id));
  let errors = 0;
  while (Date.now() < end) {
    let response = null;
    try {
      response = await fetch("/nhan-vien/tim-zalo", {
        method: "POST", body: new URLSearchParams({ csrf: find.dataset.csrf }),
      });
    } catch { /* mất mạng thoáng qua: thử lại bên dưới */ }
    if (response?.status === 403 || response?.redirected) return "Phiên đã hết hạn. Tải lại trang rồi bấm tìm lại.";
    if (response?.ok) {
      errors = 0;
      const fresh = (await response.json()).chats.filter((c) => !known.has(c.id));
      fresh.reverse().forEach(show);
      if (fresh.length) return `Đã thấy ${fresh.map((c) => c.name || "một người").join(", ")}. Chép mã bên dưới vào ô "Mã Zalo nhận phiếu".`;
    } else if (++errors === 3) return "Chưa đọc được từ Zalo. Thử lại sau ít phút.";
    await pause(2000);
  }
  return "Đã đợi 5 phút mà chưa thấy ai mới. Nhờ người đó kiểm lại đúng tên bot rồi nhắn lần nữa.";
}

find?.addEventListener("click", async () => {
  const label = find.querySelector("span");
  const before = label.textContent;
  const end = Date.now() + WAIT;
  const tick = () => {
    const left = Math.max(0, Math.round((end - Date.now()) / 1000));
    label.textContent = `Đang đợi, còn ${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`;
  };
  find.disabled = true;
  say('Đang đợi tin. Mở bot trên Zalo và nhắn "chào" ngay bây giờ.');
  tick();
  const timer = setInterval(tick, 1000);
  say(await search());
  clearInterval(timer);
  label.textContent = before;
  find.disabled = false;
});
