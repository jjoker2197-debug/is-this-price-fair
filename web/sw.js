/* Keeps the app's own files on the phone so it opens fast and works with a weak signal.
 * Price checks always go to the server; nothing about a bill is stored here. */
const CACHE = "pricefair-v10", MEDIA = "pricefair-media-v1";
const SHELL = ["./", "index.html", "app.css", "themes.js", "reader.js", "app.js", "manifest.webmanifest", "icon-192.png",
  "fonts/plus_jakarta_sans.ttf", "i18n/languages.json", "i18n/en.json", "media/any.webp"];

self.addEventListener("install", (e) => e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting())));
self.addEventListener("activate", (e) => e.waitUntil(
  caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE && k !== MEDIA).map((k) => caches.delete(k)))).then(() => self.clients.claim())));

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin || url.pathname.endsWith("config.json")) return;
  if (url.pathname.endsWith(".mp4")) return; // the browser streams and keeps videos itself
  if (url.pathname.endsWith(".webp")) { // photos never change under the same name: the saved copy first
    e.respondWith(caches.match(e.request).then((hit) => hit || fetch(e.request).then((res) => {
      if (res.ok) { const copy = res.clone(); caches.open(MEDIA).then((c) => c.put(e.request, copy)); }
      return res;
    })));
    return;
  }
  // Network first, so updates arrive straight away; the saved copy is the fallback when offline.
  e.respondWith(fetch(e.request).then((res) => {
    if (res.ok) { const copy = res.clone(); caches.open(CACHE).then((c) => c.put(e.request, copy)); }
    return res;
  }).catch(() => caches.match(e.request)));
});
