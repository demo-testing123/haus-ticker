// Erst Netz, dann Speicher: online immer aktuell, offline der letzte Stand.
const SPEICHER = "haus-ticker-1";
const GERUEST = ["./", "index.html", "app.css", "app.js", "manifest.webmanifest", "icon-192.png", "icon-512.png", "data/haeuser.json", "data/plaene.json"];
self.addEventListener("install", e => e.waitUntil(caches.open(SPEICHER).then(c => c.addAll(GERUEST)).then(() => self.skipWaiting())));
self.addEventListener("activate", e => e.waitUntil(caches.keys().then(k => Promise.all(k.filter(n => n.startsWith("haus-ticker-") && n !== SPEICHER).map(n => caches.delete(n)))).then(() => self.clients.claim())));
self.addEventListener("fetch", e => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin) return;
  e.respondWith((async () => {
    const c = await caches.open(SPEICHER);
    try {
      const a = await fetch(e.request);
      if (a.ok) c.put(e.request, a.clone());
      return a;
    } catch (f) {
      const alt = await c.match(e.request, { ignoreSearch: true }) || (e.request.mode === "navigate" && await c.match("index.html"));
      if (alt) return alt;
      throw f;
    }
  })());
});
