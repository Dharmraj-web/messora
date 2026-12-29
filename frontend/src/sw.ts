/// <reference lib="webworker" />
import { clientsClaim } from 'workbox-core';
import { ExpirationPlugin } from 'workbox-expiration';
import { cleanupOutdatedCaches, precacheAndRoute } from 'workbox-precaching';
import { registerRoute } from 'workbox-routing';
import { CacheFirst, NetworkFirst, NetworkOnly, StaleWhileRevalidate } from 'workbox-strategies';

declare const self: ServiceWorkerGlobalScope & {
  __WB_MANIFEST: Array<{ url: string; revision: string | null }>;
};

clientsClaim();
cleanupOutdatedCaches();
precacheAndRoute(self.__WB_MANIFEST);

// Controlled update message from SwUpdateToast
self.addEventListener('message', (event) => {
  if (event.data && event.data.type === 'SKIP_WAITING') {
    self.skipWaiting();
  }
});

// 1. STRICT ONLINE-ONLY SECURITY ROUTES (all mutations + sensitive GETs)
for (const method of ['POST', 'PUT', 'PATCH', 'DELETE'] as const) {
  registerRoute(({ url }) => url.pathname.startsWith('/api/'), new NetworkOnly(), method);
}

registerRoute(
  ({ url }) =>
    url.pathname.startsWith('/api/v1/auth/') ||
    url.pathname.startsWith('/api/v1/payments/') ||
    url.pathname.startsWith('/api/v1/student/passes') ||
    url.pathname.startsWith('/api/v1/passes') ||
    url.pathname.startsWith('/api/v1/student/subscriptions') ||
    url.pathname.startsWith('/api/v1/student/payments') ||
    url.pathname.startsWith('/api/v1/student/budget') ||
    url.pathname.startsWith('/api/v1/notifications') ||
    url.pathname.startsWith('/api/v1/owner/') ||
    url.pathname.startsWith('/api/v1/admin/') ||
    url.pathname.startsWith('/api/v1/media/'),
  new NetworkOnly(),
  'GET'
);

// 2. Public Marketplace Browse (NetworkFirst with short 4s timeout & bounded cache)
registerRoute(
  ({ url }) =>
    url.pathname.startsWith('/api/v1/marketplace/messes') ||
    url.pathname === '/api/v1/messes' ||
    (url.pathname.startsWith('/api/v1/messes/') && url.pathname.endsWith('/menu/today')),
  new NetworkFirst({
    cacheName: 'messora-marketplace-v1',
    networkTimeoutSeconds: 4,
    plugins: [
      new ExpirationPlugin({
        maxEntries: 40,
        maxAgeSeconds: 24 * 60 * 60,
      }),
    ],
  }),
  'GET'
);

// 3. Images & Thumbnails (StaleWhileRevalidate with bounded entries)
registerRoute(
  ({ request, url }) =>
    request.destination === 'image' || url.pathname.startsWith('/uploads/'),
  new StaleWhileRevalidate({
    cacheName: 'messora-images-v1',
    plugins: [
      new ExpirationPlugin({
        maxEntries: 80,
        maxAgeSeconds: 7 * 24 * 60 * 60,
      }),
    ],
  }),
  'GET'
);

// 4. Google Fonts stylesheets/assets
registerRoute(
  ({ url }) => url.origin === 'https://fonts.googleapis.com' || url.origin === 'https://fonts.gstatic.com',
  new CacheFirst({
    cacheName: 'messora-fonts-v1',
    plugins: [
      new ExpirationPlugin({
        maxEntries: 20,
        maxAgeSeconds: 30 * 24 * 60 * 60,
      }),
    ],
  }),
  'GET'
);

// 5. Navigation fallback when offline & uncached
registerRoute(
  ({ request }) => request.mode === 'navigate',
  async (params) => {
    try {
      return await new NetworkFirst({
        cacheName: 'messora-pages-v1',
        networkTimeoutSeconds: 4,
      }).handle(params);
    } catch {
      const cachedHome = await caches.match('/index.html');
      if (cachedHome) return cachedHome;
      return Response.redirect('/offline', 302);
    }
  }
);

// 6. Web Push Notifications & Safe Same-Origin Deep Linking
self.addEventListener('push', (event) => {
  if (!event.data) return;
  let data: { title?: string; body?: string; action_url?: string; tag?: string; icon?: string } = {};
  try {
    data = event.data.json();
  } catch {
    data = { title: 'Messora', body: event.data.text() };
  }

  const title = data.title || 'Messora Update';
  const options: NotificationOptions = {
    body: data.body || '',
    icon: data.icon || '/pwa-192x192.png',
    badge: '/pwa-192x192.png',
    tag: data.tag || 'messora-general',
    data: { action_url: data.action_url || '/' },
  };
  event.waitUntil(self.registration.showNotification(title, options));
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const rawUrl = String(event.notification.data?.action_url || '/');
  // Prevent open redirects: strictly allow same-origin relative paths
  const safePath = rawUrl.startsWith('/') && !rawUrl.startsWith('//') ? rawUrl : '/';

  event.waitUntil(
    self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((clients) => {
      for (const client of clients) {
        if ('focus' in client) {
          client.focus();
          if ('navigate' in client) {
            return (client as WindowClient).navigate(safePath);
          }
          return client;
        }
      }
      return self.clients.openWindow(safePath);
    })
  );
});
