import { useEffect, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { registerSW } from 'virtual:pwa-register';

export function SwUpdateToast() {
  const [needRefresh, setNeedRefresh] = useState(false);
  const [updateFn, setUpdateFn] = useState<((reloadPage?: boolean) => Promise<void>) | null>(null);

  useEffect(() => {
    if (!('serviceWorker' in navigator)) return;
    const updateSW = registerSW({
      onNeedRefresh() {
        setNeedRefresh(true);
      },
    });
    setUpdateFn(() => updateSW);
  }, []);

  if (!needRefresh) return null;

  return (
    <div
      role="status"
      aria-live="polite"
      className="fixed bottom-20 left-1/2 z-50 flex -translate-x-1/2 items-center gap-3 rounded-2xl border border-emerald-300 bg-emerald-50 px-4 py-3 text-xs font-semibold text-[#0F3D2E] shadow-xl md:bottom-6"
    >
      <span>New version of Messora available</span>
      <button
        type="button"
        onClick={() => updateFn?.(true)}
        className="inline-flex min-h-[38px] items-center gap-1 rounded-xl bg-[#15803D] px-3 py-1.5 text-xs font-bold text-white hover:bg-[#0F3D2E]"
      >
        <RefreshCw className="h-3.5 w-3.5" />
        <span>Tap to refresh</span>
      </button>
    </div>
  );
}
