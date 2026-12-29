import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  CalendarCheck2,
  CreditCard,
  Download,
  FileText,
  ShieldCheck,
  Ticket,
  Utensils,
} from 'lucide-react';
import { PublicLayout } from '../../components/layout/Layouts';
import { RoleNotificationsSection } from '../../components/notifications/NotificationCards';
import { DigitalReceiptModal } from '../../components/payments/DigitalReceiptModal';
import { PaymentCheckoutModal } from '../../components/payments/PaymentCheckoutModal';
import {
  AlertBanner,
  Badge,
  Button,
  Card,
  EmptyState,
  Modal,
  Select,
  Skeleton,
  statusBadgeTone,
  useOnlineStatus,
} from '../../components/ui/Primitives';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { ApiError, apiRequest, downloadAuthenticatedFile } from '../../lib/api';
import { IndividualMealOrder, PaymentItem, SubscriptionItem } from '../../types';

export function StudentOrdersPage({ mode = 'orders' }: { mode?: 'orders' | 'subscriptions' }) {
  const { user, logout } = useAuth();
  const { showToast } = useToast();
  const online = useOnlineStatus();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [payTarget, setPayTarget] = useState<{
    type: 'SUBSCRIPTION' | 'INDIVIDUAL_MEAL';
    id: string;
    title: string;
    amountInr: number;
  } | null>(null);
  const [claimSub, setClaimSub] = useState<SubscriptionItem | null>(null);
  const [claimSlot, setClaimSlot] = useState<'BREAKFAST' | 'LUNCH' | 'DINNER'>('LUNCH');
  const [policyViewer, setPolicyViewer] = useState<SubscriptionItem | null>(null);
  const [receiptTarget, setReceiptTarget] = useState<PaymentItem | null>(null);

  const { data: orders, isLoading: ordersLoading } = useQuery({
    queryKey: ['my-individual-orders'],
    queryFn: () => apiRequest<IndividualMealOrder[]>('/marketplace/my-orders'),
    enabled: user?.role === 'STUDENT' && mode === 'orders',
  });

  const { data: payments } = useQuery({
    queryKey: ['student-payments'],
    queryFn: () => apiRequest<PaymentItem[]>('/student/payments'),
    enabled: user?.role === 'STUDENT' && mode === 'orders',
  });

  const { data: subs, isLoading: subsLoading } = useQuery({
    queryKey: ['student-subscriptions'],
    queryFn: () => apiRequest<SubscriptionItem[]>('/student/subscriptions'),
    enabled: user?.role === 'STUDENT' && mode === 'subscriptions',
  });

  const refreshAll = () => {
    queryClient.invalidateQueries({ queryKey: ['student-subscriptions'] });
    queryClient.invalidateQueries({ queryKey: ['my-individual-orders'] });
    queryClient.invalidateQueries({ queryKey: ['student-payments'] });
    queryClient.invalidateQueries({ queryKey: ['notifications'] });
  };

  const claimMealPass = async () => {
    if (!claimSub) return;
    try {
      const pass = await apiRequest<{ id: string }>('/student/passes/claim', {
        method: 'POST',
        body: JSON.stringify({ subscription_id: claimSub.id, meal_slot: claimSlot }),
      });
      showToast('Digital Meal Pass generated!', 'success');
      setClaimSub(null);
      navigate(`/passes/${pass.id}`);
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Could not claim meal pass', 'error');
    }
  };

  const cancelSub = async (s: SubscriptionItem) => {
    try {
      const res = await apiRequest<SubscriptionItem>(`/student/subscriptions/${s.id}/cancel`, {
        method: 'POST',
        body: JSON.stringify({ reason: 'Cancelled by student' }),
      });
      showToast(
        res.refund_amount_paise > 0
          ? `Cancelled under Policy v${res.policy_version}. Refund: ₹${(res.refund_amount_paise / 100).toFixed(0)}`
          : `Subscription cancelled under Policy v${res.policy_version}.`,
        'info'
      );
      refreshAll();
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Cannot cancel subscription', 'error');
    }
  };

  return (
    <PublicLayout>
      <div className="mx-auto max-w-5xl px-4 py-6 sm:px-6 sm:py-8">
        <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-extrabold text-[#0F3D2E]">
              {mode === 'subscriptions' ? 'My Subscriptions' : 'My Meal Orders & Receipts'}
            </h1>
            <p className="text-sm text-gray-500">
              {user
                ? `Signed in as ${user.full_name} (${user.mobile_number || user.email})`
                : 'Sign in as a student to manage your subscriptions, orders, and receipts.'}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Link to="/passes">
              <Button variant="outline">
                <Ticket className="h-4 w-4" />
                <span>Meal Passes</span>
              </Button>
            </Link>
            {user?.role === 'STUDENT' && (
              <Button
                variant="outline"
                disabled={!online}
                onClick={async () => {
                  try {
                    await downloadAuthenticatedFile('/student/export', 'messora-my-data.json');
                    showToast('Personal data exported as JSON.', 'success');
                  } catch (err) {
                    showToast(err instanceof ApiError ? err.message : 'Export failed', 'error');
                  }
                }}
              >
                <Download className="h-4 w-4" />
                <span>Download My Data</span>
              </Button>
            )}
            {user && (
              <Button
                variant="ghost"
                onClick={async () => {
                  await logout();
                  navigate('/login', { replace: true });
                }}
              >
                Log Out
              </Button>
            )}
          </div>
        </div>

        {!user ? (
          <EmptyState
            icon={<Ticket className="h-6 w-6" />}
            title="Sign in to view your account"
            description="Manage multi-mess subscriptions, single meal orders, and verified receipts."
            action={
              <Link to="/login">
                <Button>Go to Login</Button>
              </Link>
            }
          />
        ) : mode === 'subscriptions' ? (
          subsLoading ? (
            <Skeleton className="h-56" />
          ) : !subs || subs.length === 0 ? (
            <EmptyState
              icon={<CalendarCheck2 className="h-6 w-6" />}
              title="No subscriptions yet"
              description="Subscribe to one or multiple Shirpur messes simultaneously (e.g., Breakfast at Sai Mess, Lunch at Krishna Mess)."
              action={
                <Link to="/explore?purchase_type=SUBSCRIPTION">
                  <Button>Browse Subscription Plans</Button>
                </Link>
              }
            />
          ) : (
            <div className="space-y-4">
              {subs.map((s) => {
                const canPay = s.request_status === 'APPROVED' && s.payment_status !== 'PAID';
                const canClaim = s.subscription_status === 'ACTIVE';
                const progressPct =
                  s.plan_type === 'MEAL_COUNT' && s.total_meals
                    ? ((s.remaining_meals ?? 0) / s.total_meals) * 100
                    : s.days_remaining != null
                      ? Math.min(100, (s.days_remaining / s.plan_duration_days) * 100)
                      : 0;

                return (
                  <Card key={s.id} className="space-y-4 p-5">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <Badge tone="indigo">{s.plan_type === 'MEAL_COUNT' ? 'Meal Pack' : 'Monthly Plan'}</Badge>
                          <Badge tone={statusBadgeTone(s.request_status)}>
                            {s.request_status.replace('_', ' ')}
                          </Badge>
                          <Badge tone={statusBadgeTone(s.subscription_status)}>{s.subscription_status}</Badge>
                          <Badge tone={statusBadgeTone(s.payment_status)}>{s.payment_status}</Badge>
                        </div>
                        <h3 className="mt-2 text-lg font-extrabold text-gray-900">
                          {s.mess_name} — {s.plan_name}
                        </h3>
                        <p className="text-xs text-gray-500 tabular-nums">
                          {s.mess_area} • Slots: {s.included_slots.join(', ')}
                          {s.start_date && ` • Valid ${s.start_date} to ${s.end_date}`}
                        </p>
                      </div>
                      <div className="text-right">
                        <p className="text-xs text-gray-500">Plan Amount</p>
                        <p className="text-2xl font-extrabold text-[#0F3D2E] tabular-nums">
                          ₹{s.amount_inr.toFixed(0)}
                        </p>
                      </div>
                    </div>

                    {canClaim && (
                      <div className="space-y-1.5 rounded-xl bg-emerald-50/50 p-3">
                        <div className="flex justify-between text-xs font-bold text-[#0F3D2E] tabular-nums">
                          <span>
                            {s.plan_type === 'MEAL_COUNT'
                              ? `${s.remaining_meals} of ${s.total_meals} meals remaining`
                              : `${s.days_remaining ?? 0} days remaining`}
                          </span>
                          <span>{Math.round(progressPct)}%</span>
                        </div>
                        <div className="h-2 overflow-hidden rounded-full bg-emerald-100">
                          <div
                            className="h-full rounded-full bg-[#16A34A]"
                            style={{ width: `${progressPct}%` }}
                          />
                        </div>
                      </div>
                    )}

                    {s.rejection_reason && (
                      <AlertBanner tone="error" title="Declined">
                        {s.rejection_reason}
                      </AlertBanner>
                    )}

                    {s.latest_payment?.status === 'PENDING_OWNER_APPROVAL' && (
                      <AlertBanner tone="warning">
                        {s.latest_payment.method === 'UPI_DIRECT'
                          ? `UPI payment submitted (UTR ${s.latest_payment.utr_number}) — waiting for ${s.mess_name} owner verification.`
                          : `Cash payment request sent — waiting for ${s.mess_name} to approve at the counter.`}
                      </AlertBanner>
                    )}

                    {s.latest_payment?.status === 'REJECTED' && (
                      <AlertBanner tone="error">
                        Last payment attempt declined: {s.latest_payment.rejection_reason || 'Please retry payment.'}
                      </AlertBanner>
                    )}

                    {s.latest_payment?.method === 'CASH' && s.latest_payment?.status === 'INITIATED' && (
                      <AlertBanner tone="warning">
                        Cash payment selected — visit {s.mess_name} counter for owner/staff confirmation.
                      </AlertBanner>
                    )}

                    <div className="flex flex-wrap items-center gap-2.5 border-t border-gray-100 pt-3">
                      {canClaim && (
                        <Button
                          disabled={!online}
                          onClick={() => {
                            setClaimSub(s);
                            setClaimSlot((s.included_slots[0] as 'BREAKFAST' | 'LUNCH' | 'DINNER') || 'LUNCH');
                          }}
                        >
                          <Ticket className="h-4 w-4" />
                          <span>Claim Today&apos;s Meal</span>
                        </Button>
                      )}
                      {canPay && (
                        <Button
                          disabled={!online}
                          onClick={() =>
                            setPayTarget({
                              type: 'SUBSCRIPTION',
                              id: s.id,
                              title: `${s.mess_name} — ${s.plan_name}`,
                              amountInr: s.amount_inr,
                            })
                          }
                        >
                          <CreditCard className="h-4 w-4" />
                          <span>Pay via UPI or Cash</span>
                        </Button>
                      )}
                      <Button variant="outline" onClick={() => setPolicyViewer(s)}>
                        <ShieldCheck className="h-4 w-4" />
                        <span>Accepted Policy (v{s.policy_version})</span>
                      </Button>
                      {s.subscription_status !== 'CANCELLED' && s.subscription_status !== 'EXPIRED' && s.request_status !== 'REJECTED' && (
                        <Button variant="ghost" className="text-red-600 hover:bg-red-50" onClick={() => cancelSub(s)}>
                          Cancel Plan
                        </Button>
                      )}
                    </div>
                  </Card>
                );
              })}
            </div>
          )
        ) : ordersLoading ? (
          <div className="space-y-3">
            <Skeleton className="h-32" />
            <Skeleton className="h-32" />
          </div>
        ) : (
          <div className="space-y-8">
            <div className="space-y-4">
              <h2 className="text-lg font-extrabold text-gray-900">Individual Meal Orders</h2>
              {!orders || orders.length === 0 ? (
                <EmptyState
                  icon={<Utensils className="h-6 w-6" />}
                  title="No single-meal orders yet"
                  description="Explore verified Shirpur messes and order a single meal without any subscription commitment."
                  action={
                    <Link to="/explore">
                      <Button>Explore Messes</Button>
                    </Link>
                  }
                />
              ) : (
                orders.map((o) => (
                  <Card key={o.id} className="space-y-3 p-5">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-sm font-extrabold text-[#0F3D2E] tabular-nums">{o.order_code}</span>
                          <Badge tone={statusBadgeTone(o.order_status)}>{o.order_status}</Badge>
                          <Badge tone={statusBadgeTone(o.payment_status)}>{o.payment_status}</Badge>
                        </div>
                        <h3 className="mt-1.5 text-lg font-bold text-gray-900">
                          {o.mess_name} • {o.slot} × {o.quantity}
                        </h3>
                        <p className="text-xs text-gray-500 tabular-nums">
                          Meal Date: {o.meal_date} • Area: {o.mess_area}
                        </p>
                      </div>
                      <div className="flex flex-col items-end gap-2">
                        <p className="text-2xl font-extrabold text-gray-900 tabular-nums">
                          ₹{Number(o.total_amount).toFixed(0)}
                        </p>
                        {o.payment_status === 'UNPAID' && o.order_status !== 'CANCELLED' && (
                          <Button
                            disabled={!online}
                            onClick={() =>
                              setPayTarget({
                                type: 'INDIVIDUAL_MEAL',
                                id: o.id,
                                title: `${o.mess_name} • ${o.slot} (${o.meal_date})`,
                                amountInr: Number(o.total_amount),
                              })
                            }
                          >
                            Pay Now
                          </Button>
                        )}
                      </div>
                    </div>
                  </Card>
                ))
              )}
            </div>

            {payments && payments.length > 0 && (
              <div className="space-y-3">
                <h2 className="text-lg font-extrabold text-gray-900">Payment History &amp; Receipts</h2>
                {payments.map((p) => (
                  <Card key={p.id} className="flex flex-wrap items-center justify-between gap-3 p-4">
                    <div>
                      <div className="flex items-center gap-2">
                        <Badge
                          tone={
                            p.method === 'UPI_DIRECT' || p.method === 'RAZORPAY_UPI' || p.method === 'ONLINE'
                              ? 'indigo'
                              : 'amber'
                          }
                        >
                          {p.method === 'RAZORPAY_UPI' ? 'UPI / Razorpay' : p.method === 'UPI_DIRECT' ? 'UPI' : p.method}
                        </Badge>
                        <Badge tone={statusBadgeTone(p.status)}>{p.status.replace(/_/g, ' ')}</Badge>
                        {p.receipt_number && (
                          <span className="text-xs font-extrabold text-[#0F3D2E] tabular-nums">{p.receipt_number}</span>
                        )}
                      </div>
                      <p className="mt-1 text-sm font-bold text-gray-900">
                        {p.mess_name} • {String(p.receipt_metadata?.plan_name || p.receipt_metadata?.label || p.target_type)}
                      </p>
                      {p.utr_number && (
                        <p className="font-mono text-xs text-gray-600">UTR: {p.utr_number}</p>
                      )}
                      {p.rejection_reason && (
                        <p className="text-xs text-red-600">Declined: {p.rejection_reason}</p>
                      )}
                    </div>
                    <div className="flex items-center gap-3">
                      <span className="text-lg font-extrabold text-gray-900 tabular-nums">
                        ₹{p.amount_inr.toFixed(0)}
                      </span>
                      {(p.status === 'VERIFIED' || p.status === 'APPROVED') && (
                        <Button variant="outline" onClick={() => setReceiptTarget(p)}>
                          <FileText className="h-4 w-4" />
                          <span>Receipt</span>
                        </Button>
                      )}
                    </div>
                  </Card>
                ))}
              </div>
            )}
            {user.role === 'STUDENT' && (
              <div className="mt-8">
                <RoleNotificationsSection />
              </div>
            )}
          </div>
        )}
      </div>

      {payTarget && (
        <PaymentCheckoutModal
          open={Boolean(payTarget)}
          onClose={() => setPayTarget(null)}
          targetType={payTarget.type}
          targetId={payTarget.id}
          title={payTarget.title}
          amountInr={payTarget.amountInr}
          onSuccess={() => refreshAll()}
        />
      )}

      {/* Claim Today's Meal Modal */}
      <Modal
        open={Boolean(claimSub)}
        onClose={() => setClaimSub(null)}
        title={`Claim Today's Meal — ${claimSub?.mess_name || ''}`}
      >
        {claimSub && (
          <div className="space-y-4">
            <Select
              label="Select Meal Slot"
              value={claimSlot}
              onChange={(e) => setClaimSlot(e.target.value as 'BREAKFAST' | 'LUNCH' | 'DINNER')}
            >
              {claimSub.included_slots.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </Select>
            <Button className="w-full min-h-[48px]" onClick={claimMealPass} disabled={!online}>
              Generate Live Digital Meal Pass
            </Button>
          </div>
        )}
      </Modal>

      {/* Policy Snapshot Viewer */}
      <Modal
        open={Boolean(policyViewer)}
        onClose={() => setPolicyViewer(null)}
        title={`Frozen Policy Snapshot (v${policyViewer?.policy_version || 1})`}
      >
        {policyViewer && (
          <div className="space-y-2 text-sm text-gray-700">
            <p>
              <strong>Cancellation Allowed:</strong>{' '}
              {policyViewer.policy_snapshot.cancellation_allowed ? 'Yes' : 'No'}
            </p>
            <p>
              <strong>Refund Rule:</strong>{' '}
              {String(policyViewer.policy_snapshot.refund_rule || '').replace('_', ' ')} (
              {String(policyViewer.policy_snapshot.refund_percentage || 0)}%)
            </p>
            {Boolean(policyViewer.policy_snapshot.custom_terms) && (
              <p className="rounded-xl bg-gray-50 p-3 text-xs">
                {String(policyViewer.policy_snapshot.custom_terms)}
              </p>
            )}
          </div>
        )}
      </Modal>

      {/* Printable / Downloadable Digital Receipt Modal */}
      <DigitalReceiptModal payment={receiptTarget} onClose={() => setReceiptTarget(null)} />
    </PublicLayout>
  );
}
