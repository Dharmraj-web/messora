import { useEffect, useState } from 'react';
import { API_BASE_URL } from '../lib/api';

type Listener = (online: boolean) => void;
const listeners = new Set<Listener>();
let currentOnline: boolean = typeof navigator !== 'undefined' ? navigator.onLine : true;
let probeTimer: number | null = null;

function setGlobalOnline(next: boolean) {
  if (currentOnline === next) return;
  currentOnline = next;
  listeners.forEach((fn) => fn(next));
}

export async function probeBackendHealth(): Promise<boolean> {
  if (typeof navigator !== 'undefined' && !navigator.onLine) {
    setGlobalOnline(false);
    return false;
  }
  const ctrl = new AbortController();
  const t = window.setTimeout(() => ctrl.abort(), 3500);
  try {
    const res = await fetch(`${API_BASE_URL}/health`, {
      method: 'GET',
      cache: 'no-store',
      signal: ctrl.signal,
    });
    const ok = res.ok;
    setGlobalOnline(ok);
    return ok;
  } catch {
    setGlobalOnline(false);
    return false;
  } finally {
    window.clearTimeout(t);
  }
}

export function reportNetworkFailure() {
  if (probeTimer !== null) return;
  probeTimer = window.setTimeout(() => {
    probeTimer = null;
    void probeBackendHealth();
  }, 400);
}

export function reportNetworkSuccess() {
  if (!currentOnline) {
    setGlobalOnline(true);
  }
}

export function useNetworkStatus(): boolean {
  const [online, setOnline] = useState<boolean>(currentOnline);

  useEffect(() => {
    listeners.add(setOnline);
    const onBrowserOnline = () => {
      void probeBackendHealth();
    };
    const onBrowserOffline = () => {
      setGlobalOnline(false);
    };
    window.addEventListener('online', onBrowserOnline);
    window.addEventListener('offline', onBrowserOffline);
    return () => {
      listeners.delete(setOnline);
      window.removeEventListener('online', onBrowserOnline);
      window.removeEventListener('offline', onBrowserOffline);
    };
  }, []);

  return online;
}
