// Service worker NEORYS (lot S5) : garde l'APPLICATION (pages, scripts, styles, lecteur de capsules) pour l'ouvrir
// sans réseau. Les DONNÉES de l'élève ne passent pas par ici : elles sont rangées par élève dans IndexedDB
// (frontend/src/offline), ce qui sépare les élèves d'un téléphone partagé.
//
// Stratégie : réseau d'abord (toujours la dernière version quand le réseau est là), copie gardée sinon. Les fichiers
// /assets/ de la version construite portent une empreinte dans leur nom : ceux-là sont servis depuis la copie.

const CACHE = "neorys-app-v1";
const SHELL = ["/", "/manifest.webmanifest", "/capsules/lecteur.html", "/icons/icon-192.png"];
const NETWORK_TIMEOUT_MS = 4000;

self.addEventListener("install", (event) => {
  event.waitUntil(
    (async () => {
      const cache = await caches.open(CACHE);
      await cache.addAll(SHELL).catch(() => undefined);
      // Les scripts et styles de la page d'accueil, pour un premier lancement hors connexion.
      try {
        const html = await (await fetch("/", { cache: "no-store" })).text();
        const assets = [...html.matchAll(/(?:src|href)="(\/[^"]+\.(?:js|css|tsx?))"/g)].map((m) => m[1]);
        await cache.addAll(assets);
      } catch {
        /* hors ligne pendant l'installation : la copie se fera à la prochaine visite */
      }
      await self.skipWaiting();
    })(),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      for (const key of await caches.keys()) if (key !== CACHE) await caches.delete(key);
      await self.clients.claim();
    })(),
  );
});

async function networkFirst(request, fallbackUrl) {
  const cache = await caches.open(CACHE);
  try {
    const response = await Promise.race([
      fetch(request),
      new Promise((_, reject) => setTimeout(() => reject(new Error("timeout")), NETWORK_TIMEOUT_MS)),
    ]);
    if (response.ok) await cache.put(fallbackUrl ?? request, response.clone());
    return response;
  } catch {
    const copy = (await cache.match(fallbackUrl ?? request, { ignoreSearch: !!fallbackUrl })) ?? (await cache.match(request));
    if (copy) return copy;
    throw new Error("offline");
  }
}

async function cacheFirst(request) {
  const cache = await caches.open(CACHE);
  const copy = await cache.match(request);
  if (copy) return copy;
  const response = await fetch(request);
  if (response.ok) await cache.put(request, response.clone());
  return response;
}

self.addEventListener("fetch", (event) => {
  const req = event.request;
  const url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== self.location.origin) return;
  // API : jamais ici (données par élève dans IndexedDB).
  if (url.pathname.startsWith("/api/")) return;
  if (req.mode === "navigate") {
    event.respondWith(networkFirst(req, "/"));
  } else if (url.pathname.startsWith("/assets/")) {
    event.respondWith(cacheFirst(req));
  } else {
    event.respondWith(networkFirst(req));
  }
});
