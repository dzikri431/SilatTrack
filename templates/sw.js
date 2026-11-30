// Service Worker for SilatTrack PWA
const CACHE_NAME = 'silattrack-pwa-v1';
const OFFLINE_URLS = [
  '/',
  '/static/manifest.json',
  '/static/icons/icon-192x192.png',
  '/static/icons/icon-512x512.png'
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => {
      return cache.addAll(OFFLINE_URLS).catch((err) => {
        console.warn('SilatTrack PWA cache install warn:', err);
      });
    })
  );
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((cacheNames) => {
      return Promise.all(
        cacheNames.map((name) => {
          if (name !== CACHE_NAME) {
            return caches.delete(name);
          }
        })
      );
    })
  );
  self.clients.claim();
});

// Network-first with cache fallback strategy
self.addEventListener('fetch', (event) => {
  // Hanya handle GET requests
  if (event.request.method !== 'GET') return;

  const url = new URL(event.request.url);

  // PENTING: Untuk navigasi halaman HTML (pindah menu/fitur), biarkan browser langsung menangani via jaringan secara instan!
  // Mencegah delay/loading lambat saat klik menu/fitur.
  if (event.request.mode === 'navigate' || (event.request.headers.get('accept') && event.request.headers.get('accept').includes('text/html'))) {
    return;
  }

  // Jangan tangani admin, live scanner, dll
  if (url.pathname.startsWith('/admin') || url.pathname.includes('/scanner/')) {
    return;
  }

  // Hanya tangani asset statis (gambar, css, js) dengan Cache-first strategy untuk kecepatan maksimal
  if (url.pathname.startsWith('/static/') || url.pathname.startsWith('/media/')) {
    event.respondWith(
      caches.match(event.request).then((cachedResponse) => {
        if (cachedResponse) {
          // Return dari cache langsung (0 milidetik!)
          return cachedResponse;
        }
        return fetch(event.request).then((networkResponse) => {
          if (networkResponse && networkResponse.status === 200) {
            const responseToCache = networkResponse.clone();
            caches.open(CACHE_NAME).then((cache) => {
              cache.put(event.request, responseToCache);
            });
          }
          return networkResponse;
        });
      })
    );
  }
});
