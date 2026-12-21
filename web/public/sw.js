// The installed app can reuse public, versioned assets. Session pages,
// private bundles, failed downloads and API calls are never cached here.
const CACHE = "coach-shell-v3";
const MAX_FILES = 64;
const LEGACY = new Set(["coach-shell-v1", "coach-shell-v2"]);
const ASSET = /^\/preview\/assets\/[\w.-]+-[\w-]{8}\.(?:js|css|woff2?|svg|webp|avif|png)$/;

self.addEventListener("install", event => event.waitUntil(self.skipWaiting()));
self.addEventListener("activate", event => {
  event.waitUntil((async () => {
    // These caches can contain signed-in HTML or an earlier failed chunk.
    // Leave other applications' caches on this origin alone.
    await Promise.all([...LEGACY].map(key => caches.delete(key)));
    await self.clients.claim();
  })());
});

function reusable(response) {
  if (!response || response.status !== 200 || response.redirected) return false;
  const control = response.headers.get("cache-control") || "";
  const vary = response.headers.get("vary") || "";
  return /\bpublic\b/i.test(control) && /\bimmutable\b/i.test(control)
    && !/\b(private|no-store|no-cache)\b/i.test(control)
    && !/cookie|authorization|\*/i.test(vary)
    && !/text\/html/i.test(response.headers.get("content-type") || "");
}

async function asset(request) {
  let cache;
  try {
    cache = await caches.open(CACHE);
    const hit = await cache.match(request);
    if (reusable(hit)) return hit;
  } catch { /* Cache Storage may be disabled. The request must still work. */ }
  const response = await fetch(request);
  if (cache && reusable(response)) {
    try {
      await cache.put(request, response.clone());
      const keys = await cache.keys();
      if (keys.length > MAX_FILES) {
        await Promise.all(keys.slice(0, keys.length - MAX_FILES).map(old => cache.delete(old)));
      }
    } catch { /* Quota is optional. */ }
  }
  return response;
}

function unavailable() {
  // No member data, return URL, tokens or scripts in the offline document.
  return new Response(`<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Reconnect to MBang AI</title>
    <style>body{color-scheme:light dark;background:Canvas;color:CanvasText;font:1rem/1.6 system-ui;margin:12vh auto;padding:0 1.5rem;max-width:32rem}h1{font-size:1.7rem;line-height:1.2}</style>
    </head><body><main><strong>MBang AI</strong><h1>We couldn’t open your workspace</h1>
    <p>Check your connection and refresh this page in a moment. If you were waiting for a result, check your recent activity before starting again.</p>
    <a href="/preview/">Open workspace</a></main></body></html>`, {
    status: 503,
    headers: {
      "Content-Type": "text/html; charset=utf-8",
      "Cache-Control": "no-store",
      "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'",
      "Referrer-Policy": "no-referrer",
    },
  });
}

self.addEventListener("fetch", event => {
  const request = event.request;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== location.origin || !url.pathname.startsWith("/preview/")) return;
  if (request.headers.has("range") || request.cache === "only-if-cached") return;
  if (request.mode === "navigate") {
    event.respondWith(fetch(request).then(response =>
      [502, 503, 504].includes(response.status) ? unavailable() : response, unavailable));
    return;
  }
  if (!url.search && ASSET.test(url.pathname) && !["reload", "no-store", "no-cache"].includes(request.cache)) {
    event.respondWith(asset(request));
  }
});
