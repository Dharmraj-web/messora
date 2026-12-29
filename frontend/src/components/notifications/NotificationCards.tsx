import { useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertTriangle,
  ArrowRight,
  Bell,
  CheckCheck,
  CheckCircle2,
  Clock,
  Info,
  Smartphone,
  Trash2,
  XCircle,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { usePageVisible } from '../../hooks/usePageVisible';
import { ApiError, apiRequest } from '../../lib/api';
import { NotificationItem, UserRole } from '../../types';
import { Badge, Button, Card, useOnlineStatus } from '../ui/Primitives';

export interface NotificationFeedResponse {
  unread_count: number;
  notifications: NotificationItem[];
}

export type StudentNotifFilter = 'ALL' | 'UNREAD' | 'PAYMENTS' | 'MESS_ALERTS';

const PAYMENT_EVENTS = new Set([
  'PAYMENT_SUBMITTED',
  'PAYMENT_CONFIRMED',
  'PAYMENT_REJECTED',
  'CASH_PAYMENT_PENDING',
  'UPI_UTR_SUBMITTED',
  'SUBSCRIPTION_ACTIVATED',
  'MEAL_PASS_GENERATED',
]);

const EMPLOYEE_EXCLUDED_EVENTS = new Set([
  'MESS_PAYOUT_UPDATED',
  'PAYOUT_CONFIG_UPDATED',
  'SETTLEMENT_UPDATED',
  'BANK_DETAILS_UPDATED',
]);

export function formatBadgeCount(count: number): string {
  if (count <= 0) return '';
  return count > 99 ? '99+' : String(count);
}

export function getNotificationTone(
  n: NotificationItem
): 'success' | 'info' | 'warning' | 'error' {
  const ev = n.event_type.toUpperCase();
  if (
    ev.includes('REJECT') ||
    ev.includes('DENIED') ||
    ev.includes('SUSPEND') ||
    ev.includes('FAIL')
  ) {
    return 'error';
  }
  if (
    ev.includes('PENDING') ||
    ev.includes('SUBMITTED') ||
    ev.includes('RESUBMISSION') ||
    ev.includes('EXPIR') ||
    ev === 'MESS_APPROVAL_REQUESTED'
  ) {
    return 'warning';
  }
  if (
    ev.includes('CONFIRMED') ||
    ev.includes('APPROVED') ||
    ev.includes('ACTIVATED') ||
    ev.includes('GENERATED') ||
    ev.includes('REACTIVATED')
  ) {
    return 'success';
  }
  return 'info';
}

export function filterNotificationsForRole(
  items: NotificationItem[],
  role: UserRole | undefined,
  filter: StudentNotifFilter | 'ALL' | 'UNREAD'
): NotificationItem[] {
  const scoped =
    role === 'MESS_EMPLOYEE'
      ? items.filter((n) => !EMPLOYEE_EXCLUDED_EVENTS.has(n.event_type))
      : items;

  if (filter === 'UNREAD') return scoped.filter((n) => !n.is_read);
  if (filter === 'PAYMENTS') return scoped.filter((n) => PAYMENT_EVENTS.has(n.event_type));
  if (filter === 'MESS_ALERTS') return scoped.filter((n) => !PAYMENT_EVENTS.has(n.event_type));
  return scoped;
}

export function NotificationCardItem({
  item,
  role,
  compact = false,
  onOpen,
}: {
  item: NotificationItem;
  role?: UserRole;
  compact?: boolean;
  onOpen: (n: NotificationItem) => void;
}) {
  const tone = getNotificationTone(item);
  const meta = item.metadata || {};
  const paymentMethod =
    typeof meta.payment_method === 'string' && meta.payment_method ? meta.payment_method : null;
  const utrNumber =
    typeof meta.utr_number === 'string' && meta.utr_number.trim() ? meta.utr_number.trim() : null;
  const studentNote =
    typeof meta.student_note === 'string' && meta.student_note.trim() ? meta.student_note.trim() : null;
  const ownerMessage =
    typeof meta.owner_message === 'string' && meta.owner_message.trim()
      ? meta.owner_message.trim()
      : null;
  const rejectionReason =
    typeof meta.rejection_reason === 'string' && meta.rejection_reason.trim()
      ? meta.rejection_reason.trim()
      : null;

  const isOwnerPendingPayment =
    (role === 'MESS_OWNER' || role === 'MESS_EMPLOYEE') &&
    (item.event_type === 'CASH_PAYMENT_PENDING' || item.event_type === 'UPI_UTR_SUBMITTED');

  const toneSurface = item.is_read
    ? 'border-slate-200 bg-white text-slate-900 hover:bg-slate-50'
    : tone === 'success'
      ? 'border-emerald-300 bg-emerald-50/75 text-[#0F3D2E] hover:bg-emerald-50'
      : tone === 'warning'
        ? 'border-amber-300 bg-amber-50/75 text-amber-950 hover:bg-amber-50'
        : tone === 'error'
          ? 'border-red-300 bg-red-50/75 text-red-950 hover:bg-red-50'
          : 'border-slate-300 bg-slate-50 text-slate-900 hover:bg-slate-100/80';

  const toneIcon =
    tone === 'success' ? (
      <CheckCircle2 className="h-4 w-4 shrink-0 text-[#15803D]" />
    ) : tone === 'warning' ? (
      <AlertTriangle className="h-4 w-4 shrink-0 text-amber-800" />
    ) : tone === 'error' ? (
      <XCircle className="h-4 w-4 shrink-0 text-red-700" />
    ) : (
      <Info className="h-4 w-4 shrink-0 text-slate-700" />
    );

  const methodPill =
    paymentMethod === 'CASH'
      ? 'CASH'
      : paymentMethod === 'UPI_DIRECT'
        ? 'UPI_DIRECT'
        : paymentMethod === 'RAZORPAY_UPI'
          ? 'RAZORPAY_UPI'
          : null;

  const actionLabel = isOwnerPendingPayment
    ? 'Review / Approve'
    : role === 'SUPER_ADMIN'
      ? 'Open Queue'
      : 'View Details';

  return (
    <div
      role="button"
      tabIndex={0}
      onClick={() => onOpen(item)}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          onOpen(item);
        }
      }}
      className={`group w-full cursor-pointer rounded-xl border text-left transition ${compact ? 'p-3' : 'p-4'} ${toneSurface}`}
    >
      <div className="flex items-start justify-between gap-2.5">
        <div className="flex min-w-0 flex-1 items-start gap-2">
          <span className="mt-0.5">{toneIcon}</span>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-1.5">
              <p className="text-sm font-bold text-slate-950">{item.title}</p>
              {!item.is_read && (
                <span className="inline-flex h-2 w-2 rounded-full bg-[#15803D]" aria-label="Unread" />
              )}
              {methodPill && (
                <Badge tone={methodPill === 'CASH' ? 'amber' : 'indigo'}>{methodPill}</Badge>
              )}
            </div>

            <p className="mt-1 text-xs font-medium leading-relaxed text-slate-800 sm:text-[13px]">
              {isOwnerPendingPayment && ownerMessage ? ownerMessage : item.body}
            </p>

            {utrNumber && (
              <div className="mt-2 inline-flex flex-wrap items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-xs text-slate-900">
                <Smartphone className="h-3.5 w-3.5 text-[#15803D]" />
                <span className="font-semibold text-slate-600">Txn ID:</span>
                <span className="font-mono font-bold tracking-wide text-[#0F3D2E]">{utrNumber}</span>
              </div>
            )}

            {isOwnerPendingPayment && studentNote && (
              <p className="mt-1.5 rounded-lg border border-slate-200 bg-white/90 px-2.5 py-1.5 text-xs text-slate-800">
                <strong className="text-slate-950">Note:</strong> {studentNote}
              </p>
            )}

            {rejectionReason && item.event_type === 'PAYMENT_REJECTED' && (
              <p className="mt-1.5 rounded-lg border border-red-200 bg-white/90 px-2.5 py-1 text-xs font-semibold text-red-900">
                Reason: {rejectionReason}
              </p>
            )}

            <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1 text-[11px] font-medium text-slate-600 tabular-nums">
                <Clock className="h-3 w-3" />
                {new Date(item.created_at).toLocaleString()}
              </span>
              {item.action_url && (
                <span className="inline-flex items-center gap-1 text-xs font-bold text-[#15803D] group-hover:underline">
                  <span>{actionLabel}</span>
                  <ArrowRight className="h-3.5 w-3.5" />
                </span>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

export function RoleNotificationsSection({
  title,
  subtitle,
  limit = 12,
}: {
  title?: string;
  subtitle?: string;
  limit?: number;
}) {
  const { user } = useAuth();
  const online = useOnlineStatus();
  const visible = usePageVisible();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { showToast } = useToast();

  const [filter, setFilter] = useState<StudentNotifFilter>('ALL');
  const [busyAction, setBusyAction] = useState(false);

  const { data } = useQuery({
    queryKey: ['notifications', user?.id],
    queryFn: () => apiRequest<NotificationFeedResponse>('/notifications?limit=40'),
    enabled: Boolean(user && online),
    refetchInterval: user && online && visible ? 45_000 : false,
    refetchIntervalInBackground: false,
  });

  const allItems = data?.notifications || [];
  const filtered = useMemo(
    () => filterNotificationsForRole(allItems, user?.role, filter).slice(0, limit),
    [allItems, user?.role, filter, limit]
  );

  if (!user) return null;

  const markReadAndOpen = async (n: NotificationItem) => {
    if (!n.is_read && online) {
      try {
        await apiRequest(`/notifications/${n.id}/read`, { method: 'PATCH' });
        queryClient.invalidateQueries({ queryKey: ['notifications'] });
      } catch {
        // Non-blocking
      }
    }
    if (n.action_url) navigate(n.action_url);
  };

  const markAllRead = async () => {
    setBusyAction(true);
    try {
      await apiRequest('/notifications/read-all', { method: 'POST' });
      queryClient.invalidateQueries({ queryKey: ['notifications'] });
      showToast('All notifications marked read.', 'success');
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Could not update notifications', 'error');
    } finally {
      setBusyAction(false);
    }
  };

  const clearRead = async () => {
    setBusyAction(true);
    try {
      await apiRequest('/notifications/clear-read', { method: 'DELETE' });
      queryClient.invalidateQueries({ queryKey: ['notifications'] });
      showToast('Read notifications cleared.', 'info');
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Could not clear notifications', 'error');
    } finally {
      setBusyAction(false);
    }
  };

  const unreadCount = data?.unread_count ?? 0;
  const hasReadItems = allItems.some((n) => n.is_read);

  const heading =
    title ||
    (user.role === 'MESS_OWNER'
      ? 'Owner Alerts & Payment Submissions'
      : user.role === 'MESS_EMPLOYEE'
        ? 'Operational Mess Alerts'
        : user.role === 'SUPER_ADMIN'
          ? 'Platform Approvals & Payout Alerts'
          : 'Recent Notifications & Payment Updates');

  const desc =
    subtitle ||
    (user.role === 'MESS_OWNER'
      ? 'Pending Cash & UPI submissions with Transaction IDs and quick 1-tap review links.'
      : user.role === 'MESS_EMPLOYEE'
        ? 'Scoped to your assigned mess operations (payout & bank details hidden).'
        : user.role === 'SUPER_ADMIN'
          ? 'Mess approval requests, change requests, and Route/payout updates.'
          : 'Pass activations, payment status updates, and mess alerts.');

  const tabs: { key: StudentNotifFilter; label: string }[] =
    user.role === 'STUDENT'
      ? [
          { key: 'ALL', label: 'All' },
          { key: 'UNREAD', label: `Unread (${unreadCount})` },
          { key: 'PAYMENTS', label: 'Payments' },
          { key: 'MESS_ALERTS', label: 'Mess Alerts' },
        ]
      : [
          { key: 'ALL', label: 'All' },
          { key: 'UNREAD', label: `Unread (${unreadCount})` },
          ...(user.role === 'MESS_OWNER' ? [{ key: 'PAYMENTS' as const, label: 'Payments' }] : []),
        ];

  return (
    <Card className="p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="flex items-center gap-2 text-base font-extrabold text-[#0F3D2E]">
            <Bell className="h-4.5 w-4.5 text-[#15803D]" />
            <span>{heading}</span>
            {unreadCount > 0 && <Badge tone="emerald">{formatBadgeCount(unreadCount)} Unread</Badge>}
          </h2>
          <p className="mt-0.5 text-xs text-slate-600">{desc}</p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {unreadCount > 0 && (
            <Button
              variant="outline"
              disabled={!online || busyAction}
              onClick={markAllRead}
              className="min-h-[40px] px-3 py-1.5 text-xs"
            >
              <CheckCheck className="h-3.5 w-3.5" />
              <span>Mark all read</span>
            </Button>
          )}
          {hasReadItems && (
            <Button
              variant="ghost"
              disabled={!online || busyAction}
              onClick={clearRead}
              className="min-h-[40px] px-3 py-1.5 text-xs text-slate-700"
            >
              <Trash2 className="h-3.5 w-3.5" />
              <span>Clear read</span>
            </Button>
          )}
        </div>
      </div>

      <div className="mt-3 flex flex-wrap gap-1.5">
        {tabs.map((t) => (
          <button
            key={t.key}
            type="button"
            onClick={() => setFilter(t.key)}
            className={`min-h-[38px] rounded-xl border px-3 py-1.5 text-xs font-bold transition ${
              filter === t.key
                ? 'border-[#15803D] bg-[#0F3D2E] text-white'
                : 'border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100'
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      <div className="mt-4 space-y-2.5">
        {filtered.length === 0 ? (
          <div className="rounded-xl border border-slate-200 bg-slate-50 px-4 py-6 text-center text-xs font-medium text-slate-700">
            No notifications in this view right now.
          </div>
        ) : (
          filtered.map((n) => (
            <NotificationCardItem key={n.id} item={n} role={user.role} onOpen={markReadAndOpen} />
          ))
        )}
      </div>
    </Card>
  );
}
