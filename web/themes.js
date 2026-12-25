/* The look of the app for every kind of bill: colour, photo, video and moving particles.
 * Photos and videos are in media/<theme>.webp and .mp4 (see media/credits.json). */
"use strict";

// id: [accent colour, particles]
const THEMES = {
  food: ["#ff9a4d", "steam"], grocery: ["#6fe58a", "leaf"], bike: ["#ff6a57", "spark"], car: ["#5fb0ff", "streak"],
  fuel: ["#ffc93c", "spark"], travel: ["#54d2ff", "streak"], hotel: ["#ecbf77", "glint"], health: ["#46e3c9", "pulse"],
  electronics: ["#a394ff", "bit"], appliance: ["#7fd0ff", "snow"], home: ["#ffb844", "spark"], build: ["#f8a95b", "dust"],
  utility: ["#ffe45c", "bit"], fashion: ["#ff86bf", "glint"], beauty: ["#ffa6d3", "glint"], jewellery: ["#ffd877", "glint"],
  furniture: ["#e2b38a", "dust"], education: ["#8dbaff", "dust"], event: ["#ff7edc", "confetti"], fun: ["#c08cff", "confetti"],
  pets: ["#ffb07a", "dust"], farm: ["#a6e65a", "leaf"], courier: ["#ffbd6e", "streak"], office: ["#adc1e0", "dust"],
  rent: ["#7ae2db", "glint"], any: ["#b6ff00", "dust"],
};
const THEME_IDS = Object.keys(THEMES);
const calm = matchMedia("(prefers-reduced-motion: reduce)");
/* Light mode for slow phones: photos only, no blur, no moving particles. It turns itself on when the phone cannot keep up. */
const Lite = {
  get on() { return document.body.classList.contains("lite"); },
  start() {
    document.body.classList.add("lite");
    try { localStorage.setItem("pf_lite", String(Date.now())); } catch { /* decided again next time */ }
    document.querySelectorAll("#scene video").forEach((v) => { v.pause(); v.remove(); });
  },
};
try { if (Date.now() - (+localStorage.getItem("pf_lite") || 0) < 30 * 864e5) document.body.classList.add("lite"); } catch { /* full look */ }

const Scene = (() => {
  const root = document.getElementById("scene");
  let current = null, layer = null;

  function saveData() { const c = navigator.connection; return !!c && (c.saveData || /2g/.test(c.effectiveType || "")); }

  async function addVideo(id, into) {
    if (calm.matches || Lite.on || saveData()) return;
    const v = document.createElement("video");
    v.muted = true; v.loop = true; v.playsInline = true; v.preload = "auto";
    v.setAttribute("muted", ""); v.setAttribute("playsinline", ""); v.tabIndex = -1;
    v.onplaying = () => v.classList.add("on");
    v.src = `media/${id}.mp4`;
    if (window.PriceFairNative) { // inside the Android app, files can only be read whole, and a loop needs to go back
      try { v.src = URL.createObjectURL(await (await fetch(v.src)).blob()); } catch { return; }
      if (into !== layer) return URL.revokeObjectURL(v.src);
    }
    into.appendChild(v);
    v.play().catch(() => { /* low-power mode refuses video: the photo stays, gently moving */ });
  }

  function set(id) {
    if (!THEMES[id]) id = "any";
    if (id === current) return;
    current = id;
    const [accent, kind] = THEMES[id];
    const rgb = [1, 3, 5].map((i) => parseInt(accent.slice(i, i + 2), 16));
    document.documentElement.style.setProperty("--accent", accent);
    document.documentElement.style.setProperty("--glow", rgb.join(", "));
    document.body.dataset.theme = id;
    const next = document.createElement("div"), old = layer;
    next.className = "layer";
    const img = new Image();
    img.alt = ""; img.src = `media/${id}.webp`;
    next.appendChild(img);
    root.insertBefore(next, document.getElementById("dust"));
    layer = next;
    const show = () => {
      if (layer !== next) return next.remove(); // another theme was chosen meanwhile
      next.classList.add("on");
      if (old) { old.classList.remove("on"); setTimeout(() => old.remove(), 1200); }
      addVideo(id, next);
    };
    (img.decode ? img.decode() : Promise.resolve()).then(show, show);
    Dust.set(kind, rgb);
  }
  document.addEventListener("visibilitychange", () => {
    const v = layer && layer.querySelector("video");
    if (v) document.hidden ? v.pause() : v.play().catch(() => {});
  });
  return { set, get id() { return current; } };
})();

// Light particles over the scene: steam over food, sparks over a workshop, confetti over a party.
const Dust = (() => {
  const c = document.getElementById("dust"), x = c.getContext("2d");
  const KIND = { // count, speed x, speed y, size, wobble
    steam: [14, 0, -26, 60, 14], leaf: [16, 12, 24, 9, 30], spark: [30, 8, -70, 2.2, 26], streak: [16, -420, 0, 1.6, 0],
    glint: [30, 0, -7, 2.6, 6], pulse: [18, 0, -20, 8, 8], bit: [26, 0, -34, 3, 0], snow: [34, 6, 28, 2.6, 16],
    dust: [28, 5, -9, 2, 14], confetti: [34, 4, 52, 6, 34],
  };
  let kind = "dust", rgb = [255, 255, 255], bits = [], w = 0, h = 0, last = 0, on = false, slow = 0, seen = 0;
  const rnd = (a, b) => a + Math.random() * (b - a);
  const make = (anywhere) => {
    const [, vx, vy, size] = KIND[kind];
    return { x: rnd(0, w), y: anywhere ? rnd(0, h) : vy < 0 ? h + 30 : vy > 0 ? -30 : rnd(0, h), vx: vx * rnd(.6, 1.4), vy: vy * rnd(.6, 1.4),
      s: size * rnd(.5, 1.3), t: rnd(0, 9), a: rnd(.25, .8), hue: rnd(0, 360) };
  };
  function size() {
    const d = Math.min(2, devicePixelRatio || 1);
    w = innerWidth; h = innerHeight * .8; c.width = w * d; c.height = innerHeight * d; x.setTransform(d, 0, 0, d, 0, 0);
  }
  function draw(p) {
    const fade = Math.min(1, p.y / 80, (h - p.y) / 160), a = Math.max(0, p.a * fade), col = (k) => `rgba(${rgb},${a * k})`;
    x.save(); x.translate(p.x, p.y);
    if (kind === "steam") {
      const g = x.createRadialGradient(0, 0, 0, 0, 0, p.s); g.addColorStop(0, `rgba(255,255,255,${a * .13})`); g.addColorStop(1, "rgba(255,255,255,0)");
      x.fillStyle = g; x.beginPath(); x.arc(0, 0, p.s, 0, 7); x.fill();
    } else if (kind === "leaf") { x.rotate(p.t); x.fillStyle = col(.75); x.beginPath(); x.ellipse(0, 0, p.s, p.s * .42, 0, 0, 7); x.fill(); }
    else if (kind === "streak") { const g = x.createLinearGradient(0, 0, 130, 0); g.addColorStop(0, col(.8)); g.addColorStop(1, col(0)); x.fillStyle = g; x.fillRect(0, 0, 130, p.s); }
    else if (kind === "pulse") { x.fillStyle = col(.5); const s = p.s; x.fillRect(-s / 6, -s / 2, s / 3, s); x.fillRect(-s / 2, -s / 6, s, s / 3); }
    else if (kind === "bit") { x.fillStyle = col(.7); x.fillRect(0, 0, p.s, p.s * 3); }
    else if (kind === "confetti") { x.rotate(p.t * 1.5); x.fillStyle = `hsla(${p.hue},95%,68%,${a})`; x.fillRect(-p.s / 2, -p.s / 4, p.s, p.s / 2); }
    else if (kind === "glint") { const k = Math.abs(Math.sin(p.t * 1.4)); x.fillStyle = col(k); x.beginPath(); const s = p.s * (1 + k * 1.6);
      x.moveTo(0, -s); x.quadraticCurveTo(0, 0, s, 0); x.quadraticCurveTo(0, 0, 0, s); x.quadraticCurveTo(0, 0, -s, 0); x.quadraticCurveTo(0, 0, 0, -s); x.fill(); }
    else { x.fillStyle = col(.75); x.beginPath(); x.arc(0, 0, p.s, 0, 7); x.fill(); }
    x.restore();
  }
  function frame(now) {
    if (!on) return;
    requestAnimationFrame(frame);
    if (now - last < 32 || document.hidden) return; // about 30 pictures a second is plenty and saves battery
    const gap = now - last, dt = Math.min(.1, gap / 1000); last = now;
    if (gap < 2000 && ++seen > 45) { // after the busy first second and a half: is the phone keeping up?
      slow += gap > 85 ? 1 : -.5; if (slow < 0) slow = 0;
      if (slow > 25) { on = false; x.clearRect(0, 0, w, innerHeight); Lite.start(); return; }
    }
    x.clearRect(0, 0, w, innerHeight);
    const wob = KIND[kind][4];
    bits.forEach((p, i) => {
      p.t += dt; p.x += (p.vx + Math.sin(p.t * 1.3) * wob) * dt; p.y += p.vy * dt;
      if (p.y < -70 || p.y > h + 70 || p.x < -160 || p.x > w + 160) { bits[i] = make(false); if (p.vx < -200) bits[i].x = w + 20; }
      else draw(p);
    });
  }
  addEventListener("resize", size);
  return { set(k, colour) {
    if (calm.matches || Lite.on) return;
    if (!w) size();
    kind = k; rgb = colour; bits = Array.from({ length: KIND[k][0] }, () => make(true));
    if (!on) { on = true; requestAnimationFrame(frame); }
  } };
})();
