const CACHE_NAME = "cse-deep-analyzer-v1";
self.addEventListener("install", (e) => { e.waitUntil(self.skipWaiting()); });
self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys().then((k) => Promise.all(k.filter((x) => x !== CACHE_NAME).map((x) => caches.delete(x))))
      .then(() => self.clients.claim())
  );
});
function skip(req, url) {
  if (req.method !== "GET" || url.origin !== self.location.origin) return true;
  const p = url.pathname.toLowerCase();
  return p.startsWith("/api/") || p.includes("/rest/v1/") || p.includes("/auth/v1/") || p.includes("/realtime/") || p.includes("/rpc/") || p.includes("quote") || p.includes("price") || p.includes("ticker") || p.includes("prices") || p.includes("market");
}
self.addEventListener("fetch", (e) => {
  const u = new URL(e.request.url);
  if (skip(e.request, u)) return;
  e.respondWith(
    fetch(e.request).then((r) => {
      if (r && r.status === 200 && r.type === "basic") {
        const c = r.clone();
        caches.open(CACHE_NAME).then((ca) => ca.put(e.request, c));
      }
      return r;
    }).catch(() => caches.match(e.request))
  );
});
