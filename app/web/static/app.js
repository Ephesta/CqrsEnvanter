// CQRS Envanter — istemci tarafı
// Komutlar /api/commands/* (POST), sorgular /api/queries/* (GET) uç noktalarına gider.

const $ = (sel) => document.querySelector(sel);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const money = (n) => "₺" + Number(n || 0).toLocaleString("tr-TR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const num = (n) => Number(n || 0).toLocaleString("tr-TR");
const time = (iso) => iso ? new Date(iso).toLocaleString("tr-TR", { dateStyle: "short", timeStyle: "medium" }) : "";

const EVENT_LABELS = {
  ProductRegistered: "Ürün kaydedildi",
  StockReceived: "Stok girişi",
  StockIssued: "Stok çıkışı",
  StockAdjusted: "Sayım düzeltmesi",
  ProductDeactivated: "Ürün pasifleştirildi",
};
const MOVEMENT_LABELS = { IN: "Giriş", OUT: "Çıkış", ADJUST: "Düzeltme" };
const COMMANDS = { receive: "ReceiveStock", issue: "IssueStock", adjust: "AdjustStock" };

let selectableProducts = [];
let movementType = "receive";
let currentProduct = null;

// ------------------------------------------------------------------
// HTTP
// ------------------------------------------------------------------
async function api(method, url, body) {
  const opts = { method, headers: {} };
  if (body !== undefined) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const res = await fetch(url, opts);
  const text = await res.text();
  let data = {};
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    // JSON olmayan yanıt (ör. proxy hata sayfası): HTTP durum koduyla hata verilir.
  }
  if (!res.ok) {
    const err = new Error(data.message || `HTTP ${res.status}`);
    err.code = data.error;
    throw err;
  }
  return data;
}

let toastTimer;
function toast(message, kind = "ok") {
  const el = $("#toast");
  el.innerHTML = message;
  el.className = `toast ${kind}`;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (el.hidden = true), 4500);
}

function commandToast(result) {
  const events = result.events.map((e) => `<code>${esc(e)}</code>`).join(" ");
  toast(`✔ Komut kabul edildi → ${events} · sürüm ${result.version}`);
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
  filter.innerHTML = `<option value="">Tüm kategoriler</option>` +
    d.categories.map((c) => `<option ${c.category === selected ? "selected" : ""}>${esc(c.category)}</option>`).join("");
  $("#category-list").innerHTML = d.categories.map((c) => `<option value="${esc(c.category)}">`).join("");
}

async function loadProducts() {
  const params = new URLSearchParams();
  const search = $("#filter-q").value.trim();
  if (search) params.set("q", search);
  if ($("#filter-category").value) params.set("category", $("#filter-category").value);
  if ($("#filter-low").checked) params.set("low_stock", "true");
  if ($("#filter-inactive").checked) params.set("include_inactive", "true");

  const { items } = await api("GET", `/api/queries/products?${params}`);
  $("#product-rows").innerHTML = items.map((p) => `
    <tr data-id="${esc(p.product_id)}" class="${p.is_active ? "" : "inactive"}">
      <td><code>${esc(p.sku)}</code></td>
      <td>${esc(p.name)}${!p.is_active ? ' <span class="badge">pasif</span>' : ""}${p.is_low_stock ? ' <span class="badge warn">kritik</span>' : ""}</td>
      <td>${esc(p.category)}</td>
      <td class="num"><strong>${num(p.quantity)}</strong> <small>/ min ${num(p.min_stock)}</small></td>
      <td class="num">${money(p.stock_value)}</td>
      <td class="num"><span class="version">v${p.version}</span></td>
    </tr>`).join("");
  $("#product-empty").hidden = items.length > 0;

  // Komut formundaki ürün listesi de okuma modelinden gelir.
  const all = await api("GET", "/api/queries/products");
  selectableProducts = all.items;
  const select = $("#movement-product");
  const prev = select.value;
  select.innerHTML = selectableProducts.length
    ? selectableProducts.map((p) => `<option value="${esc(p.product_id)}">${esc(p.sku)} — ${esc(p.name)} (stok ${p.quantity}, v${p.version})</option>`).join("")
    : `<option value="">Önce ürün kaydedin</option>`;
  if (selectableProducts.some((p) => p.product_id === prev)) select.value = prev;
}

async function loadMovements() {
  const { items } = await api("GET", "/api/queries/movements?limit=12");
  $("#movement-list").innerHTML = renderMovements(items, true);
}

function renderMovements(items, withProduct) {
  if (!items.length) return `<li class="empty">Hareket yok</li>`;
  return items.map((m) => `
    <li>
      <span class="mv mv-${m.movement_type.toLowerCase()}">${m.quantity > 0 ? "+" : ""}${m.quantity}</span>
      <div>
        <span><strong>${MOVEMENT_LABELS[m.movement_type] || esc(m.movement_type)}</strong>${withProduct ? ` · ${esc(m.product_name)}` : ""}</span>
        <small>${esc(m.note) || "—"} · bakiye ${num(m.balance_after)} · ${time(m.occurred_at)}</small>
      </div>
    </li>`).join("");
}

async function loadEvents() {
  const { items, total } = await api("GET", "/api/admin/events?limit=25");
  $("#event-total").textContent = `(${total} olay)`;
  $("#event-list").innerHTML = items.map((e) => `
    <li>
      <div class="ev-head">
        <span class="ev-pos">#${e.position}</span>
        <span class="ev-type ev-${esc(e.event_type)}">${esc(e.event_type)}</span>
        <span class="muted">${EVENT_LABELS[e.event_type] || ""}</span>
        <span class="ev-ver">v${e.version}</span>
      </div>
      <code class="ev-data">${esc(JSON.stringify(e.data))}</code>
      <small class="muted">ürün ${esc(e.aggregate_id.slice(0, 8))}… · ${time(e.occurred_at)}</small>
    </li>`).join("") || `<li class="empty">Olay deposu boş</li>`;
}

async function loadStatus() {
  const s = await api("GET", "/api/admin/projections/status");
  const pill = $("#projection-pill");
  pill.className = `projection-pill ${s.up_to_date ? "ok" : "lag"}`;
  $("#projection-text").textContent = s.up_to_date
    ? `Okuma modeli güncel · ${s.mode === "sync" ? "senkron" : "manuel"}`
    : `Okuma modeli ${s.lag} olay geride · ${s.mode === "sync" ? "senkron" : "manuel"}`;
  $("#projection-status").textContent = JSON.stringify(s, null, 2);
  document.querySelectorAll("#mode-switch button").forEach((b) =>
    b.classList.toggle("active", b.dataset.mode === s.mode));
}

async function refreshAll() {
  try {
    await Promise.all([loadDashboard(), loadProducts(), loadMovements(), loadEvents(), loadStatus()]);
  } catch (err) {
    toast(`Veriler yüklenemedi: ${esc(err.message)}`, "error");
  }
}

// ------------------------------------------------------------------
// Komutlar (yazma modeli)
// ------------------------------------------------------------------
$("#form-register").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const f = new FormData(ev.target);
  try {
    const result = await api("POST", "/api/commands/products", {
      sku: f.get("sku"),
      name: f.get("name"),
      category: f.get("category"),
      unit_price: Number(f.get("unit_price") || 0),
      min_stock: parseInt(f.get("min_stock") || "0", 10),
      initial_quantity: parseInt(f.get("initial_quantity") || "0", 10),
    });
    commandToast(result);
    ev.target.reset();
    await refreshAll();
  } catch (err) {
    toast(`✖ ${esc(err.message)}`, "error");
  }
});

document.querySelectorAll("#movement-type button").forEach((btn) =>
  btn.addEventListener("click", () => {
    movementType = btn.dataset.type;
    document.querySelectorAll("#movement-type button").forEach((b) => b.classList.toggle("active", b === btn));
    $("#movement-cmd").textContent = COMMANDS[movementType];
    const adjust = movementType === "adjust";
    $("#qty-label span").textContent = adjust ? "Sayılan Miktar" : "Miktar";
    $("#note-label span").textContent = adjust ? "Açıklama (zorunlu)" : "Referans / Not";
  }));

$("#form-movement").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const f = new FormData(ev.target);
  const product_id = f.get("product_id");
  if (!product_id) return toast("Önce bir ürün seçin", "error");

  const product = selectableProducts.find((p) => p.product_id === product_id);
  const expected_version = f.get("use_version") && product ? product.version : null;
  const qty = parseInt(f.get("quantity") || "0", 10);
  const note = f.get("note");

  const body = movementType === "adjust"
    ? { counted_quantity: qty, reason: note, expected_version }
    : { quantity: qty, reference: note, expected_version };

  try {
    const result = await api("POST", `/api/commands/products/${encodeURIComponent(product_id)}/${movementType}`, body);
    commandToast(result);
    ev.target.quantity.value = "";
    ev.target.note.value = "";
    await refreshAll();
  } catch (err) {
    toast(`✖ ${esc(err.message)}`, "error");
    if (err.code === "concurrency_conflict") await refreshAll();
  }
});

// ------------------------------------------------------------------
// Ürün detayı
// ------------------------------------------------------------------
$("#product-rows").addEventListener("click", (ev) => {
  const row = ev.target.closest("tr[data-id]");
  if (row) openProduct(row.dataset.id);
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
      ["Stok", `${num(p.quantity)} adet`],
      ["Kritik seviye", num(p.min_stock)],
      ["Birim fiyat", money(p.unit_price)],
      ["Stok değeri", money(p.stock_value)],
      ["Durum", p.is_active ? "Aktif" : "Pasif"],
      ["Sürüm", `v${p.version}`],
      ["Son güncelleme", time(p.updated_at)],
    ].map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join("");
    $("#dlg-movements").innerHTML = renderMovements(mv.items, false);
    $("#dlg-deactivate").hidden = !p.is_active;
    $("#product-dialog").showModal();
  } catch (err) {
    toast(`✖ ${esc(err.message)}`, "error");
  }
}

$("#dlg-close").addEventListener("click", () => $("#product-dialog").close());
$("#dlg-deactivate").addEventListener("click", async () => {
  if (!currentProduct) return;
  try {
    const result = await api("POST",
      `/api/commands/products/${encodeURIComponent(currentProduct.product_id)}/deactivate`,
      { expected_version: currentProduct.version });
    $("#product-dialog").close();
    commandToast(result);
    await refreshAll();
  } catch (err) {
    toast(`✖ ${esc(err.message)}`, "error");
  }
});

// ------------------------------------------------------------------
// Projeksiyon yönetimi
// ------------------------------------------------------------------
document.querySelectorAll("#mode-switch button").forEach((btn) =>
  btn.addEventListener("click", async () => {
    try {
      await api("POST", "/api/admin/projections/mode", { mode: btn.dataset.mode });
      toast(btn.dataset.mode === "sync"
        ? "Senkron mod: okuma modeli her komuttan sonra güncellenir"
        : "Manuel mod: komutlar yazılır, okuma modeli “Yetiş” denene kadar geride kalır");
      await refreshAll();
    } catch (err) {
      toast(`✖ ${esc(err.message)}`, "error");
    }
  }));

$("#btn-catchup").addEventListener("click", async () => {
  try {
    const r = await api("POST", "/api/admin/projections/catch-up");
    toast(`Projeksiyon ${r.processed} olay işledi`);
    await refreshAll();
  } catch (err) {
    toast(`✖ ${esc(err.message)}`, "error");
  }
});

$("#btn-rebuild").addEventListener("click", async () => {
  try {
    const r = await api("POST", "/api/admin/projections/rebuild");
    toast(`Okuma modeli silindi ve ${r.processed} olaydan baştan üretildi`);
    await refreshAll();
  } catch (err) {
    toast(`✖ ${esc(err.message)}`, "error");
  }
});

$("#btn-refresh-events").addEventListener("click", refreshAll);

let searchTimer;
$("#filter-q").addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(loadProducts, 250);
});
["#filter-category", "#filter-low", "#filter-inactive"].forEach((s) =>
  $(s).addEventListener("change", loadProducts));

refreshAll();
