import { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { AnimatePresence, motion } from 'framer-motion';
import { Bell, BellOff, BellRing, CheckCheck, Trash2, X } from 'lucide-react';
import { SHEET_SPRING, TACTILE_SPRING } from '../../lib/motion';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { usePageVisible } from '../../hooks/usePageVisible';
import { ApiError, apiRequest } from '../../lib/api';
import { NotificationItem } from '../../types';
import { enableBrowserPush, isPushSupported } from '../../utils/pushNotifications';
import {
  filterNotificationsForRole,
  formatBadgeCount,
  NotificationCardItem,
  NotificationFeedResponse,
  StudentNotifFilter,
} from '../notifications/NotificationCards';
import { useOnlineStatus } from './Primitives';

export function NotificationBell({ dark = false }: { dark?: boolean }) {
  const { user } = useAuth();
  const { showToast } = useToast();
  const online = useOnlineStatus();
  const visible = usePageVisible();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [open, setOpen] = useState(false);
  const [filter, setFilter] = useState<StudentNotifFilter>('ALL');
  const [pushSubscribed, setPushSubscribed] = useState(false);
  const [pushBusy, setPushBusy] = useState(false);
  const [actionBusy, setActionBusy] = useState(false);
  const [popoverCoords, setPopoverCoords] = useState<{ top: number; left: number } | null>(null);

  const buttonRef = useRef<HTMLButtonElement | null>(null);
  const popoverRef = useRef<HTMLDivElement | null>(null);

  const { data } = useQuery({
    queryKey: ['notifications', user?.id],
    queryFn: () => apiRequest<NotificationFeedResponse>('/notifications?limit=40'),
    enabled: Boolean(user && online),
    refetchInterval: Boolean(user && online && visible) ? 45_000 : false,
    refetchIntervalInBackground: false,
  });

  useEffect(() => {
    if (!user) {
      setOpen(false);
      return;
    }
    if (open && isPushSupported()) {
      navigator.serviceWorker.ready
        .then((reg) => reg.pushManager.getSubscription())
        .then((sub) => setPushSubscribed(Boolean(sub)))
        .catch(() => setPushSubscribed(false));
    }
  }, [open, user]);

  useEffect(() => {
    if (!open) return;

    const updatePosition = () => {
      if (!buttonRef.current) return;
      const rect = buttonRef.current.getBoundingClientRect();
      const vw = window.innerWidth;
      const panelWidth = Math.min(416, vw - 24);
      const top = Math.min(rect.bottom + 8, window.innerHeight - 160);
      // Place aligned to right edge of trigger on desktop headers, or right of sidebar when trigger is in left rail
      let left = rect.right - panelWidth;
      if (left < 12) {
        left = Math.min(rect.left, vw - panelWidth - 12);
      }
      left = Math.max(12, Math.min(left, vw - panelWidth - 12));
      setPopoverCoords({ top, left });
    };

    updatePosition();

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setOpen(false);
        buttonRef.current?.focus();
      }
    };
    const onPointerDown = (e: MouseEvent) => {
      const target = e.target as Node;
      if (
        popoverRef.current &&
        !popoverRef.current.contains(target) &&
        buttonRef.current &&
        !buttonRef.current.contains(target)
      ) {
        setOpen(false);
      }
    };

    window.addEventListener('keydown', onKeyDown);
    window.addEventListener('mousedown', onPointerDown);
    window.addEventListener('resize', updatePosition);
    return () => {
      window.removeEventListener('keydown', onKeyDown);
      window.removeEventListener('mousedown', onPointerDown);
      window.removeEventListener('resize', updatePosition);
    };
  }, [open]);

  const notifications = data?.notifications || [];
  const filteredNotifications = useMemo(
    () => filterNotificationsForRole(notifications, user?.role, filter),
    [notifications, user?.role, filter]
  );

  if (!user) return null;

  const unread = data?.unread_count ?? 0;
  const badgeLabel = formatBadgeCount(unread);
  const hasReadItems = notifications.some((n) => n.is_read);

  const markRead = async (n: NotificationItem) => {
    if (!n.is_read && online) {
      try {
        await apiRequest(`/notifications/${n.id}/read`, { method: 'PATCH' });
        queryClient.invalidateQueries({ queryKey: ['notifications'] });
      } catch {
        // Non-blocking
      }
    }
    if (n.action_url) {
      setOpen(false);
      navigate(n.action_url);
    }
  };

  const markAllRead = async () => {
    if (!online) return;
    setActionBusy(true);
    try {
      await apiRequest('/notifications/read-all', { method: 'POST' });
      queryClient.invalidateQueries({ queryKey: ['notifications'] });
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Could not mark notifications read', 'error');
    } finally {
      setActionBusy(false);
    }
  };

  const clearRead = async () => {
    if (!online) return;
    setActionBusy(true);
    try {
      await apiRequest('/notifications/clear-read', { method: 'DELETE' });
      queryClient.invalidateQueries({ queryKey: ['notifications'] });
      showToast('Read notifications cleared.', 'info');
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Could not clear read notifications', 'error');
    } finally {
      setActionBusy(false);
    }
  };

  const togglePush = async () => {
    setPushBusy(true);
    try {
      if (pushSubscribed && isPushSupported()) {
        const reg = await navigator.serviceWorker.ready;
        const sub = await reg.pushManager.getSubscription();
        if (sub) {
          const endpoint = sub.endpoint;
          await sub.unsubscribe();
          await apiRequest('/notifications/push-subscribe', {
            method: 'DELETE',
            body: JSON.stringify({ endpoint }),
          });
        }
        setPushSubscribed(false);
        showToast('Browser push notifications disabled.', 'info');
      } else {
        const status = await enableBrowserPush();
        if (status === 'granted') {
          setPushSubscribed(true);
          showToast('Push notifications enabled for meal & expiry alerts!', 'success');
        } else if (status === 'missing_vapid') {
          showToast('Push permission granted (configure VAPID keys for live push).', 'info');
        } else if (status === 'denied') {
          showToast('Notification permission denied in browser settings.', 'warning');
        } else {
          showToast('Web Push is not supported in this browser.', 'warning');
        }
      }
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Could not update push notifications.', 'error');
    } finally {
      setPushBusy(false);
    }
  };

  const filterTabs: { key: StudentNotifFilter; label: string }[] =
    user.role === 'STUDENT'
      ? [
          { key: 'ALL', label: 'All' },
          { key: 'UNREAD', label: 'Unread' },
          { key: 'PAYMENTS', label: 'Payments' },
          { key: 'MESS_ALERTS', label: 'Mess Alerts' },
        ]
      : [
          { key: 'ALL', label: 'All' },
          { key: 'UNREAD', label: 'Unread' },
          ...(user.role === 'MESS_OWNER' ? [{ key: 'PAYMENTS' as const, label: 'Payments' }] : []),
        ];

  return (
    <div className="relative">
      <motion.button
        ref={buttonRef}
        type="button"
        whileTap={{ scale: 0.94 }}
        whileHover={{ rotate: [0, -10, 10, -6, 0] }}
        transition={{ duration: 0.45 }}
        onClick={() => setOpen((v) => !v)}
        aria-label={`Notifications${unread > 0 ? ` (${unread} unread)` : ''}`}
        aria-expanded={open}
        aria-haspopup="dialog"
        className={`relative inline-flex min-h-[44px] min-w-[44px] items-center justify-center rounded-xl border p-2.5 transition ${
          dark
            ? 'border-[#1B523F] bg-[#1B523F]/60 text-white hover:bg-[#1E8E5A]'
            : 'border-slate-200 bg-white text-slate-800 hover:bg-slate-50'
        }`}
      >
        <Bell className="h-4.5 w-4.5" />
        {unread > 0 && (
          <span className="absolute -right-1.5 -top-1.5 flex h-5 min-w-[20px] items-center justify-center rounded-full bg-[#15803D] px-1 text-[10px] font-extrabold text-white ring-2 ring-white tabular-nums">
            {visible && (
              <motion.span
                aria-hidden="true"
                animate={{ scale: [1, 1.6], opacity: [0.65, 0] }}
                transition={{ duration: 1.8, repeat: Infinity, ease: 'easeOut' }}
                className="absolute inset-0 rounded-full bg-[#15803D]"
              />
            )}
            <span className="relative z-10">{badgeLabel}</span>
          </span>
        )}
      </motion.button>

      <AnimatePresence>
      {open && (
        <motion.div
          ref={popoverRef}
          role="dialog"
          aria-label="Notifications"
          initial={{ opacity: 0, scale: 0.94, y: -8 }}
          animate={{ opacity: 1, scale: 1, y: 0 }}
          exit={{ opacity: 0, scale: 0.95, y: -6 }}
          transition={SHEET_SPRING}
          style={
            popoverCoords
              ? { top: `${popoverCoords.top}px`, left: `${popoverCoords.left}px`, transformOrigin: 'top right' }
              : { top: '64px', right: '16px', transformOrigin: 'top right' }
          }
          className="fixed z-50 flex max-h-[80vh] w-[calc(100vw-1.5rem)] max-w-[416px] flex-col overflow-hidden rounded-2xl border border-slate-300/80 bg-white/95 text-slate-900 shadow-2xl backdrop-blur-md"
        >
          {/* Header */}
          <div className="flex items-center justify-between gap-2 border-b border-slate-200 bg-slate-50 px-4 py-3">
            <div>
              <p className="text-sm font-extrabold text-[#0F3D2E]">
                Notifications {unread > 0 && <span className="text-[#15803D]">({badgeLabel})</span>}
              </p>
              <p className="text-[11px] font-medium text-slate-600">
                {user.role === 'MESS_OWNER'
                  ? 'Pending payments & mess updates'
                  : user.role === 'MESS_EMPLOYEE'
                    ? 'Operational alerts for your mess'
                    : user.role === 'SUPER_ADMIN'
                      ? 'Approvals & Route payout alerts'
                      : 'Pass activations, payments & reminders'}
              </p>
            </div>
            <button
              type="button"
              onClick={() => setOpen(false)}
              aria-label="Close notifications"
              className="inline-flex h-9 w-9 items-center justify-center rounded-lg text-slate-600 hover:bg-slate-200/70 hover:text-slate-900"
            >
              <X className="h-4.5 w-4.5" />
            </button>
          </div>

          {/* Controls */}
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-white px-4 py-2.5">
            <div className="flex flex-wrap items-center gap-1.5">
              {unread > 0 && (
                <button
                  type="button"
                  disabled={!online || actionBusy}
                  onClick={markAllRead}
                  className="inline-flex min-h-[34px] items-center gap-1 rounded-lg border border-emerald-300 bg-emerald-50 px-2.5 py-1 text-xs font-bold text-[#0F3D2E] hover:bg-emerald-100 disabled:opacity-50"
                >
                  <CheckCheck className="h-3.5 w-3.5 text-[#15803D]" />
                  <span>Mark all read</span>
                </button>
              )}
              {hasReadItems && (
                <button
                  type="button"
                  disabled={!online || actionBusy}
                  onClick={clearRead}
                  className="inline-flex min-h-[34px] items-center gap-1 rounded-lg border border-slate-300 bg-slate-50 px-2.5 py-1 text-xs font-bold text-slate-800 hover:bg-slate-100 disabled:opacity-50"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  <span>Clear read</span>
                </button>
              )}
            </div>

            <button
              type="button"
              onClick={togglePush}
              disabled={pushBusy || !online}
              className={`inline-flex min-h-[34px] items-center gap-1 rounded-lg border px-2.5 py-1 text-xs font-bold disabled:opacity-50 ${
                pushSubscribed
                  ? 'border-emerald-300 bg-emerald-50 text-[#0F3D2E]'
                  : 'border-slate-300 bg-slate-50 text-slate-800 hover:bg-slate-100'
              }`}
            >
              {pushSubscribed ? <BellRing className="h-3.5 w-3.5 text-[#15803D]" /> : <BellOff className="h-3.5 w-3.5" />}
              <span>{pushSubscribed ? 'Push On' : 'Enable Push'}</span>
            </button>
          </div>

          {/* Role filter pills */}
            <div className="flex flex-wrap gap-1.5 border-b border-slate-100 bg-white px-4 py-2">
            {filterTabs.map((t) => (
              <button
                key={t.key}
                type="button"
                onClick={() => setFilter(t.key)}
                className={`relative rounded-lg px-2.5 py-1 text-xs font-bold transition ${
                  filter === t.key ? 'text-white' : 'bg-slate-100 text-slate-700 hover:bg-slate-200'
                }`}
              >
                {filter === t.key && (
                  <motion.span
                    layoutId="bell-filter-pill"
                    transition={TACTILE_SPRING}
                    className="absolute inset-0 rounded-lg bg-[#0F3D2E]"
                  />
                )}
                <span className="relative z-10">{t.label}</span>
              </button>
            ))}
          </div>

          {/* Feed */}
          <div className="flex-1 space-y-2 overflow-y-auto bg-[#FAFBF9] p-3">
            {!online ? (
              <div className="rounded-xl border border-amber-300 bg-amber-50 p-3 text-xs font-semibold text-amber-950">
                Offline — reconnect to refresh or update notifications.
              </div>
            ) : filteredNotifications.length === 0 ? (
              <div className="rounded-xl border border-slate-200 bg-white px-4 py-8 text-center">
                <Bell className="mx-auto mb-2 h-6 w-6 text-slate-400" />
                <p className="text-sm font-bold text-slate-900">All caught up</p>
                <p className="mt-1 text-xs text-slate-600">No notifications in this filter.</p>
              </div>
            ) : (
              filteredNotifications.map((n) => (
                <NotificationCardItem key={n.id} item={n} role={user.role} compact onOpen={markRead} />
              ))
            )}
          </div>
        </motion.div>
      )}
      </AnimatePresence>
    </div>
  );
}
