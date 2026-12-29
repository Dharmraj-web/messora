import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { AnimatePresence, motion } from 'framer-motion';
import {
  Activity,
  CalendarCheck2,
  CheckCircle2,
  Clock,
  Download,
  IndianRupee,
  MessageSquareWarning,
  PauseCircle,
  Plus,
  ShieldCheck,
  Ticket,
  UserCheck,
  Users,
  UtensilsCrossed,
  XCircle,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { OwnerLayout } from '../../components/layout/Layouts';
import { RoleNotificationsSection } from '../../components/notifications/NotificationCards';
import {
  AlertBanner,
  Badge,
  Button,
  Card,
  Input,
  Modal,
  Skeleton,
  statusBadgeTone,
  Textarea,
  useOnlineStatus,
} from '../../components/ui/Primitives';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { ApiError, apiRequest, downloadAuthenticatedFile, resolveAssetUrl } from '../../lib/api';
import { AnimatedCounter, CARD_LIFT_SPRING, SparklineSvg, TACTILE_SPRING } from '../../lib/motion';
import { AuditLog, DailyMenu, PaymentItem } from '../../types';

interface OwnerDashboardResponse {
  mess: {
    id: string;
    name: string;
    slug: string;
    area: string;
    city: string;
    status: string;
    is_open: boolean;
    bookings_paused?: boolean;
    is_sold_out_today?: boolean;
    holiday_mode?: boolean;
    holiday_note?: string | null;
    live_kitchen_status?: string;
    live_kitchen_label?: string;
    plan_tier?: 'FREE' | 'PRO';
    is_pro_active?: boolean;
    admin_review_note?: string | null;
  };
  permissions: string[];
  financials_visible: boolean;
  analytics_unlocked?: boolean;
  range: {
    key: string;
    start_date: string;
    end_date: string;
  };
  kpis: {
    today_meals: number;
    today_attendance: number;
    today_orders: number;
    active_students: number;
    active_subscriptions: number;
    expiring_subscriptions: number;
    expired_subscriptions: number;
    renewed_subscriptions: number;
    pending_complaints: number;
    pending_payments_count: number;
    verified_payments_count: number;
    revenue_today: number | null;
    monthly_revenue: number | null;
    range_recorded_revenue: number | null;
    estimated_active_sub_revenue: number | null;
    pending_orders: number;
    pending_sub_approvals: number;
  };
  sales_overview: Array<{ date: string; meals: number; orders: number; revenue: number | null }>;
  meal_popularity: Array<{ slot: string; served: number; single_orders: number }>;
  attendance_trends: Array<{ date: string; served: number; verified_only: number }>;
  subscription_growth: Array<{ date: string; requests: number }>;
  recent_activities: AuditLog[];
}

interface TodayMenuResponse {
  morning: DailyMenu | null;
  evening: DailyMenu | null;
}

export function OwnerDashboardPage() {
  const { user, refreshMe } = useAuth();
  const { showToast } = useToast();
  const online = useOnlineStatus();
  const queryClient = useQueryClient();
  const isEmployee = user?.role === 'MESS_EMPLOYEE';
  const basePrefix = isEmployee ? '/employee' : '/owner';

  const [rangeKey, setRangeKey] = useState<'today' | '7d' | '30d' | 'custom'>('7d');
  const [customStart, setCustomStart] = useState(() => new Date(Date.now() - 6 * 86400_000).toISOString().slice(0, 10));
  const [customEnd, setCustomEnd] = useState(() => new Date().toISOString().slice(0, 10));
  const [resubmitOpen, setResubmitOpen] = useState(false);
  const [resubmitForm, setResubmitForm] = useState({ registered_address: '', description: '' });
  const [payActionId, setPayActionId] = useState<string | null>(null);
  const [kitchenBusy, setKitchenBusy] = useState(false);

  const toggleKitchenFlag = async (patch: Record<string, boolean>) => {
    setKitchenBusy(true);
    try {
      const updated = await apiRequest<{ live_kitchen_label: string }>('/owner/operations/kitchen-status', {
        method: 'PATCH',
        body: JSON.stringify(patch),
      });
      showToast(`Kitchen status updated: ${updated.live_kitchen_label}`, 'success');
      queryClient.invalidateQueries({ queryKey: ['owner-dashboard'] });
      queryClient.invalidateQueries({ queryKey: ['public-messes'] });
      queryClient.invalidateQueries({ queryKey: ['public-mess-detail'] });
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Failed to update kitchen status', 'error');
    } finally {
      setKitchenBusy(false);
    }
  };

  const qs =
    rangeKey === 'custom'
      ? `range=custom&start_date=${customStart}&end_date=${customEnd}`
      : `range=${rangeKey}`;

  const { data, isLoading } = useQuery({
    queryKey: ['owner-dashboard', qs],
    queryFn: () => apiRequest<OwnerDashboardResponse>(`/owner/dashboard?${qs}`),
  });

  const perms = new Set(data?.permissions || user?.permissions || []);
  const showFinancials = Boolean(data?.financials_visible && !isEmployee);
  const canApprovePayments = !isEmployee || perms.has('MANAGE_PAYMENTS');

  const { data: pendingPayments } = useQuery({
    queryKey: ['owner-dashboard-pending-payments'],
    queryFn: () => apiRequest<PaymentItem[]>('/owner/payments?status_filter=PENDING_OWNER_APPROVAL&limit=5'),
    enabled: Boolean(data?.mess?.status === 'APPROVED' && canApprovePayments),
  });

  const { data: liveMenu } = useQuery({
    queryKey: ['owner-dashboard-live-menu', data?.mess?.id],
    queryFn: () => apiRequest<TodayMenuResponse>(`/messes/${data!.mess.id}/menu/today`),
    enabled: Boolean(data?.mess?.id && data?.mess?.status === 'APPROVED'),
  });

  const handlePaymentDecision = async (paymentId: string, decision: 'approve' | 'reject') => {
    setPayActionId(paymentId);
    try {
      await apiRequest(`/owner/payments/${paymentId}/${decision}`, {
        method: 'POST',
        body: JSON.stringify(decision === 'reject' ? { rejection_reason: 'Payment reference did not match statement' } : {}),
      });
      showToast(
        decision === 'approve' ? 'Payment approved & student pass activated!' : 'Payment rejected',
        decision === 'approve' ? 'success' : 'info'
      );
      queryClient.invalidateQueries({ queryKey: ['owner-dashboard-pending-payments'] });
      queryClient.invalidateQueries({ queryKey: ['owner-dashboard'] });
      queryClient.invalidateQueries({ queryKey: ['owner-payments'] });
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Payment update failed', 'error');
    } finally {
      setPayActionId(null);
    }
  };

  const handleResubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await apiRequest('/messes/resubmit', {
        method: 'POST',
        body: JSON.stringify({
          registered_address: resubmitForm.registered_address || undefined,
          description: resubmitForm.description || undefined,
        }),
      });
      showToast('Mess resubmitted for Super Admin approval!', 'success');
      setResubmitOpen(false);
      await refreshMe();
      queryClient.invalidateQueries({ queryKey: ['owner-dashboard'] });
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Resubmission failed', 'error');
    }
  };

  const firstName = user?.full_name?.split(' ')[0] || data?.mess?.name || 'Partner';

  return (
    <OwnerLayout>
      {isLoading || !data ? (
        <div className="space-y-4">
          <Skeleton className="h-24" />
          <div className="grid gap-4 md:grid-cols-4">
            <Skeleton className="h-28" />
            <Skeleton className="h-28" />
            <Skeleton className="h-28" />
            <Skeleton className="h-28" />
          </div>
          <Skeleton className="h-72" />
        </div>
      ) : (
        <div className="space-y-6">
          {/* Smart Dashboard Header */}
          <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-center">
            <div>
              <h1 className="text-2xl font-extrabold text-[#0F3D2E] sm:text-3xl">
                Welcome back, {firstName}! 🍛
              </h1>
              <p className="text-sm text-slate-600">
                Hungry students detected nearby • {data.mess.is_open ? 'Kitchen operational' : 'Kitchen paused'} ({data.mess.area})
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {(['today', '7d', '30d', 'custom'] as const).map((r) => {
                const active = rangeKey === r;
                return (
                  <button
                    key={r}
                    type="button"
                    onClick={() => setRangeKey(r)}
                    className={`relative min-h-[44px] sm:min-h-[38px] rounded-xl border px-3 py-1.5 text-xs font-bold transition-colors ${
                      active
                        ? 'border-transparent text-white'
                        : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'
                    }`}
                  >
                    {active && (
                      <motion.span
                        layoutId="ownerRangePill"
                        transition={TACTILE_SPRING}
                        className="absolute inset-0 rounded-xl bg-[#0F3D2E]"
                      />
                    )}
                    <span className="relative z-10">
                      {r === 'today' ? 'Today' : r === '7d' ? 'Last 7 Days' : r === '30d' ? 'Last 30 Days' : 'Custom'}
                    </span>
                  </button>
                );
              })}
              <Badge tone={statusBadgeTone(data.mess.status)}>{data.mess.status}</Badge>
              <Badge tone={data.mess.is_pro_active ? 'indigo' : 'amber'}>
                {data.mess.is_pro_active ? 'PRO 👑' : 'FREE'}
              </Badge>
              <Badge tone={data.mess.is_open ? 'emerald' : 'crimson'}>
                {data.mess.is_open ? 'Open' : 'Closed'}
              </Badge>
            </div>
          </div>

          {rangeKey === 'custom' && (
            <Card className="flex flex-wrap items-end gap-3 p-4">
              <Input label="From Date" type="date" value={customStart} onChange={(e) => setCustomStart(e.target.value)} />
              <Input label="To Date" type="date" value={customEnd} onChange={(e) => setCustomEnd(e.target.value)} />
            </Card>
          )}

          {data.mess.status === 'APPROVED' ? (
            <>
              <AlertBanner
                tone="success"
                action={{ label: 'View Public Storefront →', to: `/mess/${data.mess.slug}` }}
              >
                <strong>Your mess is live on Messora!</strong> Status: {data.mess.live_kitchen_label || (data.mess.is_open ? 'Kitchen Open' : 'Kitchen Closed')}.
              </AlertBanner>
              {(!isEmployee || perms.has('MANAGE_MENU') || perms.has('manage_menus')) && (
                <Card className="flex flex-wrap items-center justify-between gap-3 border-emerald-200/80 p-4">
                  <div>
                    <p className="text-xs font-extrabold uppercase tracking-wide text-[#0F3D2E]">
                      Live Kitchen Operational Controls
                    </p>
                    <p className="text-xs text-slate-600">
                      Instantly pause bookings, mark today Sold Out, toggle Mess Holiday Mode, or download monthly CSV.
                    </p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <Button
                      variant={data.mess.bookings_paused ? 'primary' : 'outline'}
                      disabled={kitchenBusy || !online}
                      onClick={() => void toggleKitchenFlag({ bookings_paused: !data.mess.bookings_paused })}
                      className="min-h-[48px] sm:min-h-[40px] text-xs"
                    >
                      <PauseCircle className="h-4 w-4" />
                      <span>{data.mess.bookings_paused ? 'Resume Bookings' : 'Pause Bookings'}</span>
                    </Button>
                    <Button
                      variant={data.mess.is_sold_out_today ? 'primary' : 'outline'}
                      disabled={kitchenBusy || !online}
                      onClick={() => void toggleKitchenFlag({ is_sold_out_today: !data.mess.is_sold_out_today })}
                      className={`min-h-[48px] sm:min-h-[40px] text-xs ${
                        data.mess.is_sold_out_today ? 'bg-[#E11D48] text-white' : ''
                      }`}
                    >
                      <span>{data.mess.is_sold_out_today ? 'Sold Out (On)' : 'Mark Sold Out'}</span>
                    </Button>
                    <Button
                      variant={data.mess.holiday_mode ? 'primary' : 'outline'}
                      disabled={kitchenBusy || !online}
                      onClick={() => void toggleKitchenFlag({ holiday_mode: !data.mess.holiday_mode })}
                      className="min-h-[48px] sm:min-h-[40px] text-xs"
                    >
                      <span>{data.mess.holiday_mode ? 'Holiday Mode (On)' : 'Holiday Mode'}</span>
                    </Button>
                    {(!isEmployee || perms.has('VIEW_REPORTS')) && (
                      <Button
                        variant="outline"
                        onClick={() => void downloadAuthenticatedFile('/owner/export/monthly-report', 'monthly-menu-report.csv')}
                        className="min-h-[48px] sm:min-h-[40px] text-xs"
                      >
                        <Download className="h-4 w-4 text-[#15803D]" />
                        <span>Monthly CSV</span>
                      </Button>
                    )}
                  </div>
                </Card>
              )}
            </>
          ) : data.mess.status === 'RESUBMISSION_REQUIRED' ? (
            <AlertBanner
              tone="warning"
              title="Resubmission Required by Super Admin"
              action={
                !isEmployee
                  ? { label: 'Edit & Resubmit', onClick: () => setResubmitOpen(true) }
                  : undefined
              }
            >
              Note: {data.mess.admin_review_note || 'Please update your mess details and resubmit.'}
            </AlertBanner>
          ) : (
            <AlertBanner tone="warning" icon={<Clock className="h-5 w-5" />}>
              Status: <strong>{data.mess.status}</strong> —{' '}
              {data.mess.status === 'PENDING'
                ? 'Your registration is in the Super Admin approval queue. Prepare your menu & plans while waiting!'
                : data.mess.admin_review_note || 'Contact Messora support for assistance.'}
            </AlertBanner>
          )}

          {/* 4-Card Animated Bento KPI Grid with Self-Drawing Sparklines */}
          {(() => {
            const mealSpark = data.sales_overview.map((d) => Number(d.meals || 0));
            const orderSpark = data.sales_overview.map((d) => Number(d.orders || 0));
            const revSpark = data.sales_overview.map((d) => Number(d.revenue || 0));
            const subSpark = data.subscription_growth.map((d) => Number(d.requests || 0));
            const kpis = [
              {
                label: 'Active Subscribers',
                count: data.kpis.active_subscriptions,
                prefix: '',
                suffix: '',
                subtext: `${data.kpis.expiring_subscriptions} expiring ≤7d • ${data.kpis.renewed_subscriptions} renewed`,
                icon: <Users className="h-5 w-5" />,
                iconCls: 'bg-emerald-50 text-[#15803D]',
                spark: subSpark.length >= 2 ? subSpark : [0, 0],
                stroke: '#15803D',
              },
              {
                label: "Today's Attendance",
                count: data.kpis.today_attendance,
                prefix: '',
                suffix: ` / ${Math.max(data.kpis.active_subscriptions, data.kpis.active_students)}`,
                subtext: `${data.kpis.today_orders} single orders today`,
                icon: <UtensilsCrossed className="h-5 w-5" />,
                iconCls: 'bg-indigo-50 text-indigo-700',
                spark: mealSpark.length >= 2 ? mealSpark : [0, 0],
                stroke: '#4F46E5',
              },
              ...(showFinancials
                ? [
                    {
                      label: 'Pending Cash & UPI',
                      count: data.kpis.pending_payments_count,
                      prefix: '',
                      suffix: '',
                      subtext: "Chase gently, don't bite • Awaiting review",
                      icon: <Clock className="h-5 w-5" />,
                      iconCls: 'bg-amber-50 text-amber-700',
                      spark: orderSpark.length >= 2 ? orderSpark : [0, 0],
                      stroke: '#F59E0B',
                    },
                    {
                      label: "Today's Recorded Revenue",
                      count: Math.round(Number(data.kpis.revenue_today || 0)),
                      prefix: '₹',
                      suffix: '',
                      subtext: `Month: ₹${Number(data.kpis.monthly_revenue || 0).toFixed(0)} • Est. active: ₹${Number(data.kpis.estimated_active_sub_revenue || 0).toFixed(0)}`,
                      icon: <IndianRupee className="h-5 w-5" />,
                      iconCls: 'bg-emerald-50 text-[#0F3D2E]',
                      spark: revSpark.length >= 2 ? revSpark : [0, 0],
                      stroke: '#0F3D2E',
                    },
                  ]
                : [
                    {
                      label: 'Pending Sub Requests',
                      count: data.kpis.pending_sub_approvals,
                      prefix: '',
                      suffix: '',
                      subtext: 'Awaiting student verification',
                      icon: <Clock className="h-5 w-5" />,
                      iconCls: 'bg-amber-50 text-amber-700',
                      spark: orderSpark.length >= 2 ? orderSpark : [0, 0],
                      stroke: '#F59E0B',
                    },
                    {
                      label: 'Open Complaints',
                      count: data.kpis.pending_complaints,
                      prefix: '',
                      suffix: '',
                      subtext: 'Salt & Pepper feedback queue',
                      icon: <MessageSquareWarning className="h-5 w-5" />,
                      iconCls: 'bg-rose-50 text-[#E11D48]',
                      spark: [0, Math.max(0, data.kpis.pending_complaints)],
                      stroke: '#E11D48',
                    },
                  ]),
            ];

            return (
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                {kpis.map((item, idx) => (
                  <motion.div
                    key={item.label}
                    initial={{ opacity: 0, y: 14 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ ...CARD_LIFT_SPRING, delay: idx * 0.06 }}
                  >
                    <Card className="h-full p-5">
                      <div className="flex items-start justify-between gap-3">
                        <div className="min-w-0 space-y-1">
                          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">{item.label}</p>
                          <p className="text-2xl font-extrabold text-[#0F3D2E] tabular-nums">
                            <AnimatedCounter value={item.count} prefix={item.prefix} suffix={item.suffix} />
                          </p>
                          <p className="text-xs text-slate-600">{item.subtext}</p>
                        </div>
                        <div className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl ${item.iconCls}`}>
                          {item.icon}
                        </div>
                      </div>
                      <SparklineSvg points={item.spark} stroke={item.stroke} className="mt-3 h-7 w-full opacity-85" />
                    </Card>
                  </motion.div>
                ))}
              </div>
            );
          })()}

          {/* The Chapati Calculator + Quick Actions */}
          <div className="grid gap-6 lg:grid-cols-12">
            <Card className="p-5 lg:col-span-8">
              <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-base font-extrabold text-[#0F3D2E]">
                    The Chapati Calculator 🫓 ({data.range.start_date} → {data.range.end_date})
                  </h2>
                  <p className="text-xs text-slate-600">
                    Real Meals Served vs. Single Meal Orders so your kitchen never falls short of rotis.
                  </p>
                </div>
                {data.analytics_unlocked === false && (
                  <Link to="/owner/pricing">
                    <Badge tone="amber">PRO Locked (Showing Today) • Upgrade ₹399/mo</Badge>
                  </Link>
                )}
              </div>
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data.sales_overview}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                    <XAxis dataKey="date" tick={{ fontSize: 11, fill: '#475569' }} />
                    <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: '#475569' }} />
                    <Tooltip />
                    <Legend />
                    <Bar dataKey="meals" name="Consumed (Served)" fill="#15803D" radius={[4, 4, 0, 0]} isAnimationActive animationDuration={750} />
                    <Bar dataKey="orders" name="Single Orders" fill="#F59E0B" radius={[4, 4, 0, 0]} isAnimationActive animationDuration={750} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Card>

            <Card className="space-y-3 p-5 lg:col-span-4">
              <h2 className="text-base font-extrabold text-[#0F3D2E]">Quick Kitchen Controls</h2>
              <div className="grid gap-2.5">
                {(!isEmployee || perms.has('MANAGE_MENU')) && (
                  <Link to={`${basePrefix}/menu`}>
                    <Button variant="primary" className="min-h-[48px] w-full justify-start">
                      <Plus className="h-4 w-4" />
                      <span>Daily Menu 🍲</span>
                    </Button>
                  </Link>
                )}
                {(!isEmployee || perms.has('MANAGE_MEAL_PASSES')) && (
                  <>
                    <Link to={`${basePrefix}/passes`}>
                      <Button variant="outline" className="min-h-[48px] w-full justify-start">
                        <Ticket className="h-4 w-4 text-[#15803D]" />
                        <span>Attendance &amp; Passes 🎟️</span>
                      </Button>
                    </Link>
                    <Link to={`${basePrefix}/attendance`}>
                      <Button variant="outline" className="min-h-[48px] w-full justify-start">
                        <CalendarCheck2 className="h-4 w-4 text-[#15803D]" />
                        <span>Attendance Log &amp; CSV</span>
                      </Button>
                    </Link>
                  </>
                )}
                {(!isEmployee || perms.has('MANAGE_STUDENTS')) && (
                  <Link to={`${basePrefix}/students`}>
                    <Button variant="outline" className="min-h-[48px] w-full justify-start">
                      <Users className="h-4 w-4 text-[#15803D]" />
                      <span>Student Roster</span>
                    </Button>
                  </Link>
                )}
                {!isEmployee && (
                  <>
                    <Link to="/owner/employees">
                      <Button variant="outline" className="min-h-[48px] w-full justify-start">
                        <UserCheck className="h-4 w-4 text-[#15803D]" />
                        <span>Manage Staff</span>
                      </Button>
                    </Link>
                    <Link to="/owner/trust">
                      <Button variant="outline" className="min-h-[48px] w-full justify-start">
                        <ShieldCheck className="h-4 w-4 text-[#15803D]" />
                        <span>Messora Trust Score</span>
                      </Button>
                    </Link>
                  </>
                )}
              </div>
            </Card>
          </div>

          {/* Pending UPI & Cash Approvals + Today's Menu Live Broadcast */}
          <div className="grid gap-6 lg:grid-cols-12">
            {canApprovePayments && (
              <Card className="space-y-4 p-5 lg:col-span-6">
                <div className="flex items-center justify-between">
                  <div>
                    <h2 className="text-base font-extrabold text-[#0F3D2E]">Pending UPI &amp; Cash Approvals 💸</h2>
                    <p className="text-xs text-slate-600">Verify UTR or cash in hand before activating passes.</p>
                  </div>
                  <Link to={`${basePrefix}/payments`} className="text-xs font-extrabold text-[#15803D] hover:underline">
                    View Queue →
                  </Link>
                </div>

                {!pendingPayments || pendingPayments.length === 0 ? (
                  <p className="rounded-xl bg-[#FAFBF9] p-4 text-sm text-slate-600">
                    All caught up! Zero pending Cash or UPI approvals right now.
                  </p>
                ) : (
                  <div className="space-y-3">
                    <AnimatePresence mode="popLayout">
                    {pendingPayments.map((p) => (
                      <motion.div
                        key={p.id}
                        layout
                        initial={{ opacity: 0, y: 12 }}
                        animate={{ opacity: 1, y: 0 }}
                        exit={{ opacity: 0, x: 48, scale: 0.94 }}
                        transition={CARD_LIFT_SPRING}
                        className="space-y-2 rounded-2xl border border-slate-200 bg-[#FAFBF9] p-4"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div>
                            <p className="font-extrabold text-[#0F3D2E]">
                              {p.student_name} • <span className="tabular-nums">₹{p.amount_inr.toFixed(0)}</span>
                            </p>
                            <p className="text-xs text-slate-600">
                              Method: <strong>{p.method}</strong> • {p.target_type.replace('_', ' ')}
                            </p>
                          </div>
                          {p.utr_number && (
                            <span className="rounded-lg border border-slate-300 bg-white px-2.5 py-1 font-mono text-xs font-extrabold text-[#0F3D2E]">
                              UTR: {p.utr_number}
                            </span>
                          )}
                        </div>
                        {p.student_note && (
                          <p className="rounded-lg bg-white px-3 py-1.5 text-xs text-slate-700">
                            Note: &ldquo;{p.student_note}&rdquo;
                          </p>
                        )}
                        <div className="flex flex-wrap gap-2 pt-1">
                          <Button
                            className="min-h-[48px] sm:min-h-[44px] flex-1 bg-[#15803D] px-3 text-xs text-white"
                            disabled={payActionId === p.id || !online}
                            onClick={() => void handlePaymentDecision(p.id, 'approve')}
                          >
                            <CheckCircle2 className="h-4 w-4" />
                            <span>Approve &amp; Activate</span>
                          </Button>
                          <Button
                            variant="outline"
                            className="min-h-[48px] sm:min-h-[44px] px-3 text-xs text-[#E11D48] hover:bg-red-50"
                            disabled={payActionId === p.id || !online}
                            onClick={() => void handlePaymentDecision(p.id, 'reject')}
                          >
                            <XCircle className="h-4 w-4" />
                            <span>Reject</span>
                          </Button>
                        </div>
                      </motion.div>
                    ))}
                    </AnimatePresence>
                  </div>
                )}
              </Card>
            )}

            <Card className={`space-y-4 p-5 ${canApprovePayments ? 'lg:col-span-6' : 'lg:col-span-12'}`}>
              <div className="flex items-center justify-between">
                <div>
                  <h2 className="text-base font-extrabold text-[#0F3D2E]">Today&apos;s Menu Live Broadcast 🍲</h2>
                  <p className="text-xs text-slate-600">What Shirpur students currently see on your storefront.</p>
                </div>
                {(!isEmployee || perms.has('MANAGE_MENU')) && (
                  <Link to={`${basePrefix}/menu`} className="text-xs font-extrabold text-[#15803D] hover:underline">
                    Edit Today&apos;s Menu →
                  </Link>
                )}
              </div>

              <div className="grid gap-3 sm:grid-cols-2">
                {[
                  { label: 'Morning / Lunch', item: liveMenu?.morning },
                  { label: 'Evening / Dinner', item: liveMenu?.evening },
                ].map((block) => (
                  <div key={block.label} className="space-y-2 rounded-2xl border border-slate-200 bg-[#FAFBF9] p-4">
                    <div className="flex items-center justify-between">
                      <Badge tone="emerald">{block.label}</Badge>
                      {block.item?.opening_time && (
                        <span className="text-xs font-bold text-slate-600 tabular-nums">
                          {block.item.opening_time} – {block.item.closing_time}
                        </span>
                      )}
                    </div>
                    {block.item ? (
                      <>
                        {block.item.photo_url && (
                          <img
                            src={resolveAssetUrl(block.item.photo_url)}
                            alt={block.label}
                            className="h-24 w-full rounded-xl object-cover"
                          />
                        )}
                        <p className="text-xs font-bold text-[#1E293B]">
                          {block.item.dishes_text || block.item.items_summary}
                        </p>
                      </>
                    ) : (
                      <p className="text-xs text-slate-500">Not published yet for today.</p>
                    )}
                  </div>
                ))}
              </div>
            </Card>
          </div>

          <RoleNotificationsSection />

          {/* Recent Activities powered by audit_logs */}
          <Card className="p-5">
            <h2 className="mb-3 flex items-center gap-2 text-base font-extrabold text-[#0F3D2E]">
              <Activity className="h-4.5 w-4.5 text-[#15803D]" />
              <span>Recent Kitchen &amp; Ledger Logs</span>
            </h2>
            {data.recent_activities.length === 0 ? (
              <p className="text-sm text-slate-500">No recent activity yet.</p>
            ) : (
              <div className="divide-y divide-slate-100">
                {data.recent_activities.map((log) => (
                  <div key={log.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5 text-sm">
                    <div>
                      <p className="font-semibold text-slate-900">{log.summary}</p>
                      <p className="text-xs text-slate-500">
                        {log.actor_name} ({log.actor_role}) • {log.action}
                      </p>
                    </div>
                    <span className="text-xs text-slate-500 tabular-nums">
                      {new Date(log.created_at).toLocaleString()}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>
      )}

      <Modal open={resubmitOpen} onClose={() => setResubmitOpen(false)} title="Resubmit Mess for Approval">
        <form onSubmit={handleResubmit} className="space-y-4">
          <Input
            label="Updated Registered Address"
            value={resubmitForm.registered_address}
            onChange={(e) => setResubmitForm({ ...resubmitForm, registered_address: e.target.value })}
            placeholder="Leave blank to keep existing"
          />
          <Textarea
            label="Updated Description"
            rows={3}
            value={resubmitForm.description}
            onChange={(e) => setResubmitForm({ ...resubmitForm, description: e.target.value })}
            placeholder="Describe updates made for Super Admin review"
          />
          <Button type="submit" className="min-h-[48px] w-full">
            Submit Resubmission
          </Button>
        </form>
      </Modal>
    </OwnerLayout>
  );
}
