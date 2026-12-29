import { apiRequest } from '../lib/api';

function urlBase64ToUint8Array(base64String: string): Uint8Array {
  const padding = '='.repeat((4 - (base64String.length % 4)) % 4);
  const base64 = (base64String + padding).replace(/-/g, '+').replace(/_/g, '/');
  const rawData = window.atob(base64);
  const outputArray = new Uint8Array(rawData.length);
  for (let i = 0; i < rawData.length; ++i) {
    outputArray[i] = rawData.charCodeAt(i);
  }
  return outputArray;
}

export function isPushSupported(): boolean {
  return (
    typeof window !== 'undefined' &&
    'serviceWorker' in navigator &&
    'PushManager' in window &&
    'Notification' in window
  );
}

export async function enableBrowserPush(): Promise<'granted' | 'denied' | 'unsupported' | 'missing_vapid'> {
  if (!isPushSupported()) return 'unsupported';
  const vapidPublic = import.meta.env.VITE_VAPID_PUBLIC_KEY?.trim();
  if (!vapidPublic) {
    const perm = await Notification.requestPermission();
    return perm === 'granted' ? 'missing_vapid' : 'denied';
  }

  const permission = await Notification.requestPermission();
  if (permission !== 'granted') return 'denied';

  const reg = await navigator.serviceWorker.ready;
  let sub = await reg.pushManager.getSubscription();
  if (!sub) {
    const keyBytes = urlBase64ToUint8Array(vapidPublic);
    sub = await reg.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: keyBytes.buffer as ArrayBuffer,
    });
  }

  const json = sub.toJSON();
  if (json.endpoint && json.keys?.p256dh && json.keys?.auth) {
    await apiRequest('/notifications/push-subscribe', {
      method: 'POST',
      body: JSON.stringify({
        endpoint: json.endpoint,
        p256dh: json.keys.p256dh,
        auth: json.keys.auth,
        user_agent: navigator.userAgent.slice(0, 240),
      }),
    });
  }
  return 'granted';
}
