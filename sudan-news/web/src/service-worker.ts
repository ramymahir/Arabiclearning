/// <reference types="@sveltejs/kit" />
/// <reference no-default-lib="true"/>
/// <reference lib="esnext" />
/// <reference lib="webworker" />
// Offline Today (FR-20 v1): precache the app shell; Today page + its data stale-while-revalidate;
// story pages network-first with a cached fallback (24 h).
import { build, files, version } from '$service-worker';

const sw = self as unknown as ServiceWorkerGlobalScope;
const SHELL = `shell-${version}`;
const PAGES = 'pages-v1';
const ASSETS = [...build, ...files];

sw.addEventListener('install', (e) => {
  e.waitUntil(caches.open(SHELL).then((c) => c.addAll(ASSETS)).then(() => sw.skipWaiting()));
});

sw.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k.startsWith('shell-') && k !== SHELL).map((k) => caches.delete(k)))).then(() => sw.clients.claim()));
});

sw.addEventListener('fetch', (e) => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== sw.location.origin) return;
  if (ASSETS.includes(url.pathname)) {
    e.respondWith(caches.match(req).then((r) => r ?? fetch(req)));
    return;
  }
  const isToday = url.pathname === '/' || url.pathname === '/__data.json';
  if (isToday) {
    e.respondWith(caches.open(PAGES).then(async (cache) => {
      const cached = await cache.match(req);
      const network = fetch(req).then((res) => { if (res.ok) cache.put(req, res.clone()); return res; }).catch(() => cached);
      return cached ?? (await network) ?? Response.error();
    }));
    return;
  }
  if (url.pathname.startsWith('/story/')) {
    e.respondWith(fetch(req).then((res) => {
      if (res.ok) caches.open(PAGES).then((c) => c.put(req, res.clone()));
      return res;
    }).catch(async () => (await caches.match(req)) ?? Response.error()));
  }
});
