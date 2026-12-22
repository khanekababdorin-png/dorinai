/* DORIN AI service worker.
   Security rule: business pages and data are NEVER cached on the device.
   Only static files (CSS, JS, font, icons) and the offline page are cached. */
var CACHE = "dorin-static-v16-__ASSETS__";   // T-041: __ASSETS__ = hash of app.css + app.js, filled in by the view
                                              // (apps/core/views.service_worker) so every deploy installs a new worker
var PRECACHE = ["/offline/"];

function isVersioned(url) {      // T-071: content-hashed static URL (safe to serve from the cache forever)
  return /(^|&)v=[0-9a-f]{6,}/.test(url.search.slice(1)) || /\.[0-9a-f]{12}\.[a-z0-9]+$/i.test(url.pathname);
}

self.addEventListener("install", function (e) {
  e.waitUntil(caches.open(CACHE).then(function (c) { return c.addAll(PRECACHE); }).then(function () { return self.skipWaiting(); }));
});

self.addEventListener("activate", function (e) {
  e.waitUntil(caches.keys().then(function (keys) {
    return Promise.all(keys.filter(function (k) { return k !== CACHE; }).map(function (k) { return caches.delete(k); }));
  }).then(function () { return self.clients.claim(); }));
});

self.addEventListener("fetch", function (e) {
  var req = e.request;
  if (req.method !== "GET") return;
  var url = new URL(req.url);
  if (url.origin !== location.origin) return;

  if (req.mode === "navigate") {
    // Always from the network; offline page only when there is no connection.
    e.respondWith(fetch(req).catch(function () { return caches.match("/offline/"); }));
    return;
  }
  if (url.pathname.indexOf("/static/") === 0 && isVersioned(url)) {
    // T-071: a versioned file (?v=<hash>, or a hashed production name like app.3f2a1b9c0d4e.css) never changes
    // under the same URL: served from the device cache without asking the network. A deploy changes the hash →
    // new URL → fetched once; the new worker (new CACHE name) deletes the old cache on activate.
    e.respondWith(caches.open(CACHE).then(function (c) {
      return c.match(req).then(function (hit) {
        return hit || fetch(req).then(function (res) { if (res.ok) { c.put(req, res.clone()); } return res; });
      });
    }));
    return;
  }
  if (url.pathname.indexOf("/static/") === 0) {
    // Network first so updates are visible immediately; the cache is only an offline fallback.
    e.respondWith(fetch(req).then(function (res) {
      if (res.ok) { var copy = res.clone(); caches.open(CACHE).then(function (c) { c.put(req, copy); }); }
      return res;
    }).catch(function () { return caches.match(req); }));
  }
});
