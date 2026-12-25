/* Is This Price Fair? The app for iPhone, Android and any browser.
 * The bill photo is read on the phone and never uploaded: only the text lines go to the price server. */
"use strict";

const COMMA_DECIMAL = new Set(["EUR", "BRL", "IDR", "VND", "TRY", "ARS", "COP", "CLP", "DKK", "NOK", "SEK", "PLN", "CZK", "RON", "HUF", "UAH", "RUB"]);
const VERDICT = { // colour, words, icon, place on the dial (0 = cheap end, 1 = expensive end)
  fair: ["--lime", "verdict_fair", "check", .3], slightly_high: ["--orange", "verdict_slightly_high", "arrow_upward", .56],
  high: ["--high", "verdict_high", "keyboard_double_arrow_up", .74], very_high: ["--coral", "verdict_very_high", "keyboard_double_arrow_up", .93],
  too_cheap: ["--sky", "verdict_too_cheap", "south", .07], unknown: ["--sky", "verdict_unknown", "help", .5],
  pick: ["--orange", "verdict_pick", "help", .5],
};
const ORDER = ["very_high", "high", "slightly_high", "fair", "too_cheap", "pick", "unknown"];
// A line waiting for the person's answer ("bike or car?") shows "Which one?".
const shown = (l) => (l.verdict === "unknown" && l.reason === "ambiguous" ? "pick" : l.verdict);

const $ = (s) => document.querySelector(s);
const view = $("#view");
const store = {
  get(k, d) { try { const v = localStorage.getItem("pf_" + k); return v === null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem("pf_" + k, JSON.stringify(v)); } catch { /* private mode or full: keep going */ } },
};

let T = {}, EN = {}, LANGS = [], CONFIG = {};
// Before a place is picked: the phone's country, from its clock and language settings (no location needed).
// The time zone comes first because many phones in India are set to "English (United States)".
const ZONE_COUNTRY = {
  "Asia/Kolkata": "IN", "Asia/Calcutta": "IN", "Asia/Karachi": "PK", "Asia/Dhaka": "BD", "Asia/Kathmandu": "NP",
  "Asia/Katmandu": "NP", "Asia/Colombo": "LK", "Asia/Thimphu": "BT", "Indian/Maldives": "MV", "Asia/Dubai": "AE",
  "Asia/Riyadh": "SA", "Asia/Qatar": "QA", "Asia/Kuwait": "KW", "Asia/Muscat": "OM", "Asia/Bahrain": "BH",
  "Asia/Jakarta": "ID", "Asia/Makassar": "ID", "Asia/Kuala_Lumpur": "MY", "Asia/Singapore": "SG", "Asia/Manila": "PH",
  "Asia/Bangkok": "TH", "Asia/Ho_Chi_Minh": "VN", "Asia/Shanghai": "CN", "Asia/Tokyo": "JP", "Asia/Seoul": "KR",
  "Africa/Nairobi": "KE", "Africa/Lagos": "NG", "Africa/Accra": "GH", "Africa/Dar_es_Salaam": "TZ",
  "Africa/Kampala": "UG", "Africa/Johannesburg": "ZA", "Africa/Cairo": "EG", "Africa/Casablanca": "MA",
  "Europe/London": "GB", "Europe/Paris": "FR", "Europe/Berlin": "DE", "Europe/Madrid": "ES", "Europe/Lisbon": "PT",
  "Europe/Rome": "IT", "America/Sao_Paulo": "BR", "America/Mexico_City": "MX", "America/Bogota": "CO",
  "America/Lima": "PE", "America/Argentina/Buenos_Aires": "AR", "Australia/Sydney": "AU", "Pacific/Auckland": "NZ",
};
function devicePlace() {
  let cc = "IN";
  try { cc = new Intl.Locale(navigator.language || "en-IN").maximize().region || "IN"; } catch { /* keep India */ }
  try { cc = ZONE_COUNTRY[Intl.DateTimeFormat().resolvedOptions().timeZone] || cc; } catch { /* keep the language's country */ }
  let name = cc;
  try { name = new Intl.DisplayNames([navigator.language || "en"], { type: "region" }).of(cc) || cc; } catch { /* code only */ }
  return { id: `geo:country:${cc}`, name, label: "", currency: null, cc };
}
const savedPlace = store.get("place", null);
const S = {
  lang: store.get("lang", null), place: savedPlace || devicePlace(), currency: store.get("currency", null) || savedPlace?.currency || "INR",
  billLang: store.get("billLang", null), contribute: store.get("contribute", false), theme: null, draft: [],
};
let screen = { name: "start" };

// ---------------------------------------------------------------- helpers
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
function t(key, ...args) {
  let s = T[key] ?? EN[key] ?? key;
  args.forEach((a, i) => { s = s.split(`%${i + 1}$s`).join(a); });
  return s;
}
const icon = (name, cls = "") => `<span class="i ${cls}" style="--i:url(icons/${name}.svg)"></span>`;
function money(minor, cur) {
  const major = minor / 100, digits = Math.abs(major) >= 100 || major % 1 === 0 ? 0 : 2;
  try { return new Intl.NumberFormat(S.lang || "en", { style: "currency", currency: cur, currencyDisplay: "narrowSymbol", minimumFractionDigits: digits, maximumFractionDigits: digits }).format(major); }
  catch { return `${cur} ${major.toFixed(digits)}`; }
}
const V = (v) => VERDICT[v] || VERDICT.unknown;
const vc = (v) => `var(${V(v)[0]})`;
const vpill = (v) => `<span class="vpill" style="--vc:${vc(v)}"><span class="c">${icon(V(v)[2])}</span>${esc(t(V(v)[1]))}</span>`;
const say = (text) => { $("#say").textContent = text; };
function deviceId() {
  let id = store.get("device", null);
  if (!id) { id = crypto.randomUUID ? crypto.randomUUID() : String(Math.random()).slice(2); store.set("device", id); }
  return id;
}

async function api(path, body, seconds = 90) { // the free server can take a minute to wake
  if (!CONFIG.api) throw Object.assign(new Error("no server"), { network: true });
  const ctrl = new AbortController(), timer = setTimeout(() => ctrl.abort(), seconds * 1000);
  try {
    const res = await fetch(CONFIG.api.replace(/\/$/, "") + path, {
      method: body ? "POST" : "GET", signal: ctrl.signal,
      headers: body ? { "Content-Type": "application/json", Accept: "application/json" } : { Accept: "application/json" },
      body: body ? JSON.stringify(body) : undefined,
    });
    const text = await res.text();
    if (!res.ok) {
      let d; try { d = JSON.parse(text).detail; } catch { d = null; }
      throw Object.assign(new Error(typeof d === "string" ? d : `${res.status}`), { server: true });
    }
    return JSON.parse(text);
  } catch (e) {
    if (e.server) throw e;
    throw Object.assign(new Error(e.message), { network: true });
  } finally { clearTimeout(timer); }
}

// ---------------------------------------------------------------- the Android app around this page
const native = window.PriceFairNative || null;
let nativeThumb = "";
if (native) native.onmessage = (e) => {
  let m; try { m = JSON.parse(e.data); } catch { return; }
  if (m.type !== "photo" || m.state === "cancelled") return;
  if (m.state === "rows" || m.state === "error") {
    if (screen.name !== "working") return; // the person went back while the phone was reading
    return m.state === "rows" ? gotRows(Reader.tidy(m.rows || []), nativeThumb) : photoFailed(m);
  }
  nativeThumb = m.thumb || nativeThumb;
  go({ name: "working", kind: m.state, thumb: nativeThumb, langName: billLangName() });
};
const tell = (msg) => native.postMessage(JSON.stringify(msg));
window.pfBack = () => { // the phone's Back button: true when the app used it
  if ($("#sheet").open) { $("#sheet").close(); return true; }
  if (["home", "welcome", "start"].includes(screen.name)) return false;
  go({ name: "home" }); return true;
};

// ---------------------------------------------------------------- language
async function loadLang(code) {
  const pick = LANGS.find((l) => l.code === code) || LANGS[0];
  T = await (await fetch(`i18n/${pick.code}.json`)).json();
  S.lang = pick.code;
  document.documentElement.lang = pick.code;
  document.documentElement.dir = pick.rtl ? "rtl" : "ltr";
  $("#langName").textContent = pick.name;
  document.querySelectorAll("[data-t]").forEach((el) => { el.textContent = t(el.dataset.t); });
  document.title = t("app_name");
}

function sheet(title, items, onPick) {
  const d = $("#sheet");
  d.innerHTML = `<h3>${esc(title)}<button class="round" aria-label="${esc(t("close"))}">${icon("close")}</button></h3>
    <div class="opts">${items.map((it, i) => `<button class="opt ${it.on ? "on" : ""}" data-i="${i}">${esc(it.label)}</button>`).join("")}</div>`;
  d.querySelector(".round").onclick = () => d.close();
  d.querySelectorAll(".opt").forEach((b) => { b.onclick = () => { d.close(); onPick(items[+b.dataset.i]); }; });
  d.showModal();
}
$("#sheet").addEventListener("click", (e) => { if (e.target === $("#sheet")) $("#sheet").close(); });

$("#langBtn").onclick = () => sheet(t("app_language"), LANGS.map((l) => ({ label: l.name, code: l.code, on: l.code === S.lang })),
  async (it) => { store.set("lang", it.code); await loadLang(it.code); if (!store.get("billLang", null)) S.billLang = it.code; render(); });
$("#back").onclick = () => go({ name: "home" });
addEventListener("scroll", () => document.body.classList.toggle("down", scrollY > 90), { passive: true });

// ---------------------------------------------------------------- where are you?
// Any country, state, district, city, town or village (OpenStreetMap, searched through our server).
function pickPlace(p) {
  S.place = p; store.set("place", p);
  if (p.currency) { S.currency = p.currency; store.set("currency", p.currency); }
  $("#sheet").close();
  if (screen.name === "home") homeView();
}

function placeSheet() {
  const d = $("#sheet");
  let found = [S.place], timer = null, asked = 0;
  d.innerHTML = `<h3>${esc(t("where_are_you"))}<button class="round" aria-label="${esc(t("close"))}">${icon("close")}</button></h3>
    <input class="field" id="placeQ" type="search" autocomplete="off" aria-label="${esc(t("place_search_hint"))}" placeholder="${esc(t("place_search_hint"))}">
    <button class="btn ghost small" id="here">${icon("location_on")}<span>${esc(t("use_my_location"))}</span></button>
    <div class="muted" id="placeMsg" role="status" hidden></div>
    <div class="opts places" id="placeList"></div>
    <small class="muted">${esc(t("places_credit"))}</small>`;
  const list = $("#placeList"), msg = $("#placeMsg");
  const note = (key) => { msg.hidden = !key; msg.textContent = key ? t(key) : ""; };
  const draw = () => {
    list.innerHTML = found.map((p, i) => `<button class="opt place ${p.id === S.place.id ? "on" : ""}" data-i="${i}">
      ${esc(p.name)}${p.label ? `<span>${esc(p.label)}</span>` : ""}</button>`).join("");
    list.querySelectorAll(".opt").forEach((b) => { b.onclick = () => pickPlace(found[+b.dataset.i]); });
  };
  draw();
  d.querySelector(".round").onclick = () => d.close();
  $("#placeQ").oninput = (e) => {
    clearTimeout(timer);
    const q = e.target.value.trim();
    note(null);
    if (q.length < 2) { asked++; found = [S.place]; draw(); return; }
    timer = setTimeout(async () => {
      const mine = ++asked;
      msg.hidden = false; msg.textContent = "…";
      try {
        const res = await api(`/v1/places?q=${encodeURIComponent(q)}&lang=${encodeURIComponent(S.lang || "en")}`);
        if (mine !== asked) return; // a newer search is on its way
        found = res; draw(); note(res.length ? null : "place_none");
      } catch { if (mine === asked) note("place_unavailable"); }
    }, 400);
  };
  $("#here").onclick = () => {
    if (!navigator.geolocation) return note("location_denied");
    note("finding_location");
    navigator.geolocation.getCurrentPosition(async (pos) => {
      // Rounded to about 1 km before it leaves the phone: enough to find the town, not the house.
      const lat = pos.coords.latitude.toFixed(2), lon = pos.coords.longitude.toFixed(2);
      try { pickPlace(await api(`/v1/places/near?lat=${lat}&lon=${lon}`)); } catch { note("place_unavailable"); }
    }, () => note("location_denied"), { enableHighAccuracy: false, timeout: 15000, maximumAge: 1800000 });
  };
  d.showModal();
}

// ---------------------------------------------------------------- screens
const SCREENS = { welcome, home: homeView, review, working, result, failed };
let leave = null; // stops the timers of the screen being left

function go(next) { // content slides in on a new screen, not when the same screen is drawn again
  view.classList.remove("enter"); screen = next; render(); scrollTo(0, 0);
  void view.offsetWidth; view.classList.add("enter");
}
function render() {
  view.classList.remove("enter");
  if (leave) { leave(); leave = null; }
  const start = screen.name === "home" || screen.name === "welcome";
  document.body.dataset.screen = screen.name;
  $("#back").hidden = start;
  $("#logo").hidden = !start;
  (SCREENS[screen.name] || homeView)(screen);
}
const themeName = (id) => t("theme_" + (THEMES[id] ? id : "any"));

const PAGES = [["food", "onb1_title", "onb1_body"], ["bike", "onb2_title", "onb2_body"], ["jewellery", "onb3_title", "onb3_body"]];
function welcome(s) {
  const page = s.page || 0, p = PAGES[page], last = page === PAGES.length - 1;
  Scene.set(p[0]);
  view.innerHTML = `<section class="welcome">
    <div class="dots" aria-hidden="true">${PAGES.map((_, i) => `<i class="${i === page ? "on" : ""}"></i>`).join("")}</div>
    <h2>${esc(t(p[1]))}</h2><p>${esc(t(p[2]))}</p>
    <button class="btn" id="next">${esc(t(last ? "onb_start" : "onb_next"))}</button>
    ${last ? "" : `<button class="btn ghost" id="skip">${esc(t("onb_skip"))}</button>`}</section>`;
  const done = () => { store.set("onboarded", true); go({ name: "home" }); };
  $("#next").onclick = () => (last ? done() : go({ name: "welcome", page: page + 1 }));
  if (!last) $("#skip").onclick = done;
}

function photoButtons() {
  if (native) return `<button class="btn" id="cam">${icon("photo_camera")}${esc(t("take_photo"))}</button>
    <div class="two"><button class="btn ghost small" id="gal">${icon("photo_library")}${esc(t("gallery"))}</button>
    <button class="btn ghost small" id="type">${icon("edit")}${esc(t("type_it"))}</button></div>`;
  return `<label class="btn">${icon("photo_camera")}${esc(t("take_photo"))}<input type="file" accept="image/*" capture="environment" id="cam" aria-label="${esc(t("take_photo"))}"></label>
    <div class="two"><label class="btn ghost small">${icon("photo_library")}${esc(t("gallery"))}<input type="file" accept="image/*" id="gal" aria-label="${esc(t("choose_photo"))}"></label>
    <button class="btn ghost small" id="type">${icon("edit")}${esc(t("type_it"))}</button></div>`;
}

function homeView() {
  view.classList.remove("enter");
  Scene.set(S.theme || "any");
  const hist = store.get("history", []).filter((h) => h.result && h.rows);
  const billName = BILL_LANGS.find((l) => l[0] === S.billLang)?.[1] || "English";
  view.innerHTML = `
  <section class="hero">
    ${S.theme ? `<span class="kind">${esc(themeName(S.theme))}</span>` : ""}
    <h2>${esc(t("home_title"))}</h2><p>${esc(t("home_intro"))}</p>
    ${photoButtons()}
    <div class="set">
      <button class="pill" id="region" aria-label="${esc(t("where_are_you"))} ${esc(S.place.name)}">${icon("location_on")}<span>${esc(S.place.name)}</span></button>
      <button class="pill" id="cur" aria-label="${esc(t("currency_label"))} ${esc(S.currency)}">${icon("receipt_long")}<span>${esc(S.currency)}</span></button>
      <button class="pill" id="billLang" aria-label="${esc(t("bill_language"))} ${esc(billName)}">${icon("translate")}<span>${esc(billName)}</span></button>
    </div>
    <div class="note">${icon("verified_user")}<span>${esc(t("photo_private"))}</span></div>
  </section>
  ${hist.length ? `<div class="sec">${icon("history")}${esc(t("recent_checks"))}</div>
    ${hist.slice(0, 4).map((h, i) => `<button class="hist" data-h="${i}" style="--vc:${vc(h.verdict)}">
      <img src="media/${THEMES[h.result.theme] ? h.result.theme : "any"}.webp" alt="" loading="lazy">
      <span class="t"><b>${esc(h.title || h.rows[0] || "")}</b><small>${esc(t(V(h.verdict)[1]))} · ${esc(new Date(h.time).toLocaleDateString(S.lang))}</small></span>
      <b>${esc(money(h.total, h.currency))}</b></button>`).join("")}` : ""}
  <div class="sec">${esc(t("bill_for"))}</div>
  <div class="kinds">${["any", ...THEME_IDS.filter((k) => k !== "any")].map((k) => `<button class="kindTile ${(S.theme || "any") === k ? "on" : ""}" data-k="${k}" aria-pressed="${(S.theme || "any") === k}">
    <img src="media/${k}.webp" alt="" loading="lazy"><span>${esc(themeName(k))}</span></button>`).join("")}</div>
  <section class="card"><label class="switchRow"><span>${esc(t("share_prices"))}</span><input type="checkbox" class="switch" id="contrib" ${S.contribute ? "checked" : ""}></label></section>
  <div class="foot">${CONFIG.android && !native ? `<a href="${esc(CONFIG.android)}">Android app (APK)</a>` : ""}<button id="credits">${esc(t("credits"))}</button></div>`;

  if (native) {
    $("#cam").onclick = () => nativeRead("camera");
    $("#gal").onclick = () => nativeRead("gallery");
  } else {
    const onFile = (e) => { const f = e.target.files[0]; e.target.value = ""; if (f) readPhoto(f); };
    $("#cam").onchange = onFile; $("#gal").onchange = onFile;
  }
  $("#type").onclick = () => go({ name: "review", rows: S.draft.length ? S.draft : ["", "", ""], typed: true });
  view.querySelectorAll(".kindTile").forEach((b) => { b.onclick = () => { // the whole app changes to this kind of bill
    S.theme = b.dataset.k === "any" ? null : b.dataset.k; homeView(); scrollTo({ top: 0, behavior: calm.matches ? "auto" : "smooth" }); }; });
  view.querySelectorAll(".hist").forEach((b) => { b.onclick = () => { const h = hist[+b.dataset.h]; go({ name: "result", res: h.result, rows: h.rows, theme: h.theme, sent: true, old: true }); }; });
  $("#region").onclick = placeSheet;
  $("#billLang").onclick = () => sheet(t("bill_language"), BILL_LANGS.map((l) => ({ label: l[1], code: l[0], on: l[0] === S.billLang })),
    (it) => { S.billLang = it.code; store.set("billLang", it.code); homeView(); });
  $("#cur").onclick = currencySheet;
  $("#contrib").onchange = (e) => { S.contribute = e.target.checked; store.set("contribute", S.contribute); };
  $("#credits").onclick = creditsSheet;
}

function currencySheet() {
  const first = ["INR", "USD", "EUR", "GBP", "AED", "PKR", "BDT", "NPR", "LKR", "NGN", "KES", "IDR", "BRL", "MXN"];
  let all = first; try { all = [...new Set([...first, ...Intl.supportedValuesOf("currency")])]; } catch { /* older phone: the common ones */ }
  const names = (() => { try { return new Intl.DisplayNames([S.lang || "en"], { type: "currency" }); } catch { return null; } })();
  sheet(t("currency_label"), all.map((c) => ({ code: c, on: c === S.currency, label: `${c} · ${names ? names.of(c) : ""}` })),
    (it) => { S.currency = it.code; store.set("currency", it.code); homeView(); });
}

async function creditsSheet() {
  const d = $("#sheet");
  let media = {}; try { media = await (await fetch("media/credits.json")).json(); } catch { /* shown without the list */ }
  const link = (m, what) => (m && /^https:/.test(m.page || "") ? `<a href="${esc(m.page)}" target="_blank" rel="noopener noreferrer">${esc(what)}: ${esc(m.creator || m.source || m.title)}</a> (${esc(m.license)})` : "");
  d.innerHTML = `<h3>${esc(t("credits"))}<button class="round" aria-label="${esc(t("close"))}">${icon("close")}</button></h3>
    <div class="small soft srcs" style="display:grid;gap:8px"><span><a href="https://www.exchangerate-api.com" target="_blank" rel="noopener noreferrer">Rates By Exchange Rate API</a></span>
    <span><a href="https://data.worldbank.org/indicator/PA.NUS.PRVT.PP" target="_blank" rel="noopener noreferrer">World Bank</a> (CC BY 4.0) · © <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap</a> (ODbL) · <a href="https://prices.openfoodfacts.org" target="_blank" rel="noopener noreferrer">Open Prices</a> (ODbL)</span>
    <span>Material Symbols (Apache 2.0) · Plus Jakarta Sans (OFL)</span>
    ${Object.entries(media).map(([k, m]) => `<span><b>${esc(themeName(k))}</b> ${[link(m.photo, "photo"), link(m.video, "video")].filter(Boolean).join(" · ")}</span>`).join("")}</div>`;
  d.querySelector(".round").onclick = () => d.close();
  d.showModal();
}

// The rows before the check: fix a misread price, remove a row, add one. The look follows what is written.
function review(s) {
  let rows = [...s.rows], timer = null, asked = 0;
  Scene.set(S.theme || s.theme || "any");
  view.innerHTML = `${s.thumb ? `<img class="shot" src="${esc(s.thumb)}" alt="">` : ""}
    <div class="sec">${esc(t(s.typed ? "type_it" : "review_title"))}</div>
    ${s.hint ? `<p class="note" role="alert">${icon("help")}<span>${esc(s.hint)}</span></p>` : ""}
    <section class="card" id="rowsCard"></section>
    <button class="btn" id="go">${icon("check")}${esc(t("check_lines"))}</button>
    <button class="btn ghost" id="over">${esc(t("start_over"))}</button>`;
  const card = $("#rowsCard"), hints = t("type_hint").split("\n");
  const look = () => {
    clearTimeout(timer);
    if (S.theme) return;
    timer = setTimeout(async () => {
      const full = rows.map((r) => r.trim()).filter((r) => r.length > 2).slice(0, 60);
      if (!full.length) return;
      const mine = ++asked;
      try { const { theme } = await api("/v1/theme", { rows: full }); if (mine === asked && screen === s) { s.theme = theme; Scene.set(theme || "any"); } } catch { /* the look can wait */ }
    }, 500);
  };
  const draw = (focus) => {
    card.innerHTML = rows.map((r, i) => `<div class="rowEdit"><input data-i="${i}" value="${esc(r)}" placeholder="${esc(hints[i] || "")}" aria-label="${esc(t("line_n", i + 1))}" autocomplete="off" enterkeyhint="next">
      <button class="round" data-x="${i}" aria-label="${esc(t("remove_line"))}">${icon("close")}</button></div>`).join("")
      + `<button class="btn ghost small" id="addRow">+ ${esc(t("add_line"))}</button>`;
    card.querySelectorAll("input").forEach((el) => {
      el.oninput = () => { rows[+el.dataset.i] = el.value; if (s.typed) S.draft = rows; look(); };
      el.onkeydown = (e) => { if (e.key !== "Enter") return; e.preventDefault(); const i = +el.dataset.i + 1; if (i >= rows.length) rows.push(""); draw(i); };
    });
    card.querySelectorAll("[data-x]").forEach((b) => { b.onclick = () => { rows.splice(+b.dataset.x, 1); if (!rows.length) rows.push(""); if (s.typed) S.draft = rows; draw(); look(); }; });
    $("#addRow").onclick = () => { rows.push(""); draw(rows.length - 1); };
    if (focus !== undefined) card.querySelectorAll("input")[focus]?.focus();
  };
  draw(s.typed ? 0 : undefined);
  look();
  leave = () => clearTimeout(timer);
  $("#go").onclick = () => { const full = rows.map((r) => r.trim()).filter(Boolean); if (full.length) check(full, { thumb: s.thumb }); else draw(0); };
  $("#over").onclick = () => { S.draft = []; go({ name: "home" }); };
}

function working(s) {
  Scene.set(S.theme || s.theme || "any");
  const steps = [["reading", s.kind === "downloading" ? t("downloading_pack", s.langName || "") : t("reading")], ["checking", t("checking")], ["verdict", t("stage_verdict")]];
  const now = s.kind === "checking" ? 1 : 0;
  view.innerHTML = `<section class="work"><div class="scan">${s.thumb ? `<img src="${esc(s.thumb)}" alt="">` : icon("receipt_long")}</div>
    <div class="stepsList" role="status">${steps.map(([, label], i) => `<div class="${i < now ? "on done" : i === now ? "on" : ""}"><span class="tick">${icon("check")}</span><span>${esc(label)}</span></div>`).join("")}</div>
    <p class="muted small" id="slow" hidden>${esc(t("waking"))}</p></section>`;
  if (s.kind === "checking") { const timer = setTimeout(() => { $("#slow").hidden = false; }, 7000); leave = () => clearTimeout(timer); }
}

function failed(s) {
  Scene.set(S.theme || "any");
  const msg = { photo: t("err_photo"), no_text: t("err_no_text"), server: t("err_server", s.detail || ""), network: t("err_network") }[s.problem];
  view.innerHTML = `<section class="welcome">${icon("help", "big")}<h2 style="font-size:27px;letter-spacing:-.02em;line-height:1.2">${esc(msg)}</h2>
    ${s.rows?.length ? `<button class="btn" id="retry">${esc(t("try_again"))}</button>` : `<button class="btn" id="typeIt">${icon("edit")}${esc(t("type_it"))}</button>`}
    <button class="btn ghost" id="over">${esc(t("start_over"))}</button></section>`;
  if (s.rows?.length) $("#retry").onclick = () => check(s.rows, { thumb: s.thumb }); else $("#typeIt").onclick = () => go({ name: "review", rows: ["", "", ""], typed: true });
  $("#over").onclick = () => go({ name: "home" });
}

// Half a circle from "cheap" to "very high", with a needle that swings to the verdict.
function dial(verdict) {
  const arc = (a, b, colour) => {
    const p = (k) => { const r = Math.PI * (1 - k); return `${(120 + 96 * Math.cos(r)).toFixed(1)} ${(120 - 96 * Math.sin(r)).toFixed(1)}`; };
    return `<path d="M${p(a)}A96 96 0 0 1 ${p(b)}" stroke="var(${colour})"/>`;
  };
  return `<svg class="dial" viewBox="0 0 240 142" aria-hidden="true">${arc(.015, .13, "--sky")}${arc(.185, .44, "--lime")}${arc(.495, .63, "--orange")}${arc(.685, .8, "--high")}${arc(.855, .985, "--coral")}
    <g class="needle" style="transform:rotate(-90deg)" data-to="${V(verdict)[3] * 180 - 90}"><path d="M120 120V46" stroke="#fff" style="stroke-width:6"/></g><circle cx="120" cy="120" r="11" fill="#fff"/></svg>`;
}

const webLink = (l) => `https://www.google.com/search?q=${encodeURIComponent(`${l.search?.text || l.description} price ${S.place.name} ${S.currency}`)}`;
const outLink = (l) => `<a class="out" href="${esc(webLink(l))}" target="_blank" rel="noopener noreferrer">${icon("devices")}${esc(t("compare_online"))}</a>`;

function result(s) {
  const r = s.res, counts = {}, theme = S.theme || r.theme;
  Scene.set(theme || "any");
  r.lines.forEach((l) => { counts[shown(l)] = (counts[shown(l)] || 0) + 1; });
  const over = r.overpay_estimate_minor || 0, kinds = r.basis_kinds || [];
  const big = r.verdict === "unknown" && counts.pick ? "pick" : r.verdict;
  view.innerHTML = `
  <section class="card verdict" style="--vc:${vc(big)}">
    ${theme ? `<span class="kind" style="align-self:center">${esc(themeName(theme))}</span>` : ""}
    ${dial(big)}<h2>${esc(t(V(big)[1]))}</h2>
    ${over > 0 ? `<div class="over">${esc(t("overpay_big", money(over, r.currency)))}</div>` : ""}
    <p class="soft">${esc(r.summary)}</p>
    <b>${esc(t("bill_total", money(r.total_minor || 0, r.currency)))}</b>
    <div class="chips">${ORDER.filter((v) => counts[v]).map((v) => `<span class="chip" style="--vc:${vc(v)}"><span class="dot"></span>${counts[v]} · ${esc(t(V(v)[1]))}</span>`).join("")}</div>
  </section>
  <section class="card web" id="web" role="status" ${s.web ? "" : "hidden"}></section>
  ${!theme ? `<section class="card"><b>${esc(t("pick_kind"))}</b><div class="pickKinds">${THEME_IDS.filter((k) => k !== "any").map((k) => `<button data-kind="${k}">${esc(themeName(k))}</button>`).join("")}</div></section>` : ""}
  ${r.flags?.length ? `<section class="card" style="border-color:rgba(253,93,93,.55)"><b style="color:var(--coral)">${esc(t("things_to_check"))}</b>
    <ul class="bullets">${r.flags.map((f) => `<li>${esc(f.message)}</li>`).join("")}</ul></section>` : ""}
  <div class="sec">${esc(t("line_by_line"))}</div>
  ${r.lines.map(lineCard(r.currency)).join("")}
  ${kinds.includes("estimate") || kinds.includes("rough") ? `<p class="note">${icon("help")}<span>${esc(t("note_estimate"))}</span></p>` : ""}
  ${r.questions?.length ? `<section class="card"><b>${esc(t("questions_to_ask"))}</b><ul class="bullets">${r.questions.map((q) => `<li>${esc(q)}</li>`).join("")}</ul></section>` : ""}
  ${r.negotiation_message ? `<section class="card"><b>${esc(t("message_title"))}</b>
    <div class="msg">${esc(r.negotiation_message)}</div><button class="btn small" id="share">${icon("share")}${esc(t("share_message"))}</button></section>` : ""}
  ${s.sent || !r.shareable_lines ? "" : `<button class="btn ghost" id="paid">${icon("verified_user")}${esc(t("paid_share"))}</button>`}
  <button class="btn" id="again">${icon("photo_camera")}${esc(t("check_another"))}</button>
  <button class="btn ghost" id="fix">${icon("edit")}${esc(t("edit_lines"))}</button>
  <p class="muted small" style="text-align:center">${esc(r.disclaimer)}</p>`;
  requestAnimationFrame(() => requestAnimationFrame(() => { const n = $(".needle"); if (n) n.style.transform = `rotate(${n.dataset.to}deg)`; }));
  if (s.web) webNote(s.web);

  // An answer to "which one is it?" applies to that line only; earlier answers are kept.
  view.querySelectorAll("[data-cat]").forEach((b) => { b.onclick = () => check(s.rows, { answers: { ...(s.answers || {}), [b.dataset.line]: b.dataset.cat }, theme: s.theme }); });
  view.querySelectorAll("[data-kind]").forEach((b) => { b.onclick = () => check(s.rows, { theme: b.dataset.kind }); });
  $("#again").onclick = () => { S.theme = null; S.draft = []; go({ name: "home" }); };
  $("#fix").onclick = () => go({ name: "review", rows: s.rows, theme });
  const share = $("#share");
  if (share) share.onclick = async () => {
    try {
      if (native) tell({ do: "share", text: r.negotiation_message });
      else if (navigator.share) await navigator.share({ text: r.negotiation_message });
      else { await navigator.clipboard.writeText(r.negotiation_message); share.textContent = "✓"; }
    } catch { /* cancelled */ }
  };
  const paid = $("#paid");
  if (paid) paid.onclick = async () => {
    // The tap is the yes: this bill's prices are added for this place (no photo, no name, no location).
    paid.disabled = true;
    try { await api(`/v1/checks/${encodeURIComponent(s.checkId || r.check_id)}/outcome`, { paid_as_quoted: true, share: true, device_id: deviceId() }); s.sent = true; paid.outerHTML = `<div class="card">${esc(t("thanks_outcome"))}</div>`; }
    catch { paid.disabled = false; }
  };
}

// What a fair range rests on, said on every line.
const BASIS = { real: ["basis_real", "strong"], live: ["basis_live", "strong"], local: ["basis_local", "strong"], estimate: ["basis_estimate", ""], rough: ["basis_rough", "rough"], demo: ["basis_demo", "rough"] };
function basisTag(b) {
  const k = b && BASIS[b.kind];
  if (!k) return "";
  const links = (b.sources || []).filter((x) => /^https:\/\//.test(x.url || "")).map((x) => `<a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.source)}</a>`).join(" · ");
  return `<span class="basis ${k[1]}">${esc(b.closest ? t("closest_to", b.closest) : t(k[0]))}</span>${links ? `<span class="muted small srcs">${esc(t("sources"))}: ${links}</span>` : ""}`;
}

const lineCard = (cur) => (l) => {
  const f = l.fair, e = l.explanation || {}, v = shown(l);
  let range = "";
  if (f) {
    const max = Math.max(f.high * 1.6, l.unit_price_minor * 1.12, 1), pct = (x) => Math.min(100, Math.max(0, (x / max) * 100));
    range = `<div class="range" aria-hidden="true"><div class="track"></div><div class="band" style="left:${pct(f.low)}%;width:${Math.max(2, pct(f.high) - pct(f.low))}%"></div>
      <div class="pin" style="left:${Math.min(88, Math.max(10, pct(l.unit_price_minor)))}%">${esc(money(l.unit_price_minor, cur))}</div></div>
      <span class="soft small">${esc(t("usual_price", money(f.low, cur), money(f.high, cur), t("conf_" + (l.confidence_label || "low"))))}</span>
      ${l.pack_assumed ? `<span class="small" style="color:var(--orange)">${esc(t("pack_assumed", l.pack))}</span>` : ""}
      ${basisTag(l.basis)}`;
  } else if (!l.clarify_options?.length) range = `<span class="soft small">${esc(t("no_data_yet"))}</span>`;
  const charged = money(l.line_total_minor, cur), n = new Intl.NumberFormat(S.lang || "en", { maximumFractionDigits: 2 }).format(l.qty);
  const qty = l.qty !== 1 ? t("charged_qty", charged, n, money(l.unit_price_minor, cur)) : t("charged", charged);
  const ask = l.clarify_options?.length ? `<div class="ask"><b>${esc(t("clarify_pick"))}</b>
      ${l.clarify_options.map((o) => `<button class="btn ghost small" data-line="${l.line_no}" data-cat="${esc(o.category)}">${esc(o.label)}</button>`).join("")}</div>` : "";
  const more = e.what_it_is || e.why_needed ? `<details><summary>${esc(t("tap_details"))}</summary>
      ${e.what_it_is ? `<p>${esc(t("what_it_is", e.what_it_is))}</p>` : ""}${e.why_needed ? `<p>${esc(t("why", e.why_needed))}</p>` : ""}
      ${e.optional === "yes" ? `<p>${esc(t("optional_yes"))}</p>` : e.optional === "sometimes" ? `<p>${esc(t("optional_sometimes"))}</p>` : ""}</details>` : "";
  const name = l.plain_name || l.description, weak = !l.basis || ["estimate", "rough"].includes(l.basis.kind);
  return `<section class="card" style="--vc:${vc(v)}">
    <div class="lhead"><div><b>${esc(name)}</b>${name.toLowerCase() !== (l.description || "").toLowerCase() ? `<div class="muted small">${esc(t("on_the_bill", l.raw_text || l.description))}</div>` : ""}</div>${vpill(v)}</div>
    <span class="soft">${esc(qty)}${l.pack && !l.pack_assumed && l.pack !== "1 kg" && l.pack !== "1 l" ? ` · ${esc(l.pack)}` : ""}</span>${range}${ask}${weak ? outLink(l) : ""}${more}</section>`;
};

// ---------------------------------------------------------------- reading and checking
function photoFailed(e) { go({ name: "failed", problem: e.problem || "photo", rows: [] }); }
/* Leaves out what is not part of the prices: phone and tax numbers, dates, the address. They stay on the phone.
 * The first row is kept: a shop's name often tells what kind of bill it is. */
function pricesOnly(rows) {
  const noise = (r) => /\d{1,2}[\/.-]\d{1,2}[\/.-]\d{2,4}|(?:\d[ -]?){9,}|\b(?:gstin|fssai|vat no)\b|\b(?:ph|tel|phone|mob(?:ile)?|bill|invoice|receipt|order|table|token)\s*(?:no|#|:|\.)/i.test(r) || /^\P{N}{0,40}@|www\.|https?:/i.test(r);
  const first = rows.findIndex((r) => !noise(r) && /\p{L}{2}/u.test(r) && /\p{N}[\p{N}.,]*\W*$/u.test(r));
  return rows.filter((r, i) => !noise(r) && (i === 0 || first < 0 || i >= first - 1));
}
function gotRows(all, thumb) { const rows = pricesOnly(all); go(rows.length ? { name: "review", rows, thumb } : { name: "failed", problem: "no_text", rows: [] }); }
const billLangName = () => BILL_LANGS.find((l) => l[0] === S.billLang)?.[1];

async function readPhoto(file) {
  const thumb = await Reader.thumb(file);
  const s = { name: "working", kind: "reading", thumb, langName: billLangName() };
  go(s);
  try {
    const rows = await Reader.read(file, S.billLang || "en", (kind) => { if (screen.name === "working" && screen.kind !== kind) go({ ...s, kind }); });
    if (screen.name === "working") gotRows(rows, thumb);
  } catch (e) { if (screen.name === "working") photoFailed(e); }
}

const nativeRead = (from) => { nativeThumb = ""; tell({ do: "photo", from, lang: S.billLang || "en" }); };

function webNote(state) {
  const el = $("#web"); if (!el) return;
  el.hidden = !state;
  if (!state) return;
  el.classList.toggle("done", state.done);
  el.innerHTML = `<span class="tick">${state.done ? icon("check") : ""}</span><span>${esc(state.text)}</span>`;
}

async function check(rows, { answers = {}, theme = S.theme, thumb = "" } = {}) {
  const wait = { name: "working", kind: "checking", thumb, theme: theme || screen.theme };
  go(wait);
  const body = {
    region_id: S.place.id, currency: S.currency, rows, decimal_sep: COMMA_DECIMAL.has(S.currency) ? "," : ".",
    contribute: S.contribute, language: S.lang || "en",
  };
  if (theme) body.category = theme;
  if (Object.keys(answers).length) body.line_categories = answers;
  if (S.contribute) body.device_id = deviceId();
  const began = Date.now();
  let res;
  try { res = await api("/v1/check", body); }
  catch (e) { if (screen === wait) go({ name: "failed", problem: e.server ? "server" : "network", detail: e.message, rows, thumb }); return; }
  await new Promise((ok) => setTimeout(ok, Math.max(0, 900 - (Date.now() - began)))); // long enough to see what is happening
  if (screen !== wait) return; // the person went back
  if (!res.lines.length) return go({ name: "review", rows, thumb, typed: true, hint: t("err_no_price") });
  if (theme) res.theme = theme;
  const s = { name: "result", res, rows, answers, theme, checkId: res.check_id };
  // Lines without a collected price are looked up on the internet, and the verdict is updated when the answer comes.
  const weak = res.lines.filter((l) => l.search?.online && !l.searched);
  if (weak.length) s.web = { text: t("searching_web", S.place.name) };
  go(s);
  say(`${t(V(res.verdict)[1])}. ${res.summary}`);
  const when = remember(s);
  if (!weak.length) return;
  try {
    const better = await api("/v1/research", { ...body, contribute: false, device_id: undefined }, 60);
    const { asked = 0, found: n = 0 } = better.researched || {};
    s.web = n ? { done: true, text: t("web_found", n) } : asked ? { done: true, text: t("web_none") } : null; // nothing asked: say nothing
    if (n) { if (theme) better.theme = theme; s.res = better; remember(s, when); }
  } catch { s.web = null; }
  if (screen === s) { if (s.res !== res) { const y = scrollY; render(); scrollTo(0, y); say(s.web?.text); } else webNote(s.web); }
}

function remember(s, when = Date.now()) {
  const hist = store.get("history", []).filter((h) => h.time !== when);
  hist.unshift({ time: when, rows: s.rows, theme: s.theme, result: s.res, verdict: s.res.verdict, total: s.res.total_minor || 0, currency: s.res.currency,
    title: s.res.lines.slice(0, 2).map((l) => l.plain_name || l.description).join(", ") });
  store.set("history", hist.slice(0, 15));
  return when;
}

// ---------------------------------------------------------------- start
(async function start() {
  try { CONFIG = await (await fetch("config.json", { cache: "no-store" })).json(); } catch { CONFIG = {}; }
  LANGS = await (await fetch("i18n/languages.json")).json();
  EN = await (await fetch("i18n/en.json")).json();
  // First visit: the phone's own language, when the app has it ("in" is the old code for Indonesian).
  const mine = (navigator.languages || []).map((l) => l.split("-")[0].toLowerCase().replace(/^in$/, "id"));
  await loadLang(S.lang || mine.find((l) => LANGS.some((x) => x.code === l)) || "en");
  if (!S.billLang) S.billLang = S.lang;
  if (native && CONFIG.site) { // the installed app asks the website where the server is now, so the server can move
    const now = store.get("config", null);
    if (now?.api) CONFIG = { ...CONFIG, api: now.api };
    fetch(CONFIG.site + "config.json").then((r) => r.json()).then((c) => { if (/^https:/.test(c.api || "")) { CONFIG.api = c.api; store.set("config", c); } }).catch(() => {});
  }
  go({ name: store.get("onboarded", false) ? "home" : "welcome" });
  // Wake the free server before the first check. Before any place is picked, also learn the country's money.
  if (!S.place.currency && S.place.cc) {
    api(`/v1/countries/${S.place.cc}`).then((c) => {
      S.place = { ...S.place, id: c.id, currency: c.currency };
      if (!store.get("currency", null)) S.currency = c.currency;
      if (screen.name === "home") homeView();
    }).catch(() => {});
  } else api("/health").catch(() => {});
  if (native) tell({ do: "ready" });
  else if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
})();
