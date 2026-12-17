"use strict";
const el = (id) => document.getElementById(id);
let token = "",
  registering = false,
  courses = [],
  docs = [],
  active = null;
let noticeTimeout, onSave;

const messages = {
  "Invalid email or password": "E-posta veya şifre yanlış.",
  "Email already registered": "Bu e-posta zaten kayıtlı.",
  "Login required": "Oturumun sona erdi. Tekrar giriş yap.",
  "Remove the documents first": "Önce derse ait belgeleri sil.",
  "File not found": "PDF dosyası depolama klasöründe bulunamadı.",
  "Encrypted PDFs are unsupported": "Şifreli PDF yüklenemiyor.",
  "File exceeds the upload limit": "PDF en fazla 20 MB olabilir.",
  "Invalid PDF filename": "Geçerli bir PDF dosyası seç.",
  "Expected PDF content": "Dosyanın içeriği PDF biçiminde değil.",
  "Unreadable PDF": "PDF okunamadı.",
};
function notice(message) {
  clearTimeout(noticeTimeout);
  el("notice").textContent = message;
  el("notice").hidden = false;
  noticeTimeout = setTimeout(() => {
    el("notice").hidden = true;
  }, 4500);
}
async function run(fn) {
  try {
    await fn();
  } catch (err) {
    notice(err.message);
  }
}
function logout() {
  token = "";
  active = null;
  courses = [];
  docs = [];
  el("dialog").close();
  el("access").reset();
  el("filter").value = "";
  el("files").replaceChildren();
  el("courses").replaceChildren();
  el("workspace").hidden = el("logout").hidden = true;
  el("auth").hidden = false;
  mode(false);
}
async function api(path, method = "GET", data = null, binary = false) {
  const headers = {};
  if (token) headers.Authorization = "Bearer " + token;
  const multipart = data instanceof FormData;
  if (data && !multipart) headers["Content-Type"] = "application/json";
  const body = data && !multipart ? JSON.stringify(data) : data;
  const response = await fetch(path, {
    method,
    headers,
    body,
    cache: "no-store",
  });
  if (!response.ok) {
    if (response.status === 401 && token) logout();
    const { detail } = await response.json().catch(() => ({}));
    if (Array.isArray(detail)) throw Error("Girdiğin bilgileri kontrol et.");
    throw Error(messages[detail] || detail || "İşlem tamamlanamadı.");
  }
  if (response.status === 204) return;
  return binary ? response.blob() : response.json();
}
function mode(register) {
  registering = register;
  el("welcome").textContent = el("submitLogin").textContent = register
    ? "Kayıt ol"
    : "Giriş yap";
  el("switch").textContent = register
    ? "Zaten hesabın var mı? Giriş yap"
    : "Hesabın yok mu? Kayıt ol";
  el("password").minLength = register ? 8 : 1;
  el("password").placeholder = register ? "En az 8 karakter" : "";
  el("password").autocomplete = register ? "new-password" : "current-password";
}
el("switch").onclick = () => mode(!registering);
el("logout").onclick = logout;
el("access").onsubmit = (event) => {
  event.preventDefault();
  run(async () => {
    const data = {
      email: el("email").value.trim(),
      password: el("password").value,
    };
    el("submitLogin").disabled = true;
    try {
      if (registering) await api("/register", "POST", data);
      const result = await api("/login", "POST", data);
      token = result.access_token;
      el("password").value = "";
      el("who").textContent = result.email;
      await refresh();
      el("auth").hidden = true;
      el("workspace").hidden = el("logout").hidden = false;
    } finally {
      el("submitLogin").disabled = false;
    }
  });
};

function node(type, text, cls = "") {
  const n = document.createElement(type);
  n.textContent = text;
  n.className = cls;
  return n;
}
function button(text, fn, cls) {
  const b = node("button", text, cls);
  b.onclick = () => run(fn);
  return b;
}
async function refresh() {
  const current = token;
  const [list, files] = await Promise.all([api("/courses"), api("/documents")]);
  if (current !== token) return;
  courses = list;
  docs = files;
  if (!courses.some((c) => c.id === active)) active = null;
  render();
}
function selected() {
  return courses.find((c) => c.id === active);
}
function render() {
  const list = el("courses");
  list.replaceChildren();
  for (const c of [{ id: null, name: "Tüm belgeler" }, ...courses]) {
    const b = button(
      c.name,
      () => {
        active = c.id;
        el("filter").value = "";
        render();
      },
      active === c.id ? "selected" : "",
    );
    b.append(
      node("small", docs.filter((d) => !c.id || d.course_id === c.id).length),
    );
    list.append(b);
  }
  el("heading").textContent = selected()?.name || "Tüm belgeler";
  el("manage").hidden = !active;
  el("add").textContent = courses.length ? "＋ PDF yükle" : "＋ İlk dersi ekle";
  renderFiles();
}
function renderFiles() {
  const q = el("filter").value.trim().toLocaleLowerCase("tr");
  const visible = docs.filter(
    (d) =>
      (!active || d.course_id === active) &&
      d.title.toLocaleLowerCase("tr").includes(q),
  );
  const files = el("files");
  files.replaceChildren();
  if (!visible.length)
    files.append(
      node(
        "p",
        q
          ? "Bu başlıkla eşleşen belge yok."
          : courses.length
            ? "Burada henüz belge yok. İlk PDF’ni yükleyebilirsin."
            : "Derslerini ekleyerek arşivini oluşturmaya başla.",
      ),
    );
  for (const doc of visible) {
    const row = node("div", "", "file");
    const info = node("div", "", "info");
    info.append(
      node("strong", doc.title),
      node("small", courses.find((c) => c.id === doc.course_id)?.name || ""),
    );
    const actions = node("div", "", "actions");
    const path = "/documents/" + doc.id;
    actions.append(
      button("İndir", async () => {
        const blob = await api(path + "/download", "GET", null, true);
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = doc.title + ".pdf";
        a.click();
        setTimeout(() => URL.revokeObjectURL(a.href), 30000);
      }),
      button("Adı değiştir", () =>
        edit("Belge adı", doc.title, (name) =>
          api(path, "PATCH", { title: name }),
        ),
      ),
      button(
        "Sil",
        () => remove("Belge silinsin mi?", doc.title, path),
        "danger",
      ),
    );
    row.append(node("span", "PDF", "badge"), info, actions);
    files.append(row);
  }
}
el("filter").oninput = renderFiles;

function dialog(title, hint, kind, fn) {
  el("action").textContent = title;
  el("hint").textContent = hint;
  el("hint").hidden = !hint;
  el("entry").hidden = el("entry").disabled = kind !== "edit";
  el("target").hidden = el("target").disabled = kind !== "course";
  el("save").textContent =
    kind === "delete" ? "Sil" : kind === "course" ? "Dosya seç" : "Kaydet";
  onSave = fn;
  el("dialog").showModal();
}
function edit(title, value, fn) {
  el("entry").value = value;
  el("entry").maxLength = 250;
  dialog(title, "", "edit", async () => {
    const name = el("entry").value.trim();
    if (!name) throw Error("Ad boş bırakılamaz.");
    await fn(name);
  });
  el("entry").select();
}
function remove(title, name, path) {
  dialog(title, name + " kalıcı olarak silinecek.", "delete", () =>
    api(path, "DELETE"),
  );
}
el("cancel").onclick = () => el("dialog").close();
el("editor").onsubmit = (event) => {
  event.preventDefault();
  run(async () => {
    el("save").disabled = true;
    el("dialog").close();
    try {
      await onSave();
      await refresh();
    } finally {
      el("save").disabled = false;
    }
  });
};
function newCourse() {
  edit("Ders ekle", "", async (name) => {
    active = (await api("/courses", "POST", { name })).id;
    el("filter").value = "";
  });
}
el("newCourse").onclick = newCourse;
el("editCourse").onclick = () =>
  edit("Ders adı", selected().name, (name) =>
    api("/courses/" + active, "PATCH", { name }),
  );
el("deleteCourse").onclick = () =>
  remove("Ders silinsin mi?", selected().name, "/courses/" + active);

function chooseFile(cid) {
  el("picker").dataset.course = cid;
  el("picker").click();
}
el("add").onclick = () => {
  if (!courses.length) return newCourse();
  if (active || courses.length === 1)
    return chooseFile(active || courses[0].id);
  el("target").replaceChildren(...courses.map((c) => new Option(c.name, c.id)));
  dialog("Ders seç", "PDF hangi derse ait?", "course", () =>
    chooseFile(el("target").value),
  );
};
el("picker").onchange = () =>
  run(async () => {
    const file = el("picker").files[0];
    if (!file) return;
    el("picker").value = "";
    if (file.size > 20 * 1024 * 1024)
      throw Error("PDF en fazla 20 MB olabilir.");
    const data = new FormData();
    data.append("file", file);
    el("add").disabled = true;
    try {
      await api(
        "/courses/" + el("picker").dataset.course + "/documents",
        "POST",
        data,
      );
      el("filter").value = "";
      await refresh();
      notice("PDF yüklendi.");
    } finally {
      el("add").disabled = false;
    }
  });
