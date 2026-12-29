import React, { createContext, useCallback, useContext, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { AlertCircle, AlertTriangle, CheckCircle2, Info, X } from 'lucide-react';
import { TACTILE_SPRING } from '../lib/motion';

export type ToastTone = 'success' | 'error' | 'info' | 'warning';

export interface ToastAction {
  label: string;
  onClick: () => void;
}

interface ToastItem {
  id: number;
  tone: ToastTone;
  message: string;
  action?: ToastAction;
}

interface ToastContextValue {
  showToast: (message: string, tone?: ToastTone, action?: ToastAction) => void;
}

const ToastContext = createContext<ToastContextValue | null>(null);

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([]);

  const dismiss = useCallback((id: number) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const showToast = useCallback((message: string, tone: ToastTone = 'info', action?: ToastAction) => {
    const id = Date.now() + Math.floor(Math.random() * 1000);
    setToasts((prev) => [...prev.slice(-3), { id, tone, message, action }]);
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 4500);
  }, []);

  const toneStyles: Record<ToastTone, string> = {
    success: 'border-emerald-300 bg-emerald-50/95 text-[#0F3D2E]',
    info: 'border-slate-300 bg-slate-50/95 text-slate-900',
    warning: 'border-amber-300 bg-amber-50/95 text-amber-950',
    error: 'border-red-300 bg-red-50/95 text-red-950',
  };

  return (
    <ToastContext.Provider value={{ showToast }}>
      {children}
      <div
        aria-live="polite"
        aria-atomic="false"
        className="pointer-events-none fixed bottom-20 right-4 z-[70] flex w-[calc(100%-2rem)] max-w-sm flex-col gap-2 md:bottom-6"
      >
        <AnimatePresence mode="popLayout">
          {toasts.map((t) => (
            <motion.div
              key={t.id}
              layout
              role="status"
              initial={{ opacity: 0, x: 48, scale: 0.94 }}
              animate={{ opacity: 1, x: 0, scale: 1 }}
              exit={{ opacity: 0, x: 80, scale: 0.92 }}
              transition={TACTILE_SPRING}
              drag="x"
              dragConstraints={{ left: -20, right: 140 }}
              dragElastic={0.35}
              onDragEnd={(_, info) => {
                if (info.offset.x > 64 || info.velocity.x > 300) {
                  dismiss(t.id);
                }
              }}
              className={`pointer-events-auto flex cursor-grab items-start gap-2.5 rounded-2xl border px-4 py-3 text-sm font-medium shadow-lg backdrop-blur-md active:cursor-grabbing ${toneStyles[t.tone]}`}
            >
              {t.tone === 'success' && <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-[#15803D]" />}
              {t.tone === 'error' && <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-700" />}
              {t.tone === 'warning' && <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-800" />}
              {t.tone === 'info' && <Info className="mt-0.5 h-4 w-4 shrink-0 text-slate-700" />}
              <div className="min-w-0 flex-1">
                <p className="leading-snug">{t.message}</p>
                {t.action && (
                  <button
                    type="button"
                    onClick={() => {
                      t.action?.onClick();
                      dismiss(t.id);
                    }}
                    className="mt-1.5 text-xs font-bold underline underline-offset-2 hover:opacity-80"
                  >
                    {t.action.label}
                  </button>
                )}
              </div>
              <button
                type="button"
                onClick={() => dismiss(t.id)}
                aria-label="Dismiss notification"
                className="rounded-lg p-1 opacity-75 transition hover:bg-black/5 hover:opacity-100"
              >
                <X className="h-4 w-4" />
              </button>
            </motion.div>
          ))}
        </AnimatePresence>
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  const ctx = useContext(ToastContext);
  if (!ctx) throw new Error('useToast must be used within ToastProvider');
  return ctx;
}
