import React, { useMemo, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { ArrowLeft, CheckCircle2, Clock, CreditCard, ShieldCheck } from 'lucide-react';
import { PublicLayout } from '../../components/layout/Layouts';
import { EmailOtpVerification } from '../../components/ui/EmailOtpVerification';
import { PaymentCheckoutModal } from '../../components/payments/PaymentCheckoutModal';
import {
  Badge,
  Button,
  Card,
  Input,
  Modal,
  Select,
  Skeleton,
  useOnlineStatus,
} from '../../components/ui/Primitives';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { ApiError, apiRequest } from '../../lib/api';
import { AuthResponse, IndividualMealOrder, MarketplaceMessDetail } from '../../types';

function formatLocalDate(offsetDays = 0): string {
  const d = new Date();
  d.setDate(d.getDate() + offsetDays);
  return d.toISOString().slice(0, 10);
}

export function MealCheckoutPage() {
  const { messId } = useParams<{ messId: string }>();
  const [searchParams] = useSearchParams();
  const slug = searchParams.get('slug') || '';
  const initialSlot = (searchParams.get('slot') as 'BREAKFAST' | 'LUNCH' | 'DINNER') || 'LUNCH';

  const { user, setSession } = useAuth();
  const { showToast } = useToast();
  const online = useOnlineStatus();
  const navigate = useNavigate();

  const [slot, setSlot] = useState<'BREAKFAST' | 'LUNCH' | 'DINNER'>(initialSlot);
  const [mealDate, setMealDate] = useState<string>(formatLocalDate(0));
  const [quantity, setQuantity] = useState<number>(1);
  const [notes, setNotes] = useState('');
  const [policyAccepted, setPolicyAccepted] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const [createdOrder, setCreatedOrder] = useState<IndividualMealOrder | null>(null);
  const [payModalOpen, setPayModalOpen] = useState(false);
  const [authModalOpen, setAuthModalOpen] = useState(false);
  const [authMode, setAuthMode] = useState<'SIGNUP' | 'LOGIN'>('SIGNUP');
  const [authForm, setAuthForm] = useState({
    full_name: '',
    mobile_number: '',
    email: '',
    password: '',
    identifier: '',
  });
  const [authSubmitting, setAuthSubmitting] = useState(false);
  const [quickEmailToken, setQuickEmailToken] = useState<string | null>(null);

  const { data: mess, isLoading } = useQuery({
    queryKey: ['checkout-mess-detail', slug],
    queryFn: () => apiRequest<MarketplaceMessDetail>(`/marketplace/messes/${slug}`, { skipAuth: true }),
    enabled: Boolean(slug),
  });

  const selectedConfig = useMemo(
    () => mess?.individual_meal_configs.find((c) => c.slot === slot),
    [mess, slot]
  );

  const totalAmount = (selectedConfig?.price ?? 0) * quantity;

  const submitOrder = async () => {
    if (!messId) return;
    if (!policyAccepted) {
      showToast('Please accept the cancellation & refund policy to continue.', 'error');
      return;
    }
    if (!user) {
      setAuthModalOpen(true);
      return;
    }
    if (user.role !== 'STUDENT') {
      showToast('Please sign in with a Student account to place meal orders.', 'error');
      return;
    }

    setSubmitting(true);
    try {
      const order = await apiRequest<IndividualMealOrder>('/marketplace/individual-orders', {
        method: 'POST',
        body: JSON.stringify({
          mess_id: messId,
          meal_date: mealDate,
          slot,
          quantity,
          policy_accepted: true,
          notes: notes.trim() || undefined,
        }),
      });
      setCreatedOrder(order);
      setPayModalOpen(true);
      showToast(`Order ${order.order_code} created — choose UPI or Cash payment.`, 'success');
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : 'Unable to create meal order.';
      showToast(msg, 'error');
    } finally {
      setSubmitting(false);
    }
  };

  const handleQuickAuth = async (e: React.FormEvent) => {
    e.preventDefault();
    setAuthSubmitting(true);
    try {
      let authRes: AuthResponse;
      if (authMode === 'SIGNUP') {
        if (!quickEmailToken) {
          showToast('Please verify your email address with OTP before continuing.', 'error');
          setAuthSubmitting(false);
          return;
        }
        authRes = await apiRequest<AuthResponse>('/auth/register', {
          method: 'POST',
          skipAuth: true,
          body: JSON.stringify({
            full_name: authForm.full_name,
            mobile_number: authForm.mobile_number,
            email: authForm.email,
            email_verification_token: quickEmailToken,
            password: authForm.password,
            city: 'Shirpur',
          }),
        });
      } else {
        authRes = await apiRequest<AuthResponse>('/auth/login', {
          method: 'POST',
          skipAuth: true,
          body: JSON.stringify({
            identifier: authForm.identifier,
            password: authForm.password,
          }),
        });
      }
      setSession(authRes);
      setAuthModalOpen(false);
      showToast(`Welcome, ${authRes.user.full_name}! Click Confirm Order to finish.`, 'success');
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Authentication failed', 'error');
    } finally {
      setAuthSubmitting(false);
    }
  };

  return (
    <PublicLayout>
      <div className="mx-auto max-w-3xl px-4 py-6 sm:px-6">
        <Link
          to={slug ? `/mess/${slug}` : '/explore'}
          className="mb-4 inline-flex items-center gap-1.5 text-sm font-semibold text-[#15803D]"
        >
          <ArrowLeft className="h-4 w-4" />
          <span>Back to Mess Details</span>
        </Link>

        {isLoading ? (
          <Skeleton className="h-80" />
        ) : createdOrder ? (
          <Card className="space-y-5 border-emerald-200 p-6 sm:p-8">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <Badge tone="amber">{createdOrder.order_status} • {createdOrder.payment_status}</Badge>
                <h1 className="mt-2 text-2xl font-extrabold text-[#0F3D2E]">Complete Payment for Your Meal Pass</h1>
                <p className="text-sm text-gray-500 tabular-nums">Order Code: {createdOrder.order_code}</p>
              </div>
              <div className="text-right">
                <p className="text-xs font-semibold text-gray-500">Total Payable</p>
                <p className="text-3xl font-extrabold text-gray-900 tabular-nums">
                  ₹{Number(createdOrder.total_amount).toFixed(0)}
                </p>
              </div>
            </div>

            <div className="grid gap-3 rounded-2xl bg-[#FAFBF9] p-4 text-sm sm:grid-cols-2">
              <div>
                <p className="text-xs font-semibold text-gray-500">Mess</p>
                <p className="font-bold text-gray-900">
                  {createdOrder.mess_name} ({createdOrder.mess_area})
                </p>
              </div>
              <div>
                <p className="text-xs font-semibold text-gray-500">Meal Date &amp; Slot</p>
                <p className="font-bold text-gray-900 tabular-nums">
                  {createdOrder.meal_date} • {createdOrder.slot} (Qty: {createdOrder.quantity})
                </p>
              </div>
            </div>

            <div className="rounded-2xl border border-emerald-200 bg-emerald-50/70 p-4 text-sm">
              <p className="flex items-center gap-1.5 font-bold text-[#0F3D2E]">
                <ShieldCheck className="h-4 w-4 text-[#16A34A]" />
                Immutable Policy Receipt Locked (v{createdOrder.policy_acceptance.policy_version})
              </p>
              <p className="mt-1 text-xs text-gray-700">
                Rule: {String(createdOrder.policy_acceptance.policy_snapshot.refund_rule || '').replace('_', ' ')} •
                Deadline: {String(createdOrder.policy_acceptance.policy_snapshot.cancellation_deadline_hours)}h before
                meal.
              </p>
            </div>

            <div className="flex flex-wrap gap-3">
              <Button onClick={() => setPayModalOpen(true)} disabled={!online}>
                <CreditCard className="h-4 w-4" />
                <span>Pay via UPI or Cash</span>
              </Button>
              <Link to="/passes">
                <Button variant="outline">View Meal Passes</Button>
              </Link>
              <Link to="/my-orders">
                <Button variant="ghost">My Orders</Button>
              </Link>
            </div>
          </Card>
        ) : (
          <Card className="space-y-6 p-5 sm:p-8">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-gray-100 pb-4">
              <div>
                <Badge tone="saffron">Single Meal Checkout</Badge>
                <h1 className="mt-1.5 text-2xl font-extrabold text-[#0F3D2E]">
                  {mess?.name || 'Individual Meal Order'}
                </h1>
                {mess && (
                  <p className="text-sm text-gray-500">
                    {mess.area}, {mess.city}
                  </p>
                )}
              </div>
              {selectedConfig && (
                <div className="text-right">
                  <p className="text-xs text-gray-500">Unit Price</p>
                  <p className="text-2xl font-extrabold text-[#0F3D2E] tabular-nums">
                    ₹{Number(selectedConfig.price).toFixed(0)}
                  </p>
                </div>
              )}
            </div>

            <div className="grid gap-4 sm:grid-cols-3">
              <Select
                label="Meal Slot"
                value={slot}
                onChange={(e) => setSlot(e.target.value as 'BREAKFAST' | 'LUNCH' | 'DINNER')}
              >
                {(mess?.individual_meal_configs || [])
                  .filter((c) => c.is_enabled)
                  .map((c) => (
                    <option key={c.slot} value={c.slot}>
                      {c.slot} (₹{Number(c.price).toFixed(0)})
                    </option>
                  ))}
              </Select>

              <Input
                label="Meal Date"
                type="date"
                min={formatLocalDate(0)}
                max={formatLocalDate(7)}
                value={mealDate}
                onChange={(e) => setMealDate(e.target.value)}
              />

              <Input
                label="Quantity"
                type="number"
                min={1}
                max={10}
                value={quantity}
                onChange={(e) => setQuantity(Math.max(1, Math.min(10, Number(e.target.value) || 1)))}
              />
            </div>

            {selectedConfig?.cutoff_time && (
              <div className="flex items-center gap-2 rounded-xl bg-gray-50 px-3.5 py-2.5 text-xs font-semibold text-gray-700 tabular-nums">
                <Clock className="h-4 w-4 text-[#16A34A]" />
                <span>
                  Same-day cutoff: {selectedConfig.cutoff_time}
                  {selectedConfig.daily_limit != null &&
                    ` • Remaining today: ${selectedConfig.remaining_today ?? selectedConfig.daily_limit}`}
                </span>
              </div>
            )}

            <Input
              label="Optional Note (e.g., less spicy, Jain)"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Any quick preference for the kitchen"
            />

            {mess?.individual_meal_policy && (
              <div className="space-y-3 rounded-2xl border border-orange-200 bg-orange-50/60 p-4">
                <p className="text-sm font-bold text-[#C2410C]">
                  {mess.name}&apos;s Individual Meal Cancellation &amp; Refund Policy (v
                  {mess.individual_meal_policy.version_number})
                </p>
                <ul className="space-y-1 text-xs text-gray-700">
                  <li>
                    • Cancellation:{' '}
                    <strong>{mess.individual_meal_policy.cancellation_allowed ? 'Allowed' : 'Not Allowed'}</strong>{' '}
                    (deadline {mess.individual_meal_policy.cancellation_deadline_hours}h before meal)
                  </li>
                  <li>
                    • Refund Rule: <strong>{mess.individual_meal_policy.refund_rule.replace('_', ' ')}</strong> (
                    {mess.individual_meal_policy.refund_percentage}%)
                  </li>
                  {mess.individual_meal_policy.custom_terms && <li>• {mess.individual_meal_policy.custom_terms}</li>}
                </ul>

                <label className="flex min-h-[44px] cursor-pointer items-start gap-2.5 rounded-xl border border-orange-200 bg-white p-3">
                  <input
                    type="checkbox"
                    checked={policyAccepted}
                    onChange={(e) => setPolicyAccepted(e.target.checked)}
                    className="mt-0.5 h-5 w-5 accent-[#16A34A]"
                  />
                  <span className="text-sm font-semibold text-gray-800">
                    I have read and accept {mess.name}&apos;s individual meal cancellation &amp; refund policy.
                  </span>
                </label>
              </div>
            )}

            <div className="flex flex-col items-stretch justify-between gap-4 border-t border-gray-100 pt-4 sm:flex-row sm:items-center">
              <div>
                <p className="text-xs font-semibold text-gray-500">Order Total ({quantity} meal)</p>
                <p className="text-2xl font-extrabold text-[#0F3D2E] tabular-nums">₹{totalAmount.toFixed(0)}</p>
              </div>
              <Button
                onClick={submitOrder}
                disabled={submitting || !online || !selectedConfig?.is_enabled}
                className="min-h-[48px] px-7"
              >
                <CheckCircle2 className="h-4 w-4" />
                <span>{submitting ? 'Creating Order...' : user ? 'Proceed to Payment' : 'Continue to Order'}</span>
              </Button>
            </div>
          </Card>
        )}
      </div>

      {createdOrder && (
        <PaymentCheckoutModal
          open={payModalOpen}
          onClose={() => setPayModalOpen(false)}
          targetType="INDIVIDUAL_MEAL"
          targetId={createdOrder.id}
          title={`${createdOrder.mess_name} • ${createdOrder.slot} (${createdOrder.meal_date})`}
          amountInr={Number(createdOrder.total_amount)}
          onSuccess={(mode) => {
            if (mode === 'ONLINE') {
              navigate('/passes');
            }
          }}
        />
      )}

      <Modal
        open={authModalOpen}
        onClose={() => setAuthModalOpen(false)}
        title={authMode === 'SIGNUP' ? 'Quick Student Signup to Complete Order' : 'Student Sign In'}
      >
        <div className="mb-4 flex gap-2">
          <Button
            type="button"
            variant={authMode === 'SIGNUP' ? 'secondary' : 'outline'}
            className="flex-1"
            onClick={() => setAuthMode('SIGNUP')}
          >
            New Student
          </Button>
          <Button
            type="button"
            variant={authMode === 'LOGIN' ? 'secondary' : 'outline'}
            className="flex-1"
            onClick={() => setAuthMode('LOGIN')}
          >
            Existing Login
          </Button>
        </div>

        <form onSubmit={handleQuickAuth} className="space-y-3.5">
          {authMode === 'SIGNUP' ? (
            <>
              <Input
                label="Full Name"
                required
                value={authForm.full_name}
                onChange={(e) => setAuthForm({ ...authForm, full_name: e.target.value })}
              />
              <Input
                label="Mobile Number"
                required
                value={authForm.mobile_number}
                onChange={(e) => setAuthForm({ ...authForm, mobile_number: e.target.value })}
              />
              <EmailOtpVerification
                email={authForm.email}
                onEmailChange={(val) => setAuthForm({ ...authForm, email: val })}
                purpose="STUDENT_SIGNUP"
                verificationToken={quickEmailToken}
                onVerified={(tok, verifiedEmail) => {
                  setQuickEmailToken(tok);
                  setAuthForm((prev) => ({ ...prev, email: verifiedEmail }));
                }}
                onReset={() => setQuickEmailToken(null)}
              />
            </>
          ) : (
            <Input
              label="Email or Mobile Number"
              required
              value={authForm.identifier}
              onChange={(e) => setAuthForm({ ...authForm, identifier: e.target.value })}
            />
          )}

          <Input
            label="Password"
            type="password"
            required
            value={authForm.password}
            onChange={(e) => setAuthForm({ ...authForm, password: e.target.value })}
          />

          <Button
            type="submit"
            className="w-full min-h-[48px]"
            disabled={authSubmitting || !online || (authMode === 'SIGNUP' && !quickEmailToken)}
          >
            {authSubmitting ? 'Please wait...' : authMode === 'SIGNUP' ? 'Create Account & Continue' : 'Login & Continue'}
          </Button>
        </form>
      </Modal>
    </PublicLayout>
  );
}
