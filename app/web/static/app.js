// CQRS Envanter — istemci tarafı
// Komutlar /api/commands/* (POST), sorgular /api/queries/* (GET) uç noktalarına gider.

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => document.querySelectorAll(sel);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const money = (n) => "₺" + Number(n || 0).toLocaleString("tr-TR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const num = (n) => Number(n || 0).toLocaleString("tr-TR");
// Boş alan 0 sayılır. parseInt yerine Number: "1e3" gibi girdiler 1 değil 1000 olarak okunur.
const toNumber = (v) => (v === null || String(v).trim() === "" ? 0 : Number(v));

// ------------------------------------------------------------------
// Zaman gösterimi: "3 dakika önce"; tam tarih fareyle üzerine gelince görünür.
// ------------------------------------------------------------------
const fullTime = (iso) => iso ? new Date(iso).toLocaleString("tr-TR", { dateStyle: "short", timeStyle: "medium" }) : "";
const relative = new Intl.RelativeTimeFormat("tr", { numeric: "auto" });
function ago(iso) {
  if (!iso) return "";
  const sec = Math.round((new Date(iso) - Date.now()) / 1000);
  const abs = Math.abs(sec);
  if (abs < 45) return "az önce";
  if (abs < 3600) return relative.format(Math.round(sec / 60), "minute");
  if (abs < 86400) return relative.format(Math.round(sec / 3600), "hour");
  if (abs < 7 * 86400) return relative.format(Math.round(sec / 86400), "day");
  return fullTime(iso);
}
const timeTag = (iso) => `<time datetime="${esc(iso)}" title="${esc(fullTime(iso))}">${esc(ago(iso))}</time>`;

const EVENT_LABELS = {
  ProductRegistered: "Ürün kaydedildi",
  StockReceived: "Stok girişi",
  StockIssued: "Stok çıkışı",
  StockAdjusted: "Sayım düzeltmesi",
  ProductDeactivated: "Ürün pasifleştirildi",
};
const MOVEMENT_LABELS = { IN: "Giriş", OUT: "Çıkış", ADJUST: "Düzeltme" };
const MOVEMENTS = {
  receive: {
    command: "ReceiveStock", qtyLabel: "Miktar", noteLabel: "Referans / Not",
    placeholder: "İrsaliye no, tedarikçi…", button: "Stok Girişi Yap", done: "Stok girişi kaydedildi",
  },
  issue: {
    command: "IssueStock", qtyLabel: "Miktar", noteLabel: "Referans / Not",
    placeholder: "Sipariş no, teslim alan…", button: "Stok Çıkışı Yap", done: "Stok çıkışı kaydedildi",
  },
  adjust: {
    command: "AdjustStock", qtyLabel: "Sayılan Miktar", noteLabel: "Açıklama (zorunlu)",
    placeholder: "Ör. Yıl sonu sayımı", button: "Sayımı Kaydet", done: "Sayım düzeltmesi kaydedildi",
  },
};

let selectableProducts = [];   // komut formundaki aktif ürünler (okuma modelinden)
let productNames = {};         // olay listesinde ürün adını göstermek için
let movementType = "receive";
let currentProduct = null;     // açık olan ürün detayı
let lastStatus = null;         // son projeksiyon durumu
let pendingSelect = null;      // yeni kaydedilen ürünü hareket formunda seçmek için

// ------------------------------------------------------------------
// HTTP
// ------------------------------------------------------------------
async function api(method, url, body) {
  const opts = { method, headers: {} };
  if (body !== undefined) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  let res;
  try {
    res = await fetch(url, opts);
  } catch {
    const err = new Error("Sunucuya ulaşılamadı. Uygulamanın çalıştığından emin olun.");
    err.code = "network";
    throw err;
  }
  const text = await res.text();
  let data = {};
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    // JSON olmayan yanıt (ör. proxy hata sayfası): HTTP durum koduyla hata verilir.
  }
  if (!res.ok) {
    const err = new Error(data.message || `Sunucu hatası (HTTP ${res.status})`);
    err.code = data.error;
    throw err;
  }
  return data;
}

// İstek sürerken düğmeyi kilitler: çift tıklama aynı komutu iki kez göndermez.
async function withBusy(button, busyText, fn) {
  if (button.disabled) return;
  const original = button.textContent;
  button.disabled = true;
  button.textContent = busyText;
  try {
    await fn();
  } finally {
    button.disabled = false;
    button.textContent = original;
  }
}

// ------------------------------------------------------------------
// Bildirimler
// ------------------------------------------------------------------
let toastTimer;
function toast(html, kind = "ok") {
  const el = $("#toast");
  el.innerHTML = html;
  el.className = `toast ${kind}`;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (el.hidden = true), kind === "error" ? 8000 : 4500);
}
$("#toast").addEventListener("click", () => ($("#toast").hidden = true));

function commandToast(title, result) {
  const events = result.events.map((e) => `<code>${esc(e)}</code>`).join(" ");
  toast(`✔ ${esc(title)}<small>Olay deposuna yazıldı: ${events} · sürüm ${result.version}</small>`);
}

function showError(err, prefix = "") {
  let hint = "";
  if (err.code === "concurrency_conflict") {
    hint = lastStatus && lastStatus.lag > 0
      ? "Okuma modeli geride olduğu için ekrandaki sürüm eski. Önce “Yetiş” ile güncelleyin ya da eşzamanlılık kontrolünü kapatın."
      : "Siz işlem yaparken ürün başka bir yerden güncellendi. Liste yenilendi; lütfen tekrar deneyin.";
  }
  const main = hint ? `${esc(hint)}<small>${esc(err.message)}</small>` : esc(err.message);
  toast(`✖ ${esc(prefix)}${main}`, "error");
}

// ------------------------------------------------------------------
// Sorgular (okuma modeli)
// ------------------------------------------------------------------
async function loadDashboard() {
  const d = await api("GET", "/api/queries/dashboard");
  $("#st-products").textContent = num(d.product_count);
  $("#st-qty").textContent = num(d.total_quantity);
  $("#st-value").textContent = money(d.total_value);
  $("#st-low").textContent = num(d.low_stock_count);

  $("#category-rows").innerHTML = d.categories.map((c) => `
    <tr><td>${esc(c.category)}${c.low_stock_count ? ` <span class="badge warn">${c.low_stock_count} kritik</span>` : ""}</td>
    <td class="num">${num(c.product_count)}</td><td class="num">${num(c.total_quantity)}</td>
    <td class="num">${money(c.total_value)}</td></tr>`).join("")
    || `<tr><td colspan="4" class="empty">Henüz veri yok</td></tr>`;

  const filter = $("#filter-category");
  const selected = filter.value;
  filter.innerHTML = `<option value="">Tüm kategoriler</option>` + d.categories.map((c) =>
    `<option value="${esc(c.category)}"${c.category === selected ? " selected" : ""}>${esc(c.category)}</option>`).join("");
  $("#category-list").innerHTML = d.categories.map((c) => `<option value="${esc(c.category)}">`).join("");
}

function filtersActive() {
  return Boolean($("#filter-q").value.trim() || $("#filter-category").value ||
    $("#filter-low").checked || $("#filter-inactive").checked);
}

function stockBadges(p) {
  if (!p.is_active) return ' <span class="badge">Pasif</span>';
  if (p.quantity === 0) return ' <span class="badge danger">Tükendi</span>';
  if (p.is_low_stock) return ' <span class="badge warn">Kritik</span>';
  return "";
}

async function loadProducts() {
  const params = new URLSearchParams();
  const search = $("#filter-q").value.trim();
  if (search) params.set("q", search);
  if ($("#filter-category").value) params.set("category", $("#filter-category").value);
  if ($("#filter-low").checked) params.set("low_stock", "true");
  if ($("#filter-inactive").checked) params.set("include_inactive", "true");
  $("#stat-low").classList.toggle("active", $("#filter-low").checked);

  const [{ items }, all] = await Promise.all([
    api("GET", `/api/queries/products?${params}`),
    api("GET", "/api/queries/products?include_inactive=true"),
  ]);

  $("#product-rows").innerHTML = items.map((p) => `
    <tr data-id="${esc(p.product_id)}" tabindex="0" class="${!p.is_active ? "inactive" : (p.is_low_stock || p.quantity === 0) ? "low" : ""}">
      <td><code>${esc(p.sku)}</code></td>
      <td>${esc(p.name)}${stockBadges(p)}</td>
      <td>${esc(p.category)}</td>
      <td class="num"><strong>${num(p.quantity)}</strong> <small>/ min ${num(p.min_stock)}</small></td>
      <td class="num">${money(p.stock_value)}</td>
      <td class="num"><span class="version">v${p.version}</span></td>
    </tr>`).join("");

  const empty = $("#product-empty");
  empty.hidden = items.length > 0;
  empty.innerHTML = filtersActive()
    ? `Filtrelerle eşleşen ürün yok. <button type="button" class="btn btn-ghost" id="btn-clear-filters">Filtreleri temizle</button>`
    : "Henüz ürün yok. Soldaki formdan ilk ürününüzü kaydedin.";

  // Komut formundaki ürün listesi de okuma modelinden gelir (yalnızca aktif ürünler).
  productNames = Object.fromEntries(all.items.map((p) => [p.product_id, p.name]));
  selectableProducts = all.items.filter((p) => p.is_active);
  const select = $("#movement-product");
  const prev = pendingSelect || select.value;
  pendingSelect = null;
  select.innerHTML = selectableProducts.length
    ? selectableProducts.map((p) => `<option value="${esc(p.product_id)}">${p.is_low_stock ? "⚠ " : ""}${esc(p.sku)} — ${esc(p.name)} (stok ${num(p.quantity)})</option>`).join("")
    : `<option value="">Önce ürün kaydedin</option>`;
  if (selectableProducts.some((p) => p.product_id === prev)) select.value = prev;
  updateMovementInfo();
}

async function loadMovements() {
  const { items } = await api("GET", "/api/queries/movements?limit=12");
  $("#movement-list").innerHTML = renderMovements(items, true);
}

function renderMovements(items, withProduct) {
  if (!items.length) return `<li class="empty">Henüz stok hareketi yok</li>`;
  return items.map((m) => `
    <li>
      <span class="mv mv-${esc(m.movement_type.toLowerCase())}">${m.quantity > 0 ? "+" : ""}${num(m.quantity)}</span>
      <div>
        <span><strong>${esc(MOVEMENT_LABELS[m.movement_type] || m.movement_type)}</strong>${withProduct ? ` · ${esc(m.product_name)}` : ""}</span>
        <small>${esc(m.note) || "—"} · bakiye ${num(m.balance_after)} · ${timeTag(m.occurred_at)}</small>
      </div>
    </li>`).join("");
}

async function loadEvents() {
  const { items, total } = await api("GET", "/api/admin/events?limit=25");
  $("#event-total").textContent = `(${num(total)} olay)`;
  $("#event-list").innerHTML = items.map((e) => {
    const product = productNames[e.aggregate_id] || e.data.name || `${e.aggregate_id.slice(0, 8)}…`;
    return `
    <li>
      <div class="ev-head">
        <span class="ev-pos">#${e.position}</span>
        <strong>${esc(EVENT_LABELS[e.event_type] || e.event_type)}</strong>
        <code class="ev-type ev-${esc(e.event_type)}">${esc(e.event_type)}</code>
        <span class="ev-ver">v${e.version}</span>
      </div>
      <code class="ev-data">${esc(JSON.stringify(e.data))}</code>
      <small class="muted">${esc(product)} · ${timeTag(e.occurred_at)}</small>
    </li>`;
  }).join("") || `<li class="empty">Olay deposu boş. İlk komutu gönderdiğinizde olaylar burada görünür.</li>`;
}

async function loadStatus() {
  const s = await api("GET", "/api/admin/projections/status");
  lastStatus = s;
  const mode = s.mode === "sync" ? "senkron" : "manuel";
  $("#projection-pill").className = `projection-pill ${s.up_to_date ? "ok" : "lag"}`;
  $("#projection-text").textContent = s.up_to_date
    ? `Okuma modeli güncel · ${mode}`
    : `Okuma modeli ${s.lag} olay geride · ${mode}`;
  $("#projection-summary").innerHTML = s.up_to_date
    ? `✔ Okuma modeli güncel: olay deposundaki ${num(s.event_store_position)} olayın tamamı işlendi.`
    : `⏳ Okuma modeli <strong>${num(s.lag)} olay</strong> geride. Sağdaki tablolar son komutları henüz göstermiyor; <strong>Yetiş</strong> ile güncelleyin.`;
  $("#projection-summary").className = `projection-summary ${s.up_to_date ? "ok" : "lag"}`;
  $("#projection-status").textContent = JSON.stringify(s, null, 2);
  $("#btn-catchup").disabled = s.up_to_date;
  $$("#mode-switch button").forEach((b) => b.classList.toggle("active", b.dataset.mode === s.mode));
}

async function refreshAll() {
  try {
    // Ürünler önce yüklenir: olay listesi ürün adlarını buradan alır.
    await loadProducts();
    await Promise.all([loadDashboard(), loadMovements(), loadEvents(), loadStatus()]);
  } catch (err) {
    showError(err, "Veriler yüklenemedi: ");
  }
}

// ------------------------------------------------------------------
// Komutlar (yazma modeli)
// ------------------------------------------------------------------
$("#form-register").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const form = ev.target;
  const f = new FormData(form);
  const name = String(f.get("name")).trim();
  await withBusy($("#register-submit"), "Kaydediliyor…", async () => {
    try {
      const result = await api("POST", "/api/commands/products", {
        sku: String(f.get("sku")).trim(),
        name,
        category: String(f.get("category")).trim(),
        unit_price: toNumber(f.get("unit_price")),
        min_stock: toNumber(f.get("min_stock")),
        initial_quantity: toNumber(f.get("initial_quantity")),
      });
      commandToast(`“${name}” kaydedildi`, result);
      form.reset();
      pendingSelect = result.product_id;   // yeni ürün hareket formunda seçili gelsin
      await refreshAll();
      form.sku.focus();
    } catch (err) {
      showError(err);
    }
  });
});

function selectedProduct() {
  return selectableProducts.find((p) => p.product_id === $("#movement-product").value);
}

function setMovementType(type) {
  movementType = type;
  const cfg = MOVEMENTS[type];
  const form = $("#form-movement");
  $$("#movement-type button").forEach((b) => b.classList.toggle("active", b.dataset.type === type));
  $("#movement-cmd").textContent = cfg.command;
  $("#qty-label span").textContent = cfg.qtyLabel;
  $("#note-label span").textContent = cfg.noteLabel;
  form.note.placeholder = cfg.placeholder;
  form.note.required = type === "adjust";
  form.quantity.min = type === "adjust" ? "0" : "1";
  const button = $("#movement-submit");
  if (!button.disabled) button.textContent = cfg.button;
  button.dataset.kind = type;
  updateMovementInfo();
}

// Seçili ürünün okuma modelindeki stoğunu ve işlemin sonucunu önceden gösterir.
// Stoktan fazla çıkış tarayıcıda engellenmez: iş kuralını sunucu (Product) uygular.
function updateMovementInfo() {
  const p = selectedProduct();
  const info = $("#movement-info");
  const hint = $("#movement-hint");
  hint.className = "hint";
  if (!p) {
    info.hidden = true;
    hint.textContent = "";
    return;
  }
  info.hidden = false;
  info.innerHTML = `Mevcut stok: <strong>${num(p.quantity)}</strong> adet · kritik seviye ${num(p.min_stock)}` +
    ` · okunan sürüm <span class="version">v${p.version}</span>${stockBadges(p)}`;

  const raw = $("#form-movement").quantity.value;
  const qty = Number(raw);
  const valid = raw !== "" && Number.isInteger(qty) && qty >= 0;
  let text = "";
  if (movementType === "issue") {
    if (valid && qty > p.quantity) {
      text = `Stokta yalnızca ${num(p.quantity)} adet var; bu çıkış iş kuralı gereği reddedilecek.`;
      hint.classList.add("warn");
    } else if (valid && qty > 0) {
      text = `İşlem sonrası stok: ${num(p.quantity - qty)} adet`;
    } else {
      text = `En fazla ${num(p.quantity)} adet çıkış yapılabilir.`;
    }
  } else if (movementType === "receive") {
    if (valid && qty > 0) text = `İşlem sonrası stok: ${num(p.quantity + qty)} adet`;
  } else if (valid) {
    const diff = qty - p.quantity;
    if (diff === 0) {
      text = "Sayılan miktar mevcut stokla aynı; düzeltme gerekmiyor.";
      hint.classList.add("warn");
    } else {
      text = `Fark: ${diff > 0 ? "+" : ""}${num(diff)} adet (${num(p.quantity)} → ${num(qty)})`;
    }
  }
  hint.textContent = text;
}

$$("#movement-type button").forEach((btn) =>
  btn.addEventListener("click", () => setMovementType(btn.dataset.type)));
$("#movement-product").addEventListener("change", updateMovementInfo);
$("#form-movement").quantity.addEventListener("input", updateMovementInfo);

$("#form-movement").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const form = ev.target;
  const product = selectedProduct();
  if (!product) return toast("✖ Önce bir ürün seçin", "error");

  const type = movementType;
  const qty = Number(form.quantity.value);
  const note = form.note.value.trim();
  const expected_version = form.use_version.checked ? product.version : null;
  const body = type === "adjust"
    ? { counted_quantity: qty, reason: note, expected_version }
    : { quantity: qty, reference: note, expected_version };

  await withBusy($("#movement-submit"), "Gönderiliyor…", async () => {
    try {
      const result = await api("POST", `/api/commands/products/${encodeURIComponent(product.product_id)}/${type}`, body);
      commandToast(`${MOVEMENTS[type].done}: ${product.name}`, result);
      form.quantity.value = "";
      form.note.value = "";
      await refreshAll();
    } catch (err) {
      showError(err);
      if (err.code === "concurrency_conflict") await refreshAll();
    }
  });
  setMovementType(movementType);
});

// ------------------------------------------------------------------
// Ürün detayı
// ------------------------------------------------------------------
$("#product-rows").addEventListener("click", (ev) => {
  const row = ev.target.closest("tr[data-id]");
  if (row) openProduct(row.dataset.id);
});
$("#product-rows").addEventListener("keydown", (ev) => {
  const row = ev.target.closest("tr[data-id]");
  if (row && (ev.key === "Enter" || ev.key === " ")) {
    ev.preventDefault();
    openProduct(row.dataset.id);
  }
});

async function openProduct(id) {
  try {
    const [p, mv] = await Promise.all([
      api("GET", `/api/queries/products/${encodeURIComponent(id)}`),
      api("GET", `/api/queries/products/${encodeURIComponent(id)}/movements`),
    ]);
    currentProduct = p;
    $("#dlg-title").textContent = `${p.sku} — ${p.name}`;
    $("#dlg-details").innerHTML = [
      ["Kategori", esc(p.category)],
      ["Stok", `${num(p.quantity)} adet${stockBadges(p)}`],
      ["Kritik seviye", num(p.min_stock)],
      ["Birim fiyat", money(p.unit_price)],
      ["Stok değeri", money(p.stock_value)],
      ["Durum", p.is_active ? "Aktif" : "Pasif"],
      ["Sürüm", `v${p.version}`],
      ["Son güncelleme", `${esc(fullTime(p.updated_at))} <small>(${esc(ago(p.updated_at))})</small>`],
    ].map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join("");
    $("#dlg-movements").innerHTML = renderMovements(mv.items, false);

    const canDeactivate = p.is_active && p.quantity === 0;
    $("#dlg-quick").hidden = !p.is_active;
    $("#dlg-deactivate").hidden = !p.is_active;
    $("#dlg-deactivate").disabled = !canDeactivate;
    $("#dlg-deactivate-note").hidden = !p.is_active || canDeactivate;
    $("#product-dialog").showModal();
  } catch (err) {
    showError(err);
  }
}

const dialog = $("#product-dialog");
$("#dlg-close").addEventListener("click", () => dialog.close());
// Pencere dışına (karartılmış alana) tıklayınca kapat.
dialog.addEventListener("click", (ev) => {
  if (ev.target !== dialog) return;
  const r = dialog.getBoundingClientRect();
  const inside = ev.clientX >= r.left && ev.clientX <= r.right && ev.clientY >= r.top && ev.clientY <= r.bottom;
  if (!inside) dialog.close();
});

// Detaydan hızlı işlem: ürünü ve hareket türünü seçip forma götürür.
$$("#dlg-quick button").forEach((btn) => btn.addEventListener("click", () => {
  if (!currentProduct) return;
  dialog.close();
  const select = $("#movement-product");
  if (selectableProducts.some((p) => p.product_id === currentProduct.product_id)) {
    select.value = currentProduct.product_id;
  }
  setMovementType(btn.dataset.quick);
  const form = $("#form-movement");
  form.scrollIntoView({ behavior: "smooth", block: "center" });
  form.quantity.focus({ preventScroll: true });
}));

$("#dlg-deactivate").addEventListener("click", async (ev) => {
  if (!currentProduct) return;
  if (!confirm(`“${currentProduct.name}” pasifleştirilsin mi?\nPasif ürüne bir daha stok hareketi yapılamaz.`)) return;
  await withBusy(ev.currentTarget, "Pasifleştiriliyor…", async () => {
    try {
      const result = await api("POST",
        `/api/commands/products/${encodeURIComponent(currentProduct.product_id)}/deactivate`,
        { expected_version: currentProduct.version });
      dialog.close();
      commandToast(`“${currentProduct.name}” pasifleştirildi`, result);
      await refreshAll();
    } catch (err) {
      showError(err);
    }
  });
});

// ------------------------------------------------------------------
// Projeksiyon yönetimi
// ------------------------------------------------------------------
$$("#mode-switch button").forEach((btn) =>
  btn.addEventListener("click", async () => {
    if (lastStatus && lastStatus.mode === btn.dataset.mode) return;
    try {
      await api("POST", "/api/admin/projections/mode", { mode: btn.dataset.mode });
      toast(btn.dataset.mode === "sync"
        ? "Senkron mod: okuma modeli her komuttan sonra güncellenir"
        : "Manuel mod: komutlar yazılır, okuma modeli “Yetiş” denene kadar geride kalır");
      await refreshAll();
    } catch (err) {
      showError(err);
    }
  }));

$("#btn-catchup").addEventListener("click", async (ev) => {
  const button = ev.currentTarget;
  await withBusy(button, "İşleniyor…", async () => {
    try {
      const r = await api("POST", "/api/admin/projections/catch-up");
      toast(`✔ Okuma modeli güncellendi: ${r.processed} olay işlendi`);
      await refreshAll();
    } catch (err) {
      showError(err);
    }
  });
  // withBusy düğmeyi yeniden açar; güncel durumdaysa tekrar kilitle.
  button.disabled = Boolean(lastStatus && lastStatus.up_to_date);
});

$("#btn-rebuild").addEventListener("click", (ev) => {
  if (!confirm("Okuma veritabanı silinip olay deposundaki tüm olaylardan baştan üretilecek.\n" +
               "Olay deposu (yazma tarafı) etkilenmez. Devam edilsin mi?")) return;
  return withBusy(ev.currentTarget, "Oluşturuluyor…", async () => {
    try {
      const r = await api("POST", "/api/admin/projections/rebuild");
      toast(`✔ Okuma modeli silindi ve ${r.processed} olaydan baştan üretildi`);
      await refreshAll();
    } catch (err) {
      showError(err);
    }
  });
});

$("#btn-refresh-events").addEventListener("click", refreshAll);

// ------------------------------------------------------------------
// Filtreler
// ------------------------------------------------------------------
const reloadProducts = () => loadProducts().catch((err) => showError(err, "Ürünler yüklenemedi: "));

let searchTimer;
$("#filter-q").addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(reloadProducts, 250);
});
$("#filter-q").addEventListener("keydown", (ev) => {
  if (ev.key === "Escape") {
    ev.target.value = "";
    reloadProducts();
  }
});
["#filter-category", "#filter-low", "#filter-inactive"].forEach((s) =>
  $(s).addEventListener("change", reloadProducts));

// "Kritik Stok" kartına tıklamak kritik filtresini açıp kapatır.
function toggleLowFilter() {
  $("#filter-low").checked = !$("#filter-low").checked;
  reloadProducts();
}
$("#stat-low").addEventListener("click", toggleLowFilter);
$("#stat-low").addEventListener("keydown", (ev) => {
  if (ev.key === "Enter" || ev.key === " ") {
    ev.preventDefault();
    toggleLowFilter();
  }
});

$("#product-empty").addEventListener("click", (ev) => {
  if (ev.target.id !== "btn-clear-filters") return;
  $("#filter-q").value = "";
  $("#filter-category").value = "";
  $("#filter-low").checked = false;
  $("#filter-inactive").checked = false;
  reloadProducts();
});

setMovementType(movementType);
refreshAll();
