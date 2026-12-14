const V = "ppv-shell-2";
self.addEventListener("install", (event) => {
  event.waitUntil((async () => {
    const cache = await caches.open(V);
    await cache.addAll(["/", "/baley.png", "/icon.svg", "/manifest.webmanifest", "/192.png", "/512.png"]);
    const html = await (await cache.match("/")).text();
    const assets = [...html.matchAll(/(?:src|href)="(\/assets\/[^"]+)"/g)].map(match=>match[1]);
    await cache.addAll(assets);
    await self.skipWaiting();
  })());
});
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", (e) => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== location.origin ||
      !/^\/(assets\/|$|icon\.svg$|baley\.png$|192\.png$|512\.png$|manifest\.webmanifest$)/.test(u.pathname)) return;
  e.respondWith(fetch(e.request).then((response) => {
    if (response.ok) {
      const copy=response.clone();
      caches.open(V).then(c=>c.put(e.request,copy));
    }
    return response;
  }).catch(async () => (await caches.match(e.request)) || Response.error()));
});
