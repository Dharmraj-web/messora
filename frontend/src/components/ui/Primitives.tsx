import React, { useId, useState } from 'react';
import { Link } from 'react-router-dom';
import { AnimatePresence, motion } from 'framer-motion';
import { AlertTriangle, CheckCircle2, Info, Utensils, WifiOff, X, XCircle } from 'lucide-react';
import { useNetworkStatus } from '../../hooks/useNetworkStatus';
import { resolveAssetUrl } from '../../lib/api';
import { SHEET_SPRING, TACTILE_SPRING } from '../../lib/motion';

export function useOnlineStatus(): boolean {
  return useNetworkStatus();
}

export function OfflineBanner() {
  const online = useOnlineStatus();
  if (online) return null;
  return (
    <div
      role="status"
      aria-live="polite"
      className="sticky top-0 z-50 flex items-center justify-center gap-2 border-b border-amber-300 bg-amber-50 px-4 py-2 text-xs font-semibold text-amber-950 sm:text-sm"
    >
      <WifiOff className="h-4 w-4 shrink-0 text-amber-800" />
      <span>Offline — reconnect to pay, claim, or verify meal passes.</span>
    </div>
  );
}

export type AlertBannerTone = 'success' | 'info' | 'warning' | 'error';

export function AlertBanner({
  tone = 'info',
  title,
  children,
  icon,
  action,
  onDismiss,
  dismissLabel = 'Dismiss alert',
  className = '',
}: {
  tone?: AlertBannerTone;
  title?: string;
  children: React.ReactNode;
  icon?: React.ReactNode;
  action?: { label: string; to?: string; onClick?: () => void };
  onDismiss?: () => void;
  dismissLabel?: string;
  className?: string;
}) {
  const toneClasses: Record<AlertBannerTone, string> = {
    success: 'border-emerald-300 bg-emerald-50 text-[#0F3D2E]',
    info: 'border-slate-300 bg-slate-50 text-slate-900',
    warning: 'border-amber-300 bg-amber-50 text-amber-950',
    error: 'border-red-300 bg-red-50 text-red-950',
  };
  const iconColors: Record<AlertBannerTone, string> = {
    success: 'text-[#15803D]',
    info: 'text-slate-700',
    warning: 'text-amber-800',
    error: 'text-red-700',
  };
  const actionClasses: Record<AlertBannerTone, string> = {
    success: 'border-emerald-300 bg-white text-[#0F3D2E] hover:bg-emerald-100',
    info: 'border-slate-300 bg-white text-slate-900 hover:bg-slate-100',
    warning: 'border-amber-300 bg-white text-amber-950 hover:bg-amber-100',
    error: 'border-red-300 bg-white text-red-950 hover:bg-red-100',
  };
  const defaultIcon: Record<AlertBannerTone, React.ReactNode> = {
    success: <CheckCircle2 className="h-5 w-5" />,
    info: <Info className="h-5 w-5" />,
    warning: <AlertTriangle className="h-5 w-5" />,
    error: <XCircle className="h-5 w-5" />,
  };

  return (
    <div
      role="status"
      aria-live="polite"
      className={`flex flex-wrap items-center justify-between gap-3 rounded-2xl border px-4 py-3 text-sm ${toneClasses[tone]} ${className}`}
    >
      <div className="flex min-w-0 flex-1 items-start gap-2.5">
        <span className={`mt-0.5 shrink-0 ${iconColors[tone]}`}>{icon || defaultIcon[tone]}</span>
        <div className="min-w-0 flex-1">
          {title && <p className="font-bold">{title}</p>}
          <div className="text-xs leading-relaxed sm:text-sm">{children}</div>
        </div>
      </div>

      {(action || onDismiss) && (
        <div className="flex shrink-0 items-center gap-2">
          {action &&
            (action.to ? (
              <Link
                to={action.to}
                className={`inline-flex min-h-[38px] items-center rounded-xl border px-3 py-1.5 text-xs font-bold transition ${actionClasses[tone]}`}
              >
                {action.label}
              </Link>
            ) : (
              <button
                type="button"
                onClick={action.onClick}
                className={`inline-flex min-h-[38px] items-center rounded-xl border px-3 py-1.5 text-xs font-bold transition ${actionClasses[tone]}`}
              >
                {action.label}
              </button>
            ))}
          {onDismiss && (
            <button
              type="button"
              onClick={onDismiss}
              aria-label={dismissLabel}
              className="inline-flex h-9 w-9 items-center justify-center rounded-lg opacity-80 transition hover:bg-black/5 hover:opacity-100"
            >
              <X className="h-4 w-4" />
            </button>
          )}
        </div>
      )}
    </div>
  );
}

export { MessoraLogo } from './MessoraLogo';

type ButtonVariant = 'primary' | 'secondary' | 'outline' | 'danger' | 'ghost';

export function Button({
  variant = 'primary',
  className = '',
  children,
  disabled,
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: ButtonVariant }) {
  const styles: Record<ButtonVariant, string> = {
    primary: 'bg-[#16A34A] text-white hover:bg-[#15803D] shadow-sm',
    secondary: 'bg-[#0F3D2E] text-white hover:bg-[#1B523F] shadow-sm',
    outline: 'border border-gray-300 bg-white text-gray-800 hover:bg-gray-50',
    danger: 'bg-[#DC2626] text-white hover:bg-red-700 shadow-sm',
    ghost: 'bg-transparent text-gray-700 hover:bg-gray-100',
  };
  return (
    <button
      disabled={disabled}
      className={`inline-flex min-h-[48px] sm:min-h-[44px] items-center justify-center gap-2 rounded-xl px-4 py-2.5 text-sm font-semibold transition disabled:cursor-not-allowed disabled:opacity-50 ${styles[variant]} ${className}`}
      {...props}
    >
      {children}
    </button>
  );
}

export function Card({
  children,
  className = '',
  ...props
}: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={`rounded-2xl border border-[#E5E7EB] bg-white shadow-[0_1px_3px_rgba(15,61,46,0.05)] ${className}`}
      {...props}
    >
      {children}
    </div>
  );
}

type BadgeTone = 'emerald' | 'amber' | 'crimson' | 'saffron' | 'indigo' | 'slate';

export function Badge({
  tone = 'slate',
  children,
  className = '',
}: {
  tone?: BadgeTone;
  children: React.ReactNode;
  className?: string;
}) {
  const styles: Record<BadgeTone, string> = {
    emerald: 'bg-[#DCFCE7] text-[#15803D] border-emerald-200',
    amber: 'bg-[#FEF3C7] text-[#B45309] border-amber-200',
    crimson: 'bg-[#FEE2E2] text-[#DC2626] border-red-200',
    saffron: 'bg-[#FFEDD5] text-[#C2410C] border-orange-200',
    indigo: 'bg-[#E0E7FF] text-[#4338CA] border-indigo-200',
    slate: 'bg-gray-100 text-gray-700 border-gray-200',
  };
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-semibold ${styles[tone]} ${className}`}
    >
      {children}
    </span>
  );
}

export function statusBadgeTone(status: string): BadgeTone {
  const s = status.toUpperCase();
  if (['APPROVED', 'OPEN', 'ACTIVE', 'AVAILABLE', 'CONFIRMED', 'PAID'].includes(s)) return 'emerald';
  if (
    [
      'PENDING',
      'PENDING_PAYMENT',
      'PENDING_ORDER',
      'PENDING_OWNER_APPROVAL',
      'PENDING_UPI_SUBMISSION',
      'PENDING_SETUP',
      'RESUBMISSION_REQUIRED',
      'UNPAID',
    ].includes(s)
  )
    return 'amber';
  if (['REJECTED', 'SUSPENDED', 'UNAVAILABLE', 'INACTIVE', 'CANCELLED', 'FAILED'].includes(s)) return 'crimson';
  return 'slate';
}

export function Input({
  label,
  error,
  className = '',
  ...props
}: React.InputHTMLAttributes<HTMLInputElement> & { label?: string; error?: string }) {
  return (
    <label className="block space-y-1.5">
      {label && <span className="block text-sm font-semibold text-gray-700">{label}</span>}
      <input
        className={`min-h-[46px] w-full rounded-xl border border-gray-300 bg-white px-3.5 py-2.5 text-base text-gray-900 placeholder:text-gray-400 focus:border-[#16A34A] focus:outline-none focus:ring-2 focus:ring-[#16A34A]/20 ${className}`}
        {...props}
      />
      {error && <span className="block text-xs font-medium text-red-600">{error}</span>}
    </label>
  );
}

export function Select({
  label,
  children,
  className = '',
  ...props
}: React.SelectHTMLAttributes<HTMLSelectElement> & { label?: string }) {
  return (
    <label className="block space-y-1.5">
      {label && <span className="block text-sm font-semibold text-gray-700">{label}</span>}
      <select
        className={`min-h-[46px] w-full rounded-xl border border-gray-300 bg-white px-3.5 py-2.5 text-base text-gray-900 focus:border-[#16A34A] focus:outline-none focus:ring-2 focus:ring-[#16A34A]/20 ${className}`}
        {...props}
      >
        {children}
      </select>
    </label>
  );
}

export function Textarea({
  label,
  className = '',
  ...props
}: React.TextareaHTMLAttributes<HTMLTextAreaElement> & { label?: string }) {
  return (
    <label className="block space-y-1.5">
      {label && <span className="block text-sm font-semibold text-gray-700">{label}</span>}
      <textarea
        className={`w-full rounded-xl border border-gray-300 bg-white px-3.5 py-2.5 text-base text-gray-900 placeholder:text-gray-400 focus:border-[#16A34A] focus:outline-none focus:ring-2 focus:ring-[#16A34A]/20 ${className}`}
        {...props}
      />
    </label>
  );
}

export function Toggle({
  checked,
  onChange,
  label,
  disabled,
}: {
  checked: boolean;
  onChange: (next: boolean) => void;
  label?: string;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className="inline-flex min-h-[48px] sm:min-h-[44px] items-center gap-2.5 disabled:opacity-50"
    >
      <span
        className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors ${
          checked ? 'bg-[#16A34A]' : 'bg-gray-300'
        }`}
      >
        <span
          className={`inline-block h-4.5 w-4.5 transform rounded-full bg-white shadow transition-transform ${
            checked ? 'translate-x-5.5' : 'translate-x-1'
          }`}
        />
      </span>
      {label && <span className="text-sm font-medium text-gray-700">{label}</span>}
    </button>
  );
}

export function Tabs<T extends string>({
  tabs,
  value,
  onChange,
}: {
  tabs: { value: T; label: string; count?: number }[];
  value: T;
  onChange: (next: T) => void;
}) {
  const pillId = useId();
  return (
    <div className="flex flex-wrap gap-1.5 rounded-2xl border border-gray-200 bg-gray-50 p-1">
      {tabs.map((t) => {
        const active = t.value === value;
        return (
          <button
            key={t.value}
            type="button"
            onClick={() => onChange(t.value)}
            className={`relative inline-flex min-h-[48px] items-center gap-1.5 rounded-xl px-3.5 py-2 text-sm font-semibold transition sm:min-h-[40px] ${
              active ? 'text-white' : 'text-gray-600 hover:text-gray-900'
            }`}
          >
            {active && (
              <motion.span
                layoutId={`tab-pill-${pillId}`}
                transition={TACTILE_SPRING}
                className="absolute inset-0 rounded-xl bg-[#0F3D2E] shadow-sm"
              />
            )}
            <span className="relative z-10">{t.label}</span>
            {typeof t.count === 'number' && (
              <span
                className={`relative z-10 rounded-full px-1.5 py-0.5 text-[11px] tabular-nums ${
                  active ? 'bg-white/20 text-white' : 'bg-gray-200 text-gray-700'
                }`}
              >
                {t.count}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}

export function Modal({
  open,
  onClose,
  title,
  children,
  maxWidth = 'max-w-lg',
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  children: React.ReactNode;
  maxWidth?: string;
}) {
  return (
    <AnimatePresence>
      {open && (
        <motion.div
          role="dialog"
          aria-modal="true"
          aria-label={title}
          onClick={onClose}
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.18 }}
          className="fixed inset-0 z-50 flex items-end justify-center bg-black/50 p-0 backdrop-blur-[3px] sm:items-center sm:p-4"
        >
          <motion.div
            onClick={(e) => e.stopPropagation()}
            initial={{ y: 48, opacity: 0, scale: 0.96 }}
            animate={{ y: 0, opacity: 1, scale: 1 }}
            exit={{ y: 36, opacity: 0, scale: 0.97 }}
            transition={SHEET_SPRING}
            className={`max-h-[90vh] w-full overflow-y-auto rounded-t-3xl bg-white p-5 shadow-2xl sm:rounded-2xl sm:p-6 ${maxWidth}`}
          >
            <div className="mb-4 flex items-center justify-between gap-4 border-b border-gray-100 pb-3">
              <h3 className="text-lg font-bold text-slate-900">{title}</h3>
              <button
                type="button"
                onClick={onClose}
                aria-label={`Close ${title}`}
                className="inline-flex h-11 w-11 items-center justify-center rounded-xl text-slate-500 hover:bg-slate-100 hover:text-slate-900"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            {children}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

export function Drawer({
  open,
  onClose,
  title,
  children,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  children: React.ReactNode;
}) {
  if (!open) return null;
  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={title}
      onClick={onClose}
      className="fixed inset-0 z-50 flex justify-end bg-black/45 backdrop-blur-[1px]"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="flex h-full w-full max-w-xl flex-col bg-white shadow-2xl"
      >
        <div className="flex items-center justify-between border-b border-gray-200 px-5 py-4 sm:px-6">
          <h3 className="text-lg font-bold text-slate-900">{title}</h3>
          <button
            type="button"
            onClick={onClose}
            aria-label={`Close ${title}`}
            className="inline-flex h-11 w-11 items-center justify-center rounded-xl text-slate-500 hover:bg-slate-100 hover:text-slate-900"
          >
            <X className="h-5 w-5" />
          </button>
        </div>
        <div className="flex-1 overflow-y-auto p-5 sm:p-6">{children}</div>
      </div>
    </div>
  );
}

export function ScrollableTableWrap({
  children,
  className = '',
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={`w-full overflow-x-auto rounded-2xl border border-slate-200 bg-white ${className}`}>
      {children}
    </div>
  );
}

export function StickyMobileBar({
  children,
  className = '',
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={`fixed bottom-0 left-0 right-0 z-30 border-t border-slate-200 bg-white/95 px-4 py-3 backdrop-blur-md sm:static sm:border-0 sm:bg-transparent sm:p-0 ${className}`}
    >
      {children}
    </div>
  );
}

export function Skeleton({ className = 'h-24 w-full' }: { className?: string }) {
  return <div className={`animate-pulse rounded-2xl bg-gray-200/80 ${className}`} />;
}

export function EmptyState({
  icon,
  title,
  description,
  action,
}: {
  icon?: React.ReactNode;
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <Card className="flex flex-col items-center justify-center p-10 text-center">
      <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-emerald-50 text-[#15803D]">
        {icon || <Utensils className="h-6 w-6" />}
      </div>
      <h3 className="text-base font-bold text-gray-900">{title}</h3>
      <p className="mt-1 max-w-md text-sm text-gray-500">{description}</p>
      {action && <div className="mt-4">{action}</div>}
    </Card>
  );
}

export function StatCard({
  label,
  value,
  subtext,
  icon,
  accent = 'emerald',
}: {
  label: string;
  value: string | number;
  subtext?: string;
  icon: React.ReactNode;
  accent?: 'emerald' | 'amber' | 'indigo';
}) {
  const bg =
    accent === 'amber'
      ? 'bg-amber-50 text-amber-700'
      : accent === 'indigo'
        ? 'bg-indigo-50 text-indigo-700'
        : 'bg-emerald-50 text-[#15803D]';
  return (
    <Card className="p-5">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-gray-500">{label}</p>
          <p className="mt-1.5 text-2xl font-extrabold text-gray-900 tabular-nums">{value}</p>
          {subtext && <p className="mt-1 text-xs text-gray-500">{subtext}</p>}
        </div>
        <div className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-xl ${bg}`}>{icon}</div>
      </div>
    </Card>
  );
}

export function FoodFallbackImage({
  src,
  alt,
  className = 'h-44 w-full object-cover',
}: {
  src?: string | null;
  alt: string;
  className?: string;
}) {
  const [failed, setFailed] = useState(false);
  const resolved = resolveAssetUrl(src);

  if (!resolved || failed) {
    return (
      <div
        className={`flex flex-col items-center justify-center bg-gradient-to-br from-[#0F3D2E] to-[#1E8E5A] text-white ${className}`}
      >
        <Utensils className="h-8 w-8 opacity-85" />
        <span className="mt-1.5 text-xs font-semibold opacity-85">Messora Kitchen</span>
      </div>
    );
  }

  return <img src={resolved} alt={alt} loading="lazy" className={className} onError={() => setFailed(true)} />;
}
