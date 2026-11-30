const CACHE_NAME = 'radio-arte-v4';
const ROUTES = ['/', '/rooms', '/radio', '/admin'];

self.addEventListener('install', e => {
  e.waitUntil(
    caches.open(CACHE_NAME).then(c => 
      Promise.all(ROUTES.map(url => 
        fetch(url, {cache: 'no-store'}).then(r => r.ok ? c.put(url, r) : null).catch(() => null)
      ))
    )
  );
  self.skipWaiting();
});

self.addEventListener('activate', e => {
  e.waitUntil(
    caches.keys().then(ns => 
      Promise.all(ns.filter(n => n !== CACHE_NAME).map(n => caches.delete(n)))
    )
  );
  self.clientsClaim();
});

self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);
  // NON cache: API, upload, WebSocket, favicon
  if (url.pathname.startsWith('/api') || 
      url.pathname.startsWith('/uploads') || 
      url.pathname.startsWith('/ws') ||
      url.pathname === '/favicon.ico') {
    return;
  }
  // Cache-first per route HTML
  if (ROUTES.includes(url.pathname) || url.pathname.endsWith('.html')) {
    e.respondWith(
      caches.match(e.request).then(r => 
        r || fetch(e.request).then(resp => {
          if (resp.ok) {
            const clone = resp.clone();
            caches.open(CACHE_NAME).then(c => c.put(e.request, clone));
          }
          return resp;
        }).catch(() => caches.match('/'))
      )
    );
  }
});