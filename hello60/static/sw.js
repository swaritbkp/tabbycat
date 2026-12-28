/* Hello60 service worker: keeps the chat's page, script, styles and fonts on the phone, so a weak hall Wi-Fi or
   a reload in a dead spot still opens the conversation. It never stores anything from /sessions or /host: answers
   and replies only ever travel live, and the page retries a turn with the same id when the network is back. */
const CACHE = "hello60-shell-v2";
const FONTS = ["/static/fonts/anek-latin.woff2", "/static/fonts/anek-rupee.woff2"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(FONTS)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

function page(url) { return url.pathname === "/" || /^\/e\/[A-Za-z0-9_-]{1,40}$/.test(url.pathname); }

self.addEventListener("fetch", (e) => {
  const req = e.request, url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== location.origin) return;
  if (url.pathname.startsWith("/static/")) {                       // versioned assets: cache first
    e.respondWith(caches.match(req).then((hit) => hit || fetch(req).then((r) => {
      if (r.ok) { const copy = r.clone(); caches.open(CACHE).then((c) => c.put(req, copy)); }
      return r;
    })));
    return;
  }
  if (req.mode === "navigate" && page(url)) {                      // the chat page: network first, then the copy
    e.respondWith((async () => {
      try {
        const r = await Promise.race([fetch(req), new Promise((_, no) => setTimeout(() => no(new Error("slow")), 5000))]);
        if (r.ok) { const copy = r.clone(); caches.open(CACHE).then((c) => c.put(url.pathname, copy)); }
        return r;
      } catch (err) {
        return (await caches.match(url.pathname)) || Response.error();
      }
    })());
  }
});
