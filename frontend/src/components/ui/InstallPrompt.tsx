import { useEffect, useState } from 'react';
import { Download, Share, X } from 'lucide-react';
import { Button } from './Primitives';

interface BeforeInstallPromptEvent extends Event {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: 'accepted' | 'dismissed' }>;
}

const DISMISS_KEY = 'messora_install_dismissed_at';
const DISMISS_TTL_MS = 7 * 24 * 60 * 60 * 1000;

function isStandaloneMode(): boolean {
  if (typeof window === 'undefined') return false;
  return (
    window.matchMedia('(display-mode: standalone)').matches ||
    (window.navigator as unknown as { standalone?: boolean }).standalone === true
  );
}

function isIosSafari(): boolean {
  if (typeof navigator === 'undefined') return false;
  const ua = navigator.userAgent;
  const isIOS = /iPad|iPhone|iPod/.test(ua);
  const isWebKit = /WebKit/.test(ua) && !/CriOS|FxiOS/.test(ua);
  return isIOS && isWebKit;
}

export function InstallPrompt() {
  const [deferredPrompt, setDeferredPrompt] = useState<BeforeInstallPromptEvent | null>(null);
  const [showIosHint, setShowIosHint] = useState(false);
  const [dismissed, setDismissed] = useState(false);

  useEffect(() => {
    if (isStandaloneMode()) return;
    const saved = localStorage.getItem(DISMISS_KEY);
    if (saved && Date.now() - Number(saved) < DISMISS_TTL_MS) {
      setDismissed(true);
      return;
    }

    if (isIosSafari()) {
      setShowIosHint(true);
    }

    const handler = (e: Event) => {
      e.preventDefault();
      setDeferredPrompt(e as BeforeInstallPromptEvent);
    };
    window.addEventListener('beforeinstallprompt', handler);
    return () => window.removeEventListener('beforeinstallprompt', handler);
  }, []);

  if (dismissed || isStandaloneMode()) return null;
  if (!deferredPrompt && !showIosHint) return null;

  const dismiss = () => {
    localStorage.setItem(DISMISS_KEY, String(Date.now()));
    setDismissed(true);
  };

  const triggerInstall = async () => {
    if (!deferredPrompt) return;
    await deferredPrompt.prompt();
    const choice = await deferredPrompt.userChoice;
    if (choice.outcome === 'accepted') {
      setDeferredPrompt(null);
    } else {
      dismiss();
    }
  };

  return (
    <div
      role="status"
      aria-live="polite"
      className="fixed bottom-20 left-4 right-4 z-40 mx-auto max-w-md rounded-2xl border border-slate-300 bg-slate-50 p-4 text-slate-900 shadow-xl md:bottom-6 md:left-6 md:right-auto"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <img src="/pwa-192x192.png" alt="Messora" className="h-10 w-10 shrink-0 rounded-xl" />
          <div>
            <p className="text-sm font-extrabold text-[#0F3D2E]">Install Messora</p>
            {deferredPrompt ? (
              <p className="text-xs text-gray-600">Install Messora for faster meal passes &amp; instant alerts.</p>
            ) : (
              <p className="text-xs text-gray-600">
                Tap <Share className="inline h-3.5 w-3.5 text-[#16A34A]" /> Share →{' '}
                <strong>Add to Home Screen</strong> (unlocks push alerts on iPhone).
              </p>
            )}
          </div>
        </div>
        <button type="button" onClick={dismiss} aria-label="Dismiss install" className="text-gray-400 hover:text-gray-700">
          <X className="h-4 w-4" />
        </button>
      </div>
      {deferredPrompt && (
        <div className="mt-3 flex justify-end gap-2">
          <Button variant="ghost" className="min-h-[36px] px-3 py-1 text-xs" onClick={dismiss}>
            Later
          </Button>
          <Button className="min-h-[36px] px-4 py-1 text-xs" onClick={triggerInstall}>
            <Download className="h-3.5 w-3.5" />
            <span>Install App</span>
          </Button>
        </div>
      )}
    </div>
  );
}
