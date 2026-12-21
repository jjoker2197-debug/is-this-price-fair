/* Is This Price Fair? — web app for iPhone (and any phone browser).
 * The bill photo is read inside the browser (Tesseract.js) and never uploaded: only the text lines go to the server.
 */
"use strict";

const TESSERACT = "https://cdn.jsdelivr.net/npm/tesseract.js@5.1.1/dist/tesseract.min.js";
const OCR = { en: "eng", hi: "hin", bn: "ben", mr: "mar", gu: "guj", pa: "pan", ta: "tam", te: "tel", kn: "kan", ml: "mal",
  ur: "urd", ar: "ara", es: "spa", fr: "fra", pt: "por", id: "ind", sw: "swa" };
const COMMA_DECIMAL = new Set(["EUR", "BRL", "IDR", "VND", "TRY", "ARS", "COP", "CLP", "DKK", "NOK", "SEK"]);
const CATS = [[null, "cat_any", "apps"], ["vehicle", "cat_vehicle", "directions_car"], ["electronics", "cat_electronics", "devices"],
  ["appliance", "cat_appliance", "kitchen"], ["home", "cat_home", "home"], ["farm", "cat_farm", "agriculture"]];
const VERDICT = {
  fair: ["--lime", "verdict_fair", "check"], slightly_high: ["--orange", "verdict_slightly_high", "arrow_upward"],
  high: ["--high", "verdict_high", "keyboard_double_arrow_up"], very_high: ["--coral", "verdict_very_high", "keyboard_double_arrow_up"],
  too_cheap: ["--sky", "verdict_too_cheap", "south"], unknown: ["--muted", "verdict_unknown", "help"],
  pick: ["--orange", "verdict_pick", "help"],
};
const ORDER = ["very_high", "high", "slightly_high", "fair", "too_cheap", "pick", "unknown"];
// A line waiting for the person's answer ("bike or car?") shows "Which one?", not "not enough data".
const shown = (l) => (l.verdict === "unknown" && l.reason === "ambiguous" ? "pick" : l.verdict);

const $ = (s) => document.querySelector(s);
const view = $("#view");
const store = {
  get(k, d) { try { const v = localStorage.getItem("pf_" + k); return v === null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem("pf_" + k, JSON.stringify(v)); } catch { /* private mode: keep going */ } },
};

let T = {}, EN = {}, LANGS = [], CONFIG = {};
// Before a place is picked: the phone's country, from its language settings (no location needed).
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
  billLang: store.get("billLang", null), contribute: store.get("contribute", false), category: null,
};
let screen = null;

// ---------------------------------------------------------------- helpers
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
function t(key, ...args) {
  let s = T[key] ?? EN[key] ?? key;
  args.forEach((a, i) => { s = s.split(`%${i + 1}$s`).join(a); });
  return s;
}
const icon = (name, cls = "") => `<span class="i ${cls}" style="--i:url(icons/${name}.svg)"></span>`;
function money(minor, cur) {
  const major = minor / 100;
  const digits = Math.abs(major) >= 100 || major % 1 === 0 ? 0 : 2;
  return `${cur} ${new Intl.NumberFormat(S.lang || "en", { minimumFractionDigits: 0, maximumFractionDigits: digits }).format(major)}`;
}
const vc = (v) => `var(${(VERDICT[v] || VERDICT.unknown)[0]})`;
const vpill = (v) => `<span class="vpill" style="--vc:${vc(v)}"><span class="c">${icon((VERDICT[v] || VERDICT.unknown)[2])}</span>${esc(t((VERDICT[v] || VERDICT.unknown)[1]))}</span>`;
const badge = (v) => `<span class="badge" style="--vc:${vc(v)}">${icon((VERDICT[v] || VERDICT.unknown)[2])}</span>`;
function deviceId() {
  let id = store.get("device", null);
  if (!id) { id = crypto.randomUUID ? crypto.randomUUID() : String(Math.random()).slice(2); store.set("device", id); }
  return id;
}

async function api(path, body) {
  if (!CONFIG.api) throw Object.assign(new Error("no server"), { network: true });
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 90000); // the free server can take a minute to wake
  try {
    const res = await fetch(CONFIG.api.replace(/\/$/, "") + path, {
      method: body ? "POST" : "GET", signal: ctrl.signal,
      headers: body ? { "Content-Type": "application/json", Accept: "application/json" } : { Accept: "application/json" },
      body: body ? JSON.stringify(body) : undefined,
    });
    const text = await res.text();
    if (!res.ok) { let d; try { d = JSON.parse(text).detail; } catch { d = null; } throw Object.assign(new Error(d || `Server error ${res.status}`), { server: true }); }
    return JSON.parse(text);
  } catch (e) {
    if (e.server) throw e;
    throw Object.assign(new Error(e.message), { network: true });
  } finally { clearTimeout(timer); }
}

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
  d.innerHTML = `<h3>${esc(title)}<button class="round" value="x" aria-label="Close">${icon("close")}</button></h3>
    <div class="opts">${items.map((it, i) => `<button class="opt ${it.on ? "on" : ""}" data-i="${i}">${esc(it.label)}</button>`).join("")}</div>`;
  d.querySelector(".round").onclick = () => d.close();
  d.querySelectorAll(".opt").forEach((b) => { b.onclick = () => { d.close(); onPick(items[+b.dataset.i]); }; });
  d.showModal();
}

$("#langBtn").onclick = () => sheet(t("app_language"), LANGS.map((l) => ({ label: l.name, code: l.code, on: l.code === S.lang })),
  async (it) => { store.set("lang", it.code); await loadLang(it.code); if (!store.get("billLang", null)) S.billLang = it.code; render(); });
$("#back").onclick = () => go({ name: "home" });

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
  d.innerHTML = `<h3>${esc(t("where_are_you"))}<button class="round" value="x" aria-label="Close">${icon("close")}</button></h3>
    <input class="field" id="placeQ" type="search" autocomplete="off" placeholder="${esc(t("place_search_hint"))}">
    <button class="btn ghost" id="here">${icon("location_on")}<span>${esc(t("use_my_location"))}</span></button>
    <div class="muted" id="placeMsg" hidden></div>
    <div class="opts" id="placeList"></div>
    <small class="muted">${esc(t("places_credit"))}</small>`;
  const list = $("#placeList"), msg = $("#placeMsg");
  const say = (key) => { msg.hidden = !key; msg.textContent = key ? t(key) : ""; };
  const draw = () => {
    list.innerHTML = found.map((p, i) => `<button class="opt place ${p.id === S.place.id ? "on" : ""}" data-i="${i}">
      <b>${esc(p.name)}</b>${p.label ? `<span>${esc(p.label)}</span>` : ""}</button>`).join("");
    list.querySelectorAll(".opt").forEach((b) => { b.onclick = () => pickPlace(found[+b.dataset.i]); });
  };
  draw();
  d.querySelector(".round").onclick = () => d.close();
  $("#placeQ").oninput = (e) => {
    clearTimeout(timer);
    const q = e.target.value.trim();
    say(null);
    if (q.length < 2) { found = [S.place]; draw(); return; }
    timer = setTimeout(async () => {
      const mine = ++asked;
      msg.hidden = false; msg.textContent = "…";
      try {
        const res = await api(`/v1/places?q=${encodeURIComponent(q)}&lang=${encodeURIComponent(S.lang || "en")}`);
        if (mine !== asked) return; // a newer search is on its way
        found = res; draw(); say(res.length ? null : "place_none");
      } catch { if (mine === asked) say("place_unavailable"); }
    }, 400);
  };
  $("#here").onclick = () => {
    if (!navigator.geolocation) return say("location_denied");
    say("finding_location");
    navigator.geolocation.getCurrentPosition(async (pos) => {
      // Rounded to about 1 km before it leaves the phone: enough to find the town, not the house.
      const lat = pos.coords.latitude.toFixed(2), lon = pos.coords.longitude.toFixed(2);
      try { pickPlace(await api(`/v1/places/near?lat=${lat}&lon=${lon}`)); } catch { say("place_unavailable"); }
    }, () => say("location_denied"), { enableHighAccuracy: false, timeout: 15000, maximumAge: 1800000 });
  };
  d.showModal();
}

// ---------------------------------------------------------------- screens
function go(next) { screen = next; render(); window.scrollTo(0, 0); }

function render() {
  const s = screen;
  const home = s.name === "home" || s.name === "onboarding";
  $("#back").hidden = home;
  $("#logo").hidden = !home;
  ({ onboarding, home: homeView, review, working, result, failed })[s.name === "home" ? "home" : s.name](s);
}

const PAGES = [["ill_onboarding_snap", "onb1_title", "onb1_body"], ["ill_onboarding_explain", "onb2_title", "onb2_body"],
  ["ill_onboarding_fair", "onb3_title", "onb3_body"]];

function onboarding(s) {
  const p = PAGES[s.page || 0], last = (s.page || 0) === PAGES.length - 1;
  view.innerHTML = `<div class="stage"><img src="img/${p[0]}.svg" alt=""></div>
    <h2 style="font-size:32px;font-weight:800;text-align:center">${esc(t(p[1]))}</h2>
    <p class="soft" style="text-align:center;margin:0">${esc(t(p[2]))}</p>
    <button class="btn" id="next">${esc(t(last ? "onb_start" : "onb_next"))}</button>
    ${last ? "" : `<button class="btn ghost" id="skip">${esc(t("onb_skip"))}</button>`}`;
  const done = () => { store.set("onboarded", true); go({ name: "home" }); };
  $("#next").onclick = () => (last ? done() : go({ name: "onboarding", page: (s.page || 0) + 1 }));
  if (!last) $("#skip").onclick = done;
}

function homeView() {
  const hist = store.get("history", []);
  const region = S.place.name;
  const billName = LANGS.find((l) => l.code === S.billLang)?.name || "English";
  view.innerHTML = `
  <section class="card hero">
    <img class="art" src="img/ill_home_hero.svg" alt="">
    <h2>${esc(t("home_title"))}</h2>
    <p class="soft" style="margin:0">${esc(t("home_intro"))}</p>
    <label class="btn">${icon("photo_camera")}${esc(t("take_photo"))}<input type="file" accept="image/*" capture="environment" id="cam"></label>
    <label class="btn ghost">${icon("photo_library")}${esc(t("choose_photo"))}<input type="file" accept="image/*" id="gal"></label>
    <div class="note">${icon("verified_user")}<span>${esc(t("photo_private"))}</span></div>
  </section>
  ${hist.length ? `<div class="sec">${icon("history")}${esc(t("recent_checks"))}</div>
    <div style="display:flex;flex-direction:column;gap:10px">${hist.slice(0, 5).map((h, i) => `
      <button class="hist" data-h="${i}" style="--vc:${vc(h.verdict)}">${badge(h.verdict)}
        <span class="t"><b>${esc(h.title || h.rows[0] || "")}</b><small>${esc(new Date(h.time).toLocaleDateString(S.lang))} · ${esc(t(VERDICT[h.verdict]?.[1] || "verdict_unknown"))}</small></span>
        <b>${esc(money(h.total, h.currency))}</b></button>`).join("")}</div>` : ""}
  <div class="sec">${esc(t("bill_for"))}</div>
  <div class="tiles">${CATS.map(([v, l, ic], i) => `<button class="tile ${S.category === v ? "on" : ""}" data-c="${i}"><span class="b">${icon(ic)}</span>${esc(t(l))}</button>`).join("")}</div>
  <section class="card rows">
    <button class="row" id="region"><span class="bub">${icon("location_on")}</span><span class="t"><span>${esc(t("where_are_you"))}</span><b>${esc(region)}</b></span>${icon("edit", "muted")}</button>
    <button class="row" id="billLang"><span class="bub">${icon("translate")}</span><span class="t"><span>${esc(t("bill_language"))}</span><b>${esc(billName)}</b></span>${icon("edit", "muted")}</button>
    <button class="row" id="cur"><span class="bub">${icon("receipt_long")}</span><span class="t"><span>${esc(t("currency_label"))}</span><b>${esc(S.currency)}</b></span>${icon("edit", "muted")}</button>
    <label class="row"><span class="bub">${icon("verified_user")}</span><span class="t" style="font-size:14px">${esc(t("share_prices"))}</span><input type="checkbox" class="switch" id="contrib" ${S.contribute ? "checked" : ""}></label>
  </section>
  <details class="card">
    <summary class="row" style="padding:0"><span class="bub">${icon("edit")}</span><span class="t"><b>${esc(t("type_lines"))}</b></span></summary>
    <textarea id="typed" rows="5" placeholder="${esc(t("type_hint"))}"></textarea>
    <button class="btn" id="checkTyped">${icon("check")}${esc(t("check_lines"))}</button>
  </details>
  <section class="card steps">${PAGES.map((p) => `<div class="step"><div><b>${esc(t(p[1]))}</b><span class="muted small">${esc(t(p[2]))}</span></div></div>`).join("")}</section>
  ${CONFIG.android ? `<a class="btn ghost" href="${esc(CONFIG.android)}">${icon("devices")}Android app (APK)</a>` : ""}`;

  const onFile = (e) => { const f = e.target.files[0]; e.target.value = ""; if (f) readPhoto(f); };
  $("#cam").onchange = onFile; $("#gal").onchange = onFile;
  view.querySelectorAll(".tile").forEach((b) => { b.onclick = () => { S.category = CATS[+b.dataset.c][0]; homeView(); }; });
  view.querySelectorAll(".hist").forEach((b) => { b.onclick = () => { const h = hist[+b.dataset.h]; go({ name: "result", res: h.result, rows: h.rows, sent: true }); }; });
  $("#region").onclick = placeSheet;
  $("#billLang").onclick = () => sheet(t("bill_language"), LANGS.map((l) => ({ label: l.name, code: l.code, on: l.code === S.billLang })),
    (it) => { S.billLang = it.code; store.set("billLang", it.code); homeView(); });
  $("#cur").onclick = () => {
    const code = (prompt(t("currency_label"), S.currency) || "").toUpperCase().replace(/[^A-Z]/g, "").slice(0, 3);
    if (code.length === 3) { S.currency = code; store.set("currency", code); homeView(); }
  };
  $("#contrib").onchange = (e) => { S.contribute = e.target.checked; store.set("contribute", S.contribute); };
  $("#checkTyped").onclick = () => checkText($("#typed").value);
}

function review(s) {
  view.innerHTML = `<img class="art" style="height:150px" src="img/ill_reading.svg" alt="">
    <h2 style="font-size:22px">${esc(t("review_title"))}</h2>
    <textarea id="lines" rows="8">${esc(s.rows.join("\n"))}</textarea>
    <button class="btn" id="go">${icon("check")}${esc(t("check_lines"))}</button>
    <button class="btn ghost" id="over">${esc(t("start_over"))}</button>`;
  $("#go").onclick = () => checkText($("#lines").value);
  $("#over").onclick = () => go({ name: "home" });
}

function working(s) {
  const art = { reading: "ill_reading", downloading: "ill_downloading", checking: "ill_checking" }[s.kind];
  const msg = s.kind === "reading" ? t("reading") : s.kind === "downloading" ? t("downloading_pack", s.langName || "") : t("checking");
  view.innerHTML = `<div class="center card" style="background:none;border:0"><div class="stage"><img src="img/${art}.svg" alt=""></div>
    <h2 style="font-size:20px">${esc(msg)}</h2><p class="muted" id="slow" hidden>${esc(t("waking"))}</p><div class="bar"></div></div>`;
  if (s.kind === "checking") setTimeout(() => { const el = $("#slow"); if (el && screen === s) el.hidden = false; }, 8000);
}

function failed(s) {
  const [art, msg] = {
    photo: ["ill_error_photo", t("err_photo")], no_text: ["ill_no_text", t("err_no_text")],
    server: ["ill_server_error", t("err_server", s.detail || "")], network: ["ill_offline", t("err_network")],
  }[s.problem];
  view.innerHTML = `<div class="stage"><img src="img/${art}.svg" alt=""></div>
    <h2 style="font-size:19px;text-align:center">${esc(msg)}</h2>
    ${s.rows?.length ? `<button class="btn" id="retry">${esc(t("try_again"))}</button>` : ""}
    <button class="btn ghost" id="over">${esc(t("start_over"))}</button>
    ${s.rows?.length ? `<div class="card"><b>${esc(t("what_we_read"))}</b>${s.rows.map((r) => `<span class="muted">${esc(r)}</span>`).join("")}</div>` : ""}`;
  if (s.rows?.length) $("#retry").onclick = () => check(s.rows);
  $("#over").onclick = () => go({ name: "home" });
}

function result(s) {
  const r = s.res, counts = {};
  r.lines.forEach((l) => { counts[shown(l)] = (counts[shown(l)] || 0) + 1; });
  const over = r.overpay_estimate_minor || 0;
  view.innerHTML = `
  <section class="card verdict" style="--vc:${vc(r.verdict)}">
    <div class="vhead">${badge(r.verdict)}<h2>${esc(t(VERDICT[r.verdict]?.[1] || "verdict_unknown"))}</h2></div>
    ${r.verdict === "unknown" ? `<img class="art" style="height:150px" src="img/ill_no_data.svg" alt="">` : ""}
    ${over > 0 ? `<div class="over">${esc(t("overpay_big", money(over, r.currency)))}</div>` : ""}
    <b style="font-size:17px">${esc(r.summary)}</b>
    <span class="muted">${esc(t("bill_total", money(r.total_minor || 0, r.currency)))}</span>
    <div class="chips">${ORDER.filter((v) => counts[v]).map((v) => `<span class="chip" style="--vc:${vc(v)}"><span class="dot"></span>${counts[v]} · ${esc(t(VERDICT[v][1]))}</span>`).join("")}</div>
  </section>
  ${r.prices_here === false ? `<section class="card note"><img src="img/ill_no_data.svg" alt=""><span><b>${esc(t("be_first"))}</b><br>${esc(t("no_prices_place"))}</span></section>` : ""}
  ${(r.basis_kinds || []).includes("demo") ? `<section class="card note"><span>${esc(t("note_demo"))}</span></section>` : ""}
  ${(r.basis_kinds || []).includes("estimate") ? `<section class="card note"><span>${esc(t("note_estimate"))}</span></section>` : ""}
  ${r.flags?.length ? `<section class="card" style="border-color:rgba(253,93,93,.6)"><div class="sec" style="color:var(--coral)">${icon("help")}${esc(t("things_to_check"))}</div>
    ${r.flags.map((f) => `<span>•  ${esc(f.message)}</span>`).join("")}</section>` : ""}
  <h2 style="font-size:22px;margin-top:6px">${esc(t("line_by_line"))}</h2>
  ${r.lines.map(lineCard(r.currency)).join("")}
  ${r.questions?.length ? `<section class="card"><div class="sec" style="color:var(--lime)">${icon("help")}${esc(t("questions_to_ask"))}</div>
    ${r.questions.map((q) => `<span>•  ${esc(q)}</span>`).join("")}</section>` : ""}
  ${r.negotiation_message ? `<section class="card" style="border-color:rgba(182,255,0,.35)"><div class="sec" style="color:var(--lime)">${icon("share")}${esc(t("message_title"))}</div>
    <div class="msg">${esc(r.negotiation_message)}</div><button class="btn" id="share">${icon("share")}${esc(t("share_message"))}</button></section>` : ""}
  ${s.sent || !r.shareable_lines ? "" : `<button class="btn" id="paid">${icon("verified_user")}${esc(t("paid_share"))}</button>`}
  <button class="btn" id="again">${icon("photo_camera")}${esc(t("check_another"))}</button>
  <p class="muted small">${esc(r.disclaimer)}</p>`;

  // An answer to "which one is it?" applies to that line only; earlier answers are kept.
  view.querySelectorAll("[data-cat]").forEach((b) => { b.onclick = () => check(s.rows, { ...(s.answers || {}), [b.dataset.line]: b.dataset.cat }); });
  $("#again").onclick = () => go({ name: "home" });
  const share = $("#share");
  if (share) share.onclick = async () => {
    try { if (navigator.share) await navigator.share({ text: r.negotiation_message }); else { await navigator.clipboard.writeText(r.negotiation_message); share.textContent = "✓"; } } catch { /* cancelled */ }
  };
  const paid = $("#paid");
  if (paid) paid.onclick = async () => {
    // The tap is the yes: this bill's prices are added for this place (no photo, no name, no location).
    try { await api(`/v1/checks/${encodeURIComponent(r.check_id)}/outcome`, { paid_as_quoted: true, share: true, device_id: deviceId() }); s.sent = true; paid.outerHTML = `<div class="card">${esc(t("thanks_outcome"))}</div>`; } catch { /* not important */ }
  };
}

// What a fair range rests on: real posted prices (with links), an estimate, demo placeholders or shared bills.
const BASIS = { real: ["basis_real", "lime"], estimate: ["basis_estimate", "orange"], demo: ["basis_demo", "coral"], local: ["basis_local", "lime"] };
function basisTag(b) {
  const k = b && BASIS[b.kind];
  if (!k) return "";
  const links = (b.sources || []).filter((x) => /^https:\/\//.test(x.url || ""))
    .map((x) => `<a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.source)}</a>`).join(" · ");
  return `<span class="basis ${k[1]}">${esc(t(k[0]))}</span>${links ? `<span class="muted small srcs">${esc(t("sources"))}: ${links}</span>` : ""}`;
}

const lineCard = (cur) => (l) => {
  const f = l.fair, e = l.explanation || {};
  let range = "";
  if (f) {
    const max = Math.max(f.high * 1.6, l.unit_price_minor * 1.1, 1);
    const pct = (x) => Math.min(100, Math.max(0, (x / max) * 100));
    range = `<div class="range"><div class="track"></div><div class="band" style="left:${pct(f.low)}%;width:${Math.max(1, pct(f.high) - pct(f.low))}%"></div>
      <div class="pin" style="left:${pct(l.unit_price_minor)}%"></div></div>
      <div class="ends"><span>${esc(money(f.low, cur))}</span><span>${esc(money(f.high, cur))}</span></div>
      <span class="muted small">${esc(t("usual_price", money(f.low, cur), money(f.high, cur), t("conf_" + (l.confidence_label || "low"))))}</span>
      ${basisTag(l.basis)}`;
  } else if (!l.clarify_options?.length) range = `<span class="muted small">${esc(t("no_data_yet"))}</span>`;
  const charged = money(l.line_total_minor, cur);
  const qty = l.qty !== 1 ? t("charged_qty", charged, String(l.qty), money(l.unit_price_minor, cur)) : t("charged", charged);
  const ask = l.clarify_options?.length ? `<div class="ask"><b>${icon("help")}${esc(t("clarify_pick"))}</b>
      ${l.clarify_options.map((o) => `<button class="btn ghost warn" data-line="${l.line_no}" data-cat="${esc(o.category)}">${esc(o.label)}</button>`).join("")}</div>`
    : l.clarify ? `<span class="orange-t small">${esc(l.clarify)}</span>` : "";
  const more = e.what_it_is || e.why_needed ? `<details><summary class="lime-t">${esc(t("tap_details"))}</summary>
      ${e.what_it_is ? `<p>${esc(t("what_it_is", e.what_it_is))}</p>` : ""}${e.why_needed ? `<p>${esc(t("why", e.why_needed))}</p>` : ""}
      ${e.optional === "yes" ? `<p class="orange-t">${esc(t("optional_yes"))}</p>` : e.optional === "sometimes" ? `<p class="orange-t">${esc(t("optional_sometimes"))}</p>` : ""}</details>` : "";
  const name = l.plain_name || l.description;
  return `<section class="card" style="--vc:${vc(l.verdict)}">
    <div class="lhead"><div><b>${esc(name)}</b>${name.toLowerCase() !== (l.description || "").toLowerCase() ? `<div class="muted small">${esc(t("on_the_bill", l.description))}</div>` : ""}</div>${vpill(shown(l))}</div>
    <b style="font-weight:600">${esc(qty)}</b>${range}${ask}${more}</section>`;
};

// ---------------------------------------------------------------- reading and checking
let tesseractLoaded = null;
function loadTesseract() {
  tesseractLoaded ||= new Promise((ok, fail) => {
    const s = document.createElement("script");
    s.src = TESSERACT; s.onload = ok; s.onerror = () => { tesseractLoaded = null; fail(new Error("ocr")); };
    document.head.appendChild(s);
  });
  return tesseractLoaded;
}

async function shrink(file) {
  const img = await createImageBitmap(file);
  const scale = Math.min(1, 2000 / Math.max(img.width, img.height));
  const c = document.createElement("canvas");
  c.width = Math.round(img.width * scale); c.height = Math.round(img.height * scale);
  c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
  return c;
}

async function readPhoto(file) {
  const bill = S.billLang || "en";
  const langs = bill === "en" ? "eng" : `eng+${OCR[bill] || "eng"}`;
  const firstTime = !store.get("ocr_" + langs, false);
  go({ name: "working", kind: firstTime ? "downloading" : "reading", langName: LANGS.find((l) => l.code === bill)?.name });
  let text;
  try {
    await loadTesseract();
    const canvas = await shrink(file);
    const worker = await Tesseract.createWorker(langs);
    store.set("ocr_" + langs, true);
    if (firstTime) go({ name: "working", kind: "reading" });
    text = (await worker.recognize(canvas)).data.text;
    await worker.terminate();
  } catch (e) {
    return go({ name: "failed", problem: firstTime ? "network" : "photo", rows: [] });
  }
  const rows = text.split("\n").map((r) => r.replace(/\s+/g, " ").trim()).filter((r) => r.length > 1);
  go(rows.length ? { name: "review", rows } : { name: "failed", problem: "no_text", rows: [] });
}

function checkText(text) {
  const rows = String(text).split("\n").map((r) => r.trim()).filter(Boolean);
  if (rows.length) check(rows);
}

async function check(rows, answers = {}) {
  go({ name: "working", kind: "checking" });
  const body = {
    region_id: S.place.id, currency: S.currency, rows, decimal_sep: COMMA_DECIMAL.has(S.currency) ? "," : ".",
    contribute: S.contribute, language: S.lang || "en",
  };
  if (S.category) body.category = S.category;
  if (Object.keys(answers).length) body.line_categories = answers;
  if (S.contribute) body.device_id = deviceId();
  try {
    const res = await api("/v1/check", body);
    const hist = store.get("history", []);
    hist.unshift({ time: Date.now(), rows, result: res, verdict: res.verdict, total: res.total_minor || 0, currency: res.currency,
      title: res.lines.slice(0, 2).map((l) => l.plain_name || l.description).join(", ") });
    store.set("history", hist.slice(0, 15));
    go({ name: "result", res, rows, answers });
  } catch (e) {
    go({ name: "failed", problem: e.server ? "server" : "network", detail: e.message, rows });
  }
}

// ---------------------------------------------------------------- start
(async function start() {
  try { CONFIG = await (await fetch("config.json", { cache: "no-store" })).json(); } catch { CONFIG = {}; }
  LANGS = await (await fetch("i18n/languages.json")).json();
  EN = await (await fetch("i18n/en.json")).json();
  await loadLang(S.lang || "en");
  if (!S.billLang) S.billLang = S.lang;
  go({ name: store.get("onboarded", false) ? "home" : "onboarding" });
  // Wake the free server before the first check. Before any place is picked, also learn the country's money.
  if (!S.place.currency && S.place.cc) {
    api(`/v1/countries/${S.place.cc}`).then((c) => {
      S.place = { ...S.place, id: c.id, currency: c.currency };
      if (!store.get("currency", null)) S.currency = c.currency;
      if (screen.name === "home") homeView();
    }).catch(() => {});
  } else api("/health").catch(() => {});
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
})();
