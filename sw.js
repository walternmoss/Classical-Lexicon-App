const CACHE_NAME = "classical-lexicon-v4";
const ASSETS = [
  "./",
  "./index.html",
  "./primer.html",
  "./manifest.json",
  "./assets/icons/apple-touch-icon.png",
  "./assets/icons/icon-192.png",
  "./assets/icons/icon-512.png",
  "./assets/css/style.css?v=4",
  "./assets/js/app.js?v=3",
  "./data/config.json",
  "./data/greek_lexicon.json",
  "./data/latin_lexicon.json",
  "./data/greek_grammar_primer.md"
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(ASSETS))
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    )
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  event.respondWith(
    caches.match(event.request).then((cached) => cached || fetch(event.request))
  );
});
