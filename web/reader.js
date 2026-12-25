/* Reads a bill photo into rows of text, on the phone. The photo is never uploaded.
 * Inside the Android app the phone's own reader does it (window.PriceFairNative); in a browser Tesseract.js does. */
"use strict";

const TESSERACT = "https://cdn.jsdelivr.net/npm/tesseract.js@5.1.1/dist/tesseract.min.js";

// Languages a bill can be read in: code, its own name, Tesseract language pack.
const BILL_LANGS = [
  ["en", "English", "eng"], ["hi", "हिन्दी", "hin"], ["bn", "বাংলা", "ben"], ["mr", "मराठी", "mar"], ["te", "తెలుగు", "tel"],
  ["ta", "தமிழ்", "tam"], ["gu", "ગુજરાતી", "guj"], ["ur", "اردو", "urd"], ["kn", "ಕನ್ನಡ", "kan"], ["ml", "മലയാളം", "mal"],
  ["pa", "ਪੰਜਾਬੀ", "pan"], ["or", "ଓଡ଼ିଆ", "ori"], ["as", "অসমীয়া", "asm"], ["ne", "नेपाली", "nep"], ["si", "සිංහල", "sin"],
  ["es", "Español", "spa"], ["pt", "Português", "por"], ["fr", "Français", "fra"], ["de", "Deutsch", "deu"], ["it", "Italiano", "ita"],
  ["nl", "Nederlands", "nld"], ["pl", "Polski", "pol"], ["ro", "Română", "ron"], ["tr", "Türkçe", "tur"], ["id", "Bahasa Indonesia", "ind"],
  ["ms", "Bahasa Melayu", "msa"], ["fil", "Filipino", "fil"], ["vi", "Tiếng Việt", "vie"], ["sw", "Kiswahili", "swa"], ["yo", "Yorùbá", "yor"],
  ["uz", "Oʻzbek", "uzb"], ["zh", "中文", "chi_sim"], ["ja", "日本語", "jpn"], ["ko", "한국어", "kor"], ["ar", "العربية", "ara"],
  ["fa", "فارسی", "fas"], ["ps", "پښتو", "pus"], ["he", "עברית", "heb"], ["am", "አማርኛ", "amh"], ["th", "ไทย", "tha"], ["lo", "ລາວ", "lao"],
  ["km", "ខ្មែរ", "khm"], ["my", "မြန်မာ", "mya"], ["ru", "Русский", "rus"], ["uk", "Українська", "ukr"], ["bg", "Български", "bul"],
  ["sr", "Српски", "srp"], ["kk", "Қазақ", "kaz"], ["el", "Ελληνικά", "ell"], ["ka", "ქართული", "kat"], ["hy", "Հայերեն", "hye"],
];

const Reader = (() => {
  let loading = null, worker = null, workerLangs = "";

  function load() {
    loading ||= new Promise((ok, fail) => {
      const s = document.createElement("script");
      s.src = TESSERACT; s.onload = ok;
      s.onerror = () => { loading = null; fail(Object.assign(new Error("reader"), { problem: "network" })); };
      document.head.appendChild(s);
    });
    return loading;
  }

  async function open(file) {
    try { return await createImageBitmap(file, { imageOrientation: "from-image" }); } catch { /* older Safari: use an <img> */ }
    const url = URL.createObjectURL(file);
    try { const img = new Image(); img.src = url; await img.decode(); return img; }
    catch { throw Object.assign(new Error("photo"), { problem: "photo" }); }
    finally { setTimeout(() => URL.revokeObjectURL(url), 5000); }
  }

  function canvasOf(img, longest) {
    const iw = img.width || img.naturalWidth, ih = img.height || img.naturalHeight, long = Math.max(iw, ih);
    // Small photos are enlarged a little: the reader wants letters about 30 pixels tall.
    const k = Math.min(long < 1200 ? 2 : 1, longest / long), c = document.createElement("canvas");
    c.width = Math.round(iw * k); c.height = Math.round(ih * k);
    c.getContext("2d", { willReadFrequently: true }).drawImage(img, 0, 0, c.width, c.height);
    return c;
  }

  /* The table around the paper: dark blocks at the photo's border and everything that joins them without a sharp step.
   * It is painted white, or its edge would be read as letters. A shadow on the paper is not touched: the paper's edge is the step. */
  function background(paper, gw, gh) {
    const sorted = Float32Array.from(paper).sort(), bright = sorted[(sorted.length * .8) | 0];
    const out = new Uint8Array(paper.length), todo = [];
    const add = (i) => { if (!out[i]) { out[i] = 1; todo.push(i); } };
    for (let y = 0; y < gh; y++) for (let x = 0; x < gw; x++) {
      if ((x === 0 || y === 0 || x === gw - 1 || y === gh - 1) && paper[y * gw + x] < bright * .62) add(y * gw + x);
    }
    while (todo.length) {
      const i = todo.pop(), x = i % gw, y = (i / gw) | 0;
      for (const [xx, yy] of [[x - 1, y], [x + 1, y], [x, y - 1], [x, y + 1]]) {
        const j = yy * gw + xx;
        if (xx >= 0 && yy >= 0 && xx < gw && yy < gh && paper[j] < paper[i] * 1.22 + 6 && paper[j] < bright * .8) add(j);
      }
    }
    const count = out.reduce((a, b) => a + b, 0);
    if (count > out.length * .7) return new Uint8Array(paper.length); // a dark photo, not a table: keep all of it
    const wide = Uint8Array.from(out); // one block more, for the edge itself
    out.forEach((on, i) => { if (on) for (const d of [-1, 1, -gw, gw]) if (i + d >= 0 && i + d < out.length) wide[i + d] = 1; });
    return wide;
  }

  /* Evens out shadows: every spot is compared with the paper around it, so a dark corner reads like the bright middle. */
  function flatten(c) {
    const { width: w, height: h } = c, ctx = c.getContext("2d"), im = ctx.getImageData(0, 0, w, h), d = im.data;
    const B = Math.max(8, Math.round(Math.max(w, h) / 60)), gw = Math.ceil(w / B), gh = Math.ceil(h / B);
    const grey = new Uint8ClampedArray(w * h);
    for (let i = 0, j = 0; j < grey.length; i += 4, j++) grey[j] = d[i] * .3 + d[i + 1] * .59 + d[i + 2] * .11;
    const paper = new Float32Array(gw * gh); // how bright the paper is in each block: its 85th percentile
    for (let gy = 0; gy < gh; gy++) for (let gx = 0; gx < gw; gx++) {
      const hist = new Uint16Array(32); let n = 0;
      for (let y = gy * B; y < Math.min(h, gy * B + B); y += 2) for (let x = gx * B; x < Math.min(w, gx * B + B); x += 2) { hist[grey[y * w + x] >> 3]++; n++; }
      let need = n * .15, v = 31; while (v > 0 && (need -= hist[v]) > 0) v--;
      paper[gy * gw + gx] = v * 8 + 8;
    }
    const table = background(paper, gw, gh);
    const smooth = new Float32Array(paper.length);
    for (let y = 0; y < gh; y++) for (let x = 0; x < gw; x++) {
      let s = 0, n = 0;
      for (let dy = -2; dy <= 2; dy++) for (let dx = -2; dx <= 2; dx++) { const yy = y + dy, xx = x + dx; if (yy >= 0 && xx >= 0 && yy < gh && xx < gw) { s += paper[yy * gw + xx]; n++; } }
      smooth[y * gw + x] = s / n;
    }
    for (let y = 0; y < h; y++) {
      const fy = Math.max(0, Math.min(gh - 1.001, y / B - .5)), y0 = fy | 0, ty = fy - y0, y1 = Math.min(gh - 1, y0 + 1);
      for (let x = 0; x < w; x++) {
        const fx = Math.max(0, Math.min(gw - 1.001, x / B - .5)), x0 = fx | 0, tx = fx - x0, x1 = Math.min(gw - 1, x0 + 1);
        const bg = (smooth[y0 * gw + x0] * (1 - tx) + smooth[y0 * gw + x1] * tx) * (1 - ty) + (smooth[y1 * gw + x0] * (1 - tx) + smooth[y1 * gw + x1] * tx) * ty;
        const j = y * w + x, v = table[Math.min(gh - 1, (y / B) | 0) * gw + Math.min(gw - 1, (x / B) | 0)] ? 255 : Math.max(0, Math.min(255, (grey[j] / Math.max(40, bg) - .35) * 392)), i = j * 4;
        d[i] = d[i + 1] = d[i + 2] = v;
      }
    }
    ctx.putImageData(im, 0, 0);
    return c;
  }

  /* Bills are tables. The reader may return each column by itself, so words at the same height are joined into one row. */
  function rowsOf(words) {
    const good = words.filter((w) => w.text && w.text.trim() && w.confidence > 25)
      .map((w) => ({ t: w.text.trim(), x: w.bbox.x0, y: (w.bbox.y0 + w.bbox.y1) / 2, h: w.bbox.y1 - w.bbox.y0, x1: w.bbox.x1, l: w.line }));
    if (!good.length) return [];
    const hs = good.map((w) => w.h).sort((a, b) => a - b), mid = hs[hs.length >> 1];
    // Slope of the paper, from words the reader itself put on one line.
    const slopes = [];
    const byLine = new Map(); good.forEach((w) => { if (w.l) { const a = byLine.get(w.l) || []; a.push(w); byLine.set(w.l, a); } });
    byLine.forEach((a) => { if (a.length > 1) { const p = a[0], q = a[a.length - 1]; if (q.x - p.x > mid * 4) slopes.push((q.y - p.y) / (q.x - p.x)); } });
    slopes.sort((a, b) => a - b);
    const slope = slopes.length ? slopes[slopes.length >> 1] : 0;
    good.forEach((w) => { w.y -= w.x * slope; });
    good.sort((a, b) => a.y - b.y);
    const rows = [];
    for (const w of good) {
      const row = rows.find((r) => Math.abs(r.y - w.y) < Math.max(mid, Math.min(w.h, mid * 1.6)) * .55);
      if (row) { row.words.push(w); row.y = row.words.reduce((s, q) => s + q.y, 0) / row.words.length; } else rows.push({ y: w.y, words: [w] });
    }
    rows.sort((a, b) => a.y - b.y);
    // Arabic, Urdu and Hebrew rows are read from the right: name first, then quantity and price.
    const RTL = /[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufeff]/g, LTR = /[a-z\u00c0-\u024f]/gi;
    return rows.map((r) => {
      const text = r.words.map((w) => w.t).join(""), rtl = (text.match(RTL) || []).length > (text.match(LTR) || []).length;
      return r.words.sort((a, b) => (rtl ? b.x - a.x : a.x - b.x)).map((w) => w.t).join(" ");
    });
  }

  function tidy(rows) {
    const out = rows.map((r) => r.replace(/[|_~«»“”"•·©®]+/g, " ").replace(/(\d)\s*[.]\s+(\d{2})\b/g, "$1.$2").replace(/(\d[.,]\d)[eoOcC]\b/g, "$10").replace(/^[^\p{L}\p{N}₹$€£¥₦]+/u, "").replace(/\s+/g, " ").trim())
      .filter((r) => r.length > 2 && /[\p{L}\p{N}]/u.test(r));
    // When the bill prints cents on its prices, "45000" among "120.00" and "950.00" lost its point: it is 450.00.
    const last = /(\d[\d,.]*)\D*$/, ends = out.map((r) => (/\p{L}{2}/u.test(r) ? r.match(last)?.[1] : null)).filter(Boolean);
    const cents = ends.filter((n) => /[.,]\d{2}$/.test(n)).length;
    if (cents < 3 || cents < ends.length * .6) return out;
    return out.map((r) => (/\p{L}{2}.*\s/u.test(r) ? r.replace(/\s(\d{2,5})(\d{2})$/, " $1.$2") : r));
  }

  /* The bill's rows. say(kind) reports "downloading" (language pack) or "reading". Throws {problem: photo | network}. */
  async function read(file, lang, say) {
    const pack = (BILL_LANGS.find((l) => l[0] === lang) || BILL_LANGS[0])[2], langs = pack === "eng" ? "eng" : `eng+${pack}`;
    const img = await open(file);
    const first = workerLangs !== langs;
    if (first) say("downloading");
    try {
      await load();
      if (first) {
        if (worker) await worker.terminate();
        worker = null;
        worker = await Tesseract.createWorker(langs);
        workerLangs = langs;
      }
    } catch (e) { workerLangs = ""; throw Object.assign(new Error("reader"), { problem: "network" }); }
    say("reading");
    // Page mode 6: one block of lines, the shape of a receipt. Mode 4 handles the few bills it reads badly.
    let best = [], score = -1;
    const page = flatten(canvasOf(img, 2200));
    for (const mode of ["6", "4"]) {
      await worker.setParameters({ tessedit_pageseg_mode: mode, preserve_interword_spaces: "1" });
      const data = (await worker.recognize(page)).data;
      const words = (data.lines || []).flatMap((l) => l.words.map((w) => ({ text: w.text, confidence: w.confidence, bbox: w.bbox, line: l })));
      const rows = tidy(rowsOf(words)), priced = rows.filter((r) => /\p{L}{2}/u.test(r) && /\d/.test(r)).length;
      if (priced > score) { best = rows; score = priced; }
      if (score >= 3 && data.confidence > 60) break;
    }
    return best;
  }
  async function thumb(file) {
    try { return canvasOf(await open(file), 700).toDataURL("image/jpeg", .7); } catch { return ""; }
  }
  return { read, thumb, rowsOf, tidy };
})();
