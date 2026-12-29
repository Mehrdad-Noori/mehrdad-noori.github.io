// Only used by browsers that opened /fix. They may still store a wrong redirect from Dec 29, 2026,
// so they ask the server for this site's pages instead of their stored copy. Retires itself in 2028.
const END = Date.UTC(2028, 0, 1);
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", (e) => {
  if (e.request.mode !== "navigate" || e.request.method !== "GET") return;
  if (Date.now() > END) {
    e.waitUntil(self.registration.unregister());
    return;
  }
  e.respondWith(fetch(e.request.url, { cache: "reload", redirect: "manual" }));
});
