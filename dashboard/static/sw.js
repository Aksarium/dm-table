// Network first so updates to the dashboard show up immediately; the cache is only a
// fallback if the table computer is briefly unreachable.
const CACHE_NAME = 'dnd-table-v4';
const ASSETS = ['/', '/static/i18n.js', '/static/i18n_game.js', '/static/i18n_player.js', '/static/i18n_dm.js',
    '/static/rules_geo.js', '/static/dashboard.js', '/static/dm_game.js', '/static/dashboard.css'];

self.addEventListener('install', (event) => {
    event.waitUntil(caches.open(CACHE_NAME).then((cache) => cache.addAll(ASSETS)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (event) => {
    event.waitUntil(
        caches.keys()
            .then((keys) => Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k))))
            .then(() => self.clients.claim())
    );
});

self.addEventListener('fetch', (event) => {
    if (event.request.method !== 'GET' || event.request.url.includes('/api/')) return;
    event.respondWith(
        fetch(event.request)
            .then((resp) => {
                const copy = resp.clone();
                caches.open(CACHE_NAME).then((cache) => cache.put(event.request, copy));
                return resp;
            })
            .catch(() => caches.match(event.request))
    );
});
