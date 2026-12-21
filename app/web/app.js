"use strict";
const el = (id) => document.getElementById(id);
let token = "",
  registering = false,
  courses = [],
  docs = [],
  active = null;
const pageSize = 10;
let noticeTimeout, onSave, searchTimer, pollTimer;
let page = 1, requestId = 0, hitsId = 0;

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
  "Invalid page range": "Belge içinden en fazla 50 ardışık sayfa seç.",
  "No text in selected pages": "Bu sayfalarda okunabilir metin yok.",
  "Not enough text for questions": "Üç soru için yeterli metin yok. Daha fazla sayfa seç.",
  "Select fewer pages": "Metin çok uzun. Daha az sayfa seç.",
  "Document text is not ready": "Belgenin metni henüz hazır değil.",
  "Local model is not installed": "Yerel model kurulu değil. README’deki kurulum adımlarına bak.",
  "Local model failed to start": "Yerel model başlatılamadı.",
  "Local model is busy": "Model başka bir istek üzerinde çalışıyor. Biraz sonra tekrar dene.",
  "Local model timed out": "İşlem zaman aşımına uğradı. Daha az sayfa seç.",
  "Search term is too short": "PDF içinde aramak için en az iki harf yaz.",
  "Invalid study guide": "Yanıt doğrulanamadı. Daha kısa bir sayfa aralığı dene.",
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
  resetFilters();
  requestId++;
  clearHits();
  clearTimeout(pollTimer);
  el("reader").close();
  el("study").close();
  el("sort").value = "newest";
  el("files").replaceChildren();
  el("courses").replaceChildren();
  el("workspace").hidden = el("logout").hidden = true;
  el("auth").hidden = false;
  mode(false);
}
async function api(path, method = "GET", data = null, format = "json") {
  const headers = {};
  const session = token;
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
    if (response.status === 401 && token && session === token) logout();
    const { detail } = await response.json().catch(() => ({}));
    if (Array.isArray(detail)) throw Error("Girdiğin bilgileri kontrol et.");
    throw Error(messages[detail] || detail || "İşlem tamamlanamadı.");
  }
  if (response.status === 204) return;
  if (format === "blob") return response.blob();
  if (format === "page") {
    return {
      items: await response.json(),
      total: Number(response.headers.get("X-Total-Count")),
    };
  }
  return response.json();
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
  const list = await api("/courses");
  if (current !== token) return;
  courses = list;
  if (active && !courses.some((c) => c.id === active)) {
    active = null;
    resetFilters();
  }
  render();
  await loadDocuments(page);
}
function resetFilters() {
  clearTimeout(searchTimer);
  el("filter").value = "";
  el("minPages").value = "";
  page = 1;
}
async function loadDocuments(target = 1, polling = false) {
  clearTimeout(searchTimer);
  clearTimeout(pollTimer);
  const id = ++requestId;
  const q = el("filter").value.trim();
  const min = el("minPages").value;
  const params = new URLSearchParams({
    page: target,
    page_size: pageSize,
    sort: el("sort").value,
  });
  if (active) params.set("course_id", active);
  if (q) params.set("q", q);
  if (min) params.set("min_pages", min);
  if (!polling) {
    el("results").textContent = "Yükleniyor…";
    el("pagination").hidden = true;
    el("files").replaceChildren();
    clearHits();
  }
  let result;
  try {
    result = await api("/documents?" + params, "GET", null, "page");
  } catch (error) {
    if (id !== requestId) return;
    el("results").textContent = "Belgeler yüklenemedi.";
    throw error;
  }
  // A slower response from a previous search must not overwrite newer results.
  if (id !== requestId) return;
  const pages = Math.max(1, Math.ceil(result.total / pageSize));
  if (target > pages) return loadDocuments(pages);
  page = target;
  docs = result.items;
  el("results").textContent = q || min ? result.total + (q ? " başlık eşleşti" : " sonuç") : "";
  el("pagination").hidden = pages <= 1;
  el("page").textContent = page + " / " + pages;
  el("previous").disabled = page === 1;
  el("next").disabled = page === pages;
  renderFiles();
  if (docs.some(inProgress)) {
    pollTimer = setTimeout(() => run(() => loadDocuments(page, true)), 3000);
  }
  if (q && !polling) {
    const search = ++hitsId;
    await loadHits(search, q, min);
    if (search === hitsId) await loadSimilar(search, q, min);
  }
}
function clearHits() {
  hitsId++;
  el("inside").hidden = el("moreHits").hidden = el("similar").hidden = true;
  el("hits").replaceChildren();
  el("similarHits").replaceChildren();
}
async function loadSimilar(id, q, min) {
  const params = new URLSearchParams({ q });
  if (active) params.set("course_id", active);
  if (min) params.set("min_pages", min);
  let found;
  try {
    found = await api("/search/similar?" + params);
  } catch {
    return; // The model is optional. Word search still works without it.
  }
  if (id !== hitsId) return;
  const shown = new Set([...el("hits").children].map((card) => card.dataset.page));
  const cards = found.map(hitCard).filter((card) => !shown.has(card.dataset.page));
  el("similarHits").append(...cards);
  el("similar").hidden = !cards.length;
}
async function loadHits(id, q, min, hitPage = 1) {
  const params = new URLSearchParams({ q, page: hitPage, page_size: pageSize });
  if (active) params.set("course_id", active);
  if (min) params.set("min_pages", min);
  el("inside").hidden = false;
  el("moreHits").hidden = true;
  if (hitPage === 1) el("insideStatus").textContent = "Aranıyor…";
  let result;
  try {
    result = await api("/search?" + params, "GET", null, "page");
  } catch (error) {
    if (id === hitsId) el("insideStatus").textContent = error.message;
    return;
  }
  if (id !== hitsId) return;
  el("insideStatus").textContent = result.total
    ? result.total + " sayfada bulundu"
    : "PDF’lerin içinde bulunamadı.";
  for (const hit of result.items) el("hits").append(hitCard(hit));
  el("moreHits").hidden = hitPage * pageSize >= result.total;
  el("moreHits").onclick = () => run(() => loadHits(id, q, min, hitPage + 1));
}
function hitCard(hit) {
  const doc = { id: hit.document_id, title: hit.title, page_count: hit.page_count };
  const card = button("", () => openReader(doc, hit.page_number), "hit");
  card.dataset.page = hit.document_id + "/" + hit.page_number;
  const text = node("span", "");
  // Text nodes only, so markup inside a PDF is never interpreted.
  text.append(...hit.excerpt.map((p) => (p.match ? node("mark", p.text) : p.text)));
  card.append(
    node("strong", hit.title),
    node("small", "Sayfa " + hit.page_number + (hit.is_ocr ? " · OCR" : "")),
    text,
  );
  return card;
}
function selected() {
  return courses.find((c) => c.id === active);
}
function render() {
  const list = el("courses");
  list.replaceChildren();
  const all = {
    id: null,
    name: "Tüm belgeler",
    document_count: courses.reduce((n, c) => n + c.document_count, 0),
    total_pages: courses.some((c) => c.total_pages == null)
      ? null
      : courses.reduce((n, c) => n + c.total_pages, 0),
  };
  for (const c of [all, ...courses]) {
    const b = button(
      c.name,
      () => {
        active = c.id;
        resetFilters();
        render();
        return loadDocuments();
      },
      active === c.id ? "selected" : "",
    );
    b.append(node("small", c.document_count));
    list.append(b);
  }
  const current = selected() || all;
  el("heading").textContent = current.name;
  el("summary").textContent =
    current.document_count + " PDF" +
    (current.total_pages == null ? "" : " · " + current.total_pages + " sayfa");
  el("manage").hidden = !active;
  el("add").textContent = courses.length ? "＋ PDF yükle" : "＋ İlk dersi ekle";
}
function formatSize(bytes) {
  if (bytes < 1024) return bytes + " bayt";
  const unit = bytes < 1024 ** 2 ? "KB" : "MB";
  const value = bytes / (unit === "KB" ? 1024 : 1024 ** 2);
  return value.toLocaleString("tr-TR", { maximumFractionDigits: 1 }) + " " + unit;
}
function inProgress(doc) {
  return ["queued", "processing"].includes(doc.text_status) &&
    Date.now() - Date.parse(doc.queued_at + "Z") < 600000;
}
function textAction(doc) {
  if (doc.text_status === "ready") {
    return button("Metni oku", () => openReader(doc));
  }
  if (inProgress(doc)) {
    return node("small", doc.text_status === "queued" ? "Sırada" : "İşleniyor…");
  }
  if (doc.text_status === "no_text") return node("small", "Metin bulunamadı");
  const label = doc.text_status === "pending" ? "Metin çıkar" : "Tekrar dene";
  return button(label, async () => {
    await api("/documents/" + doc.id + "/process", "POST");
    await loadDocuments(page);
  });
}
let readerRequest = 0;
const reader = el("reader");
el("readerClose").onclick = () => reader.close();
reader.onclose = () => {
  readerRequest++;
  el("pageText").textContent = el("readerTitle").textContent = "";
};
async function openReader(doc, number = 1) {
  const id = ++readerRequest;
  if (!reader.open) reader.showModal();
  el("readerTitle").textContent = doc.title;
  el("pageNumber").textContent = number + " / " + doc.page_count;
  el("pageText").textContent = "Yükleniyor…";
  el("pageBack").disabled = number === 1;
  el("pageForward").disabled = number === doc.page_count;
  el("pageBack").onclick = () => openReader(doc, number - 1);
  el("pageForward").onclick = () => openReader(doc, number + 1);
  try {
    const data = await api("/documents/" + doc.id + "/pages/" + number);
    if (id !== readerRequest || !reader.open) return;
    el("pageText").textContent = data.content || "Bu sayfada metin bulunamadı.";
    el("pageText").scrollTop = 0;
    if (data.is_ocr) el("pageNumber").textContent += " · OCR";
  } catch (error) {
    if (id === readerRequest && reader.open) el("pageText").textContent = error.message;
  }
}
const study = el("study");
let studyRequest = 0;
el("studyClose").onclick = () => study.close();
study.onclose = () => {
  studyRequest++;
  el("studyResult").replaceChildren();
  el("studyFile").textContent = "";
  el("studyForm").onsubmit = null;
};
function openStudy(doc) {
  const first = el("firstPage"), last = el("lastPage");
  first.max = last.max = doc.page_count;
  first.value = 1;
  last.value = Math.min(doc.page_count, 50);
  el("studyFile").textContent = doc.title + " · " + doc.page_count + " sayfa";
  el("studyStatus").textContent = "Yerel model, seçtiğin sayfalardan özet ve 3 soru hazırlayacak.";
  el("generate").disabled = false;
  el("studyForm").onsubmit = async (event) => {
    event.preventDefault();
    const id = ++studyRequest;
    const start = first.valueAsNumber, end = last.valueAsNumber;
    const status = el("studyStatus"), result = el("studyResult");
    result.replaceChildren();
    if (start > end || end - start >= 50) {
      status.textContent = messages["Invalid page range"];
      return;
    }
    el("generate").disabled = true;
    status.textContent = "Yerel model çalışıyor. Bu işlem biraz sürebilir…";
    try {
      const guide = await api("/documents/" + doc.id + "/study", "POST", {
        first_page: start, last_page: end,
      });
      if (!study.open || id !== studyRequest) return;
      status.textContent = "Sayfa " + start + "–" + end + " · Yapay zekâ hata yapabilir. Cevapları kaynak sayfayla karşılaştır.";
      result.append(
        node("h3", "Özet"),
        node("p", guide.summary),
        node("h3", "Boşluğu doldur · Cevabı görmek için soruyu aç"),
      );
      for (const item of guide.questions) {
        const card = node("details", "");
        card.append(
          node("summary", item.question),
          node("strong", item.answer),
          node("p", "“" + item.quote + "”"),
          button("Kaynak · Sayfa " + item.page, () => openReader(doc, item.page)),
        );
        result.append(card);
      }
    } catch (error) {
      if (id === studyRequest) status.textContent = error.message;
    } finally {
      if (id === studyRequest) el("generate").disabled = false;
    }
  };
  study.showModal();
}
function renderFiles() {
  const files = el("files");
  files.replaceChildren();
  if (!docs.length)
    files.append(
      node(
        "p",
        el("filter").value.trim()
          ? "Başlığı eşleşen belge yok."
          : el("minPages").value
          ? "Bu ölçütlere uyan belge yok."
          : courses.length
            ? "Burada henüz belge yok. İlk PDF’ni yükleyebilirsin."
            : "Derslerini ekleyerek arşivini oluşturmaya başla.",
      ),
    );
  for (const doc of docs) {
    const row = node("div", "", "file");
    const info = node("div", "", "info");
    const details = [courses.find((c) => c.id === doc.course_id)?.name];
    if (doc.page_count != null) details.push(doc.page_count + " sayfa");
    if (doc.size_bytes != null) details.push(formatSize(doc.size_bytes));
    info.append(
      node("strong", doc.title),
      node("small", details.filter(Boolean).join(" · ")),
    );
    const actions = node("div", "", "actions");
    const path = "/documents/" + doc.id;
    if (doc.text_status === "ready") {
      actions.append(button("Özet ve sorular", () => openStudy(doc)));
    }
    actions.append(
      textAction(doc),
      button("İndir", async () => {
        const blob = await api(path + "/download", "GET", null, "blob");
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
el("filter").oninput = () => {
  requestId++;
  clearTimeout(pollTimer);
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => run(() => loadDocuments()), 250);
};
el("minPages").onchange = el("sort").onchange = () => run(() => loadDocuments());
el("previous").onclick = () => run(() => loadDocuments(page - 1));
el("next").onclick = () => run(() => loadDocuments(page + 1));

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
    resetFilters();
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
      resetFilters();
      el("sort").value = "newest";
      await refresh();
      notice("PDF yüklendi.");
    } finally {
      el("add").disabled = false;
    }
  });
