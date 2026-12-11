/* NetGainZ service worker.
 *
 * Two jobs, and deliberately nothing else:
 *
 * 1. Reminders. The server sends a push with NO content — only "something is
 *    waiting". This worker then fetches the text over the owner's own login and
 *    shows it. Names and amounts never travel through Google's or Apple's push
 *    servers.
 *
 * 2. A plain "you are offline" page when the network is unreachable.
 *
 * It does NOT cache the app or its data. Every figure on screen comes from the
 * server every time: a finance app that shows yesterday's numbers from a cache
 * is worse than one that says it is offline.
 */

const CACHE = "ng-offline-v1";
const OFFLINE = "/offline.html";

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(CACHE)
      .then((cache) => cache.add(OFFLINE))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      for (const key of await caches.keys()) {
        if (key !== CACHE) await caches.delete(key);
      }
      await self.clients.claim();
    })()
  );
});

// Page loads only: straight to the network, the offline page if that fails.
self.addEventListener("fetch", (event) => {
  if (event.request.mode !== "navigate") return;
  event.respondWith(fetch(event.request).catch(() => caches.match(OFFLINE)));
});

async function showLatest() {
  let items = [];
  try {
    const res = await fetch("/api/push?what=latest", { credentials: "include", cache: "no-store" });
    if (res.ok) {
      const body = await res.json();
      if (body && Array.isArray(body.items)) items = body.items;
    }
  } catch {
    // Signed out or offline: fall through to the plain line below.
  }

  // A push must always show something (iPhone withdraws permission otherwise),
  // so with nothing to fetch it says only that something is waiting.
  if (items.length === 0) {
    items = [
      {
        name: "ng-waiting",
        title: "NetGainZ",
        body: "You have new reminders. Open the app to see them.",
        url: "/dashboard",
      },
    ];
  }

  await Promise.all(
    items.slice(0, 3).map((item) =>
      self.registration.showNotification(item.title || "NetGainZ", {
        body: item.body || "",
        // Same reminder, same tag: a second push replaces it instead of stacking.
        tag: item.name || "ng",
        icon: "/icons/icon-192.png",
        badge: "/icons/badge-96.png",
        data: { url: item.url || "/dashboard" },
      })
    )
  );
}

self.addEventListener("push", (event) => {
  event.waitUntil(showLatest());
});

// Tapping a reminder opens the screen it is about, in the app if it is open.
self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = (event.notification.data && event.notification.data.url) || "/dashboard";
  event.waitUntil(
    (async () => {
      const windows = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
      for (const client of windows) {
        if ("focus" in client) {
          await client.focus();
          if ("navigate" in client) await client.navigate(url);
          return;
        }
      }
      await self.clients.openWindow(url);
    })()
  );
});
