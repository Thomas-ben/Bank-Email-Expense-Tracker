/* Service worker: lets the app open instantly and work offline.
 * Strategy: serve from the cache first, refresh the cache from the network in the background.
 * Bump VERSION whenever you change any app file, so phones pick up the new files. */
const VERSION = "1.0.0";
const CACHE = "expense-tracker-" + VERSION;
const ASSETS = ["./", "./index.html", "./style.css", "./store.js", "./app.js", "./manifest.webmanifest",
  "./icons/icon-192.png", "./icons/icon-512.png", "./icons/icon-maskable-512.png", "./icons/apple-touch-icon.png"];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((c) => c.addAll(ASSETS)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k.startsWith("expense-tracker-") && k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET" || new URL(req.url).origin !== self.location.origin) return;
  event.respondWith(
    caches.open(CACHE).then(async (cache) => {
      const cached = await cache.match(req, { ignoreSearch: true });
      const fresh = fetch(req).then((res) => {
        if (res && res.ok) cache.put(req, res.clone());
        return res;
      }).catch(() => null);
      if (cached) return cached;                       // fast path; the network copy refreshes the cache for next time
      const res = await fresh;
      return res || (req.mode === "navigate" ? cache.match("./index.html") : Response.error());
    })
  );
});
