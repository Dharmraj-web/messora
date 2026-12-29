import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Check, Crown, Flame, ShieldCheck, Sparkles } from 'lucide-react';
import { OwnerLayout } from '../../components/layout/Layouts';
import { UpgradeProModal } from '../../components/owner/UpgradeProModal';
import { AlertBanner, Badge, Button, Card, Skeleton } from '../../components/ui/Primitives';
import { apiRequest } from '../../lib/api';
import { OwnerPlanSummary } from '../../types';

const FREE_ITEMS = [
  'Up to 50 active students',
  'Standard marketplace discovery listing',
  'Daily text menu & serving timings (Morning, Afternoon, Evening)',
  'Individual Cash & Direct UPI QR approve / deny',
  'Atomic QR digital meal pass scan & today’s attendance',
  '1 staff account + up to 2 subscription plans',
  'Kitchen Open / Close & Sold Out toggles',
  'Last 7 days in-app order view & read-only reviews',
];

const PRO_ITEMS = [
  'Unlimited active students',
  'Verified Pro Badge + priority Explore discovery placement',
  'Daily menu food photo uploads & Notify Me alerts',
  'Bulk payment approval + automated pending payment reminders',
  'Full monthly attendance history, absence tracking & CSV export',
  'Up to 10 staff accounts with granular RBAC & activity logs',
  'Unlimited custom subscription plans',
  'Full Chapati Calculator, weekly & monthly revenue/demand analytics',
  'Daily, weekly & monthly CSV exports + full archive',
  'Mess Holiday Mode, Pause Bookings & 7d/3d/1d Auto-Expiry Reminders',
  'Public replies to verified reviews, complaint tracker & Trust insights',
];

export function OwnerPricingPage() {
  const queryClient = useQueryClient();
  const [modalOpen, setModalOpen] = useState(false);

  const { data: plan, isLoading } = useQuery({
    queryKey: ['owner-plan'],
    queryFn: () => apiRequest<OwnerPlanSummary>('/owner/plan'),
  });

  return (
    <OwnerLayout>
      <div className="space-y-6">
        <div className="rounded-3xl bg-gradient-to-br from-[#0F3D2E] via-[#134E3A] to-[#15803D] p-6 text-white shadow-xl sm:p-8">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-[#F59E0B] px-3 py-1 text-xs font-extrabold text-slate-950">
              <Sparkles className="h-3.5 w-3.5" />
              100% Free for Students Forever • Pro is Only for Mess Owners
            </span>
            {plan && (
              <Badge tone={plan.is_pro_active ? 'emerald' : 'amber'}>
                Current Plan: {plan.plan_tier}
              </Badge>
            )}
          </div>
          <h1 className="mt-3 text-2xl font-extrabold sm:text-3xl">Messora Launch Plans for Mess Owners</h1>
          <p className="mt-1.5 max-w-2xl text-sm text-emerald-100">
            Lock in special launch pricing before regular rates apply. Zero extra fees for students—every student
            feature remains 100% free forever.
          </p>
        </div>

        {plan?.latest_request?.status === 'PENDING' && (
          <AlertBanner tone="info" title="Pro Upgrade Request Pending Super Admin Activation">
            Requested <strong>{plan.latest_request.billing_cycle}</strong> (₹
            {plan.latest_request.quoted_amount_inr})
            {plan.latest_request.payment_reference ? ` • Ref: ${plan.latest_request.payment_reference}` : ''}. Your
            account remains fully operational while we verify and activate Pro.
          </AlertBanner>
        )}

        {isLoading ? (
          <div className="grid gap-5 lg:grid-cols-3">
            <Skeleton className="h-96" />
            <Skeleton className="h-96" />
            <Skeleton className="h-96" />
          </div>
        ) : (
          <>
            {plan && (
              <Card className="grid gap-4 p-5 sm:grid-cols-3">
                <div>
                  <p className="text-xs font-bold uppercase tracking-wide text-slate-500">Active Students</p>
                  <p className="mt-1 text-xl font-extrabold text-[#0F3D2E] tabular-nums">
                    {plan.usage.active_students}
                    <span className="text-sm font-semibold text-slate-500">
                      {' '}
                      / {plan.usage.max_active_students ?? 'Unlimited'}
                    </span>
                  </p>
                </div>
                <div>
                  <p className="text-xs font-bold uppercase tracking-wide text-slate-500">Staff Accounts</p>
                  <p className="mt-1 text-xl font-extrabold text-[#0F3D2E] tabular-nums">
                    {plan.usage.employees}
                    <span className="text-sm font-semibold text-slate-500"> / {plan.usage.max_employees}</span>
                  </p>
                </div>
                <div>
                  <p className="text-xs font-bold uppercase tracking-wide text-slate-500">Subscription Plans</p>
                  <p className="mt-1 text-xl font-extrabold text-[#0F3D2E] tabular-nums">
                    {plan.usage.plans}
                    <span className="text-sm font-semibold text-slate-500">
                      {' '}
                      / {plan.usage.max_plans ?? 'Unlimited'}
                    </span>
                  </p>
                </div>
              </Card>
            )}

            <div className="grid gap-6 lg:grid-cols-3">
              {/* Free Tier */}
              <Card className="flex flex-col justify-between p-6">
                <div className="space-y-4">
                  <div className="flex items-center justify-between">
                    <h2 className="text-xl font-extrabold text-[#0F3D2E]">Free Starter</h2>
                    {!plan?.is_pro_active && <Badge tone="emerald">Current</Badge>}
                  </div>
                  <div className="flex items-baseline gap-1.5">
                    <span className="text-3xl font-extrabold text-[#0F3D2E] tabular-nums">₹0</span>
                    <span className="text-sm font-semibold text-slate-500">/ forever</span>
                  </div>
                  <p className="text-xs text-slate-600">Everything required to get your mess online and scan passes.</p>
                  <ul className="space-y-2 border-t border-slate-100 pt-4 text-xs text-slate-700">
                    {FREE_ITEMS.map((item) => (
                      <li key={item} className="flex items-start gap-2">
                        <Check className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#15803D]" />
                        <span>{item}</span>
                      </li>
                    ))}
                  </ul>
                </div>
                <Button variant="outline" disabled className="mt-6 min-h-[48px] w-full">
                  {plan?.is_pro_active ? 'Included in Free' : 'Active Starter Plan'}
                </Button>
              </Card>

              {/* Pro Monthly */}
              <Card className="flex flex-col justify-between border-2 border-[#15803D]/40 p-6 shadow-md">
                <div className="space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h2 className="text-xl font-extrabold text-[#0F3D2E]">Messora Pro Monthly</h2>
                    <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2.5 py-1 text-[11px] font-extrabold text-amber-950">
                      <Flame className="h-3.5 w-3.5 text-[#F59E0B]" /> Special Launching Price
                    </span>
                  </div>
                  <div>
                    <div className="flex items-baseline gap-2.5">
                      <span className="text-lg font-bold text-slate-400 line-through tabular-nums">₹600</span>
                      <span className="text-3xl font-extrabold text-[#0F3D2E] tabular-nums">₹399</span>
                      <span className="text-sm font-semibold text-slate-600">/ month</span>
                    </div>
                    <p className="mt-1 text-xs font-bold text-[#15803D]">Save ₹201/month during launch</p>
                  </div>
                  <ul className="space-y-2 border-t border-slate-100 pt-4 text-xs text-slate-700">
                    {PRO_ITEMS.map((item) => (
                      <li key={item} className="flex items-start gap-2">
                        <Check className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#15803D]" />
                        <span>{item}</span>
                      </li>
                    ))}
                  </ul>
                </div>
                <Button onClick={() => setModalOpen(true)} className="mt-6 min-h-[48px] w-full">
                  Get Pro Monthly — ₹399
                </Button>
              </Card>

              {/* Pro Yearly */}
              <Card className="relative flex flex-col justify-between border-2 border-[#0F3D2E] bg-gradient-to-b from-emerald-50/40 to-white p-6 shadow-lg">
                <div className="space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h2 className="text-xl font-extrabold text-[#0F3D2E]">Messora Pro Yearly</h2>
                    <span className="inline-flex items-center gap-1 rounded-full bg-[#F59E0B] px-2.5 py-1 text-[11px] font-extrabold text-slate-950">
                      <Crown className="h-3.5 w-3.5" /> Best Value • Launching Price
                    </span>
                  </div>
                  <div>
                    <div className="flex items-baseline gap-2.5">
                      <span className="text-lg font-bold text-slate-400 line-through tabular-nums">₹7,200</span>
                      <span className="text-3xl font-extrabold text-[#0F3D2E] tabular-nums">₹4,449</span>
                      <span className="text-sm font-semibold text-slate-600">/ year</span>
                    </div>
                    <p className="mt-1 text-xs font-bold text-[#15803D]">
                      Save ₹2,751/year • Effective ₹371/month
                    </p>
                    <p className="mt-1.5 inline-flex items-center gap-1 rounded-lg bg-emerald-100/80 px-2 py-1 text-[11px] font-extrabold text-[#0F3D2E]">
                      <ShieldCheck className="h-3.5 w-3.5 text-[#15803D]" />
                      Priority Launch Support &amp; 12-Month Price Lock
                    </p>
                  </div>
                  <ul className="space-y-2 border-t border-emerald-100 pt-4 text-xs text-slate-700">
                    {PRO_ITEMS.map((item) => (
                      <li key={item} className="flex items-start gap-2">
                        <Check className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#15803D]" />
                        <span>{item}</span>
                      </li>
                    ))}
                  </ul>
                </div>
                <Button onClick={() => setModalOpen(true)} className="mt-6 min-h-[48px] w-full bg-[#0F3D2E] hover:bg-[#14532D]">
                  Get Pro Yearly — ₹4,449
                </Button>
              </Card>
            </div>
          </>
        )}
      </div>

      <UpgradeProModal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        onSubmitted={() => {
          queryClient.invalidateQueries({ queryKey: ['owner-plan'] });
        }}
      />
    </OwnerLayout>
  );
}
