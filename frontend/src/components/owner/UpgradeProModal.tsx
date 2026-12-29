import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { Check, Crown, Flame, Sparkles } from 'lucide-react';
import { useToast } from '../../context/ToastContext';
import { ApiError, apiRequest } from '../../lib/api';
import { Badge, Button, Input, Modal, Textarea } from '../ui/Primitives';

const PRO_HIGHLIGHTS = [
  'Unlimited active students (Free stops at 50)',
  'Verified Pro Badge & priority discovery ranking',
  'Daily menu photo uploads & Notify Me alerts',
  'Bulk payment approvals & automated due reminders',
  'Full monthly attendance history & CSV exports',
  'Up to 10 staff accounts + granular RBAC activity logs',
  'Full Chapati Calculator + Holiday & Pause Booking controls',
];

export function UpgradeProModal({
  open,
  onClose,
  featureHint,
  messageHint,
  onSubmitted,
}: {
  open: boolean;
  onClose: () => void;
  featureHint?: string;
  messageHint?: string;
  onSubmitted?: () => void;
}) {
  const { showToast } = useToast();
  const [cycle, setCycle] = useState<'MONTHLY' | 'YEARLY'>('YEARLY');
  const [paymentRef, setPaymentRef] = useState('');
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);

  const submitUpgrade = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      await apiRequest('/owner/plan/request-upgrade', {
        method: 'POST',
        body: JSON.stringify({
          billing_cycle: cycle,
          payment_reference: paymentRef.trim() || undefined,
          owner_note: note.trim() || undefined,
        }),
      });
      showToast('Messora Pro request submitted! Super Admin will activate it shortly.', 'success');
      setPaymentRef('');
      setNote('');
      onSubmitted?.();
      onClose();
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Unable to submit upgrade request', 'error');
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal open={open} onClose={onClose} title="Upgrade to Messora Pro 👑">
      <form onSubmit={submitUpgrade} className="space-y-4">
        <div className="rounded-xl border border-emerald-200 bg-emerald-50/70 p-3 text-xs text-[#0F3D2E]">
          <p className="font-extrabold">100% Free for Students Forever • Pro is Only for Mess Owners</p>
          {messageHint ? (
            <p className="mt-1 font-medium text-slate-700">{messageHint}</p>
          ) : (
            featureHint && (
              <p className="mt-1 font-medium text-slate-700">
                Unlock <strong>{featureHint.replace(/_/g, ' ')}</strong> and every growth tool for your mess.
              </p>
            )
          )}
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          <button
            type="button"
            onClick={() => setCycle('MONTHLY')}
            className={`min-h-[48px] rounded-2xl border p-3.5 text-left transition ${
              cycle === 'MONTHLY'
                ? 'border-[#15803D] bg-emerald-50/70 ring-2 ring-[#15803D]/25'
                : 'border-slate-200 bg-white hover:border-slate-300'
            }`}
          >
            <div className="flex items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-extrabold text-amber-950">
                <Flame className="h-3 w-3 text-[#F59E0B]" /> Launch Price
              </span>
              <Badge tone="emerald">Monthly</Badge>
            </div>
            <div className="mt-2 flex items-baseline gap-2">
              <span className="text-xs font-semibold text-slate-400 line-through">₹600</span>
              <span className="text-xl font-extrabold text-[#0F3D2E] tabular-nums">₹399</span>
              <span className="text-xs text-slate-600">/ month</span>
            </div>
            <p className="mt-1 text-[11px] font-semibold text-[#15803D]">Save ₹201/month during launch</p>
          </button>

          <button
            type="button"
            onClick={() => setCycle('YEARLY')}
            className={`min-h-[48px] rounded-2xl border p-3.5 text-left transition ${
              cycle === 'YEARLY'
                ? 'border-[#0F3D2E] bg-emerald-50/90 ring-2 ring-[#0F3D2E]/25'
                : 'border-slate-200 bg-white hover:border-slate-300'
            }`}
          >
            <div className="flex items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1 rounded-full bg-[#F59E0B] px-2 py-0.5 text-[10px] font-extrabold text-slate-950">
                <Crown className="h-3 w-3" /> Best Value
              </span>
              <Badge tone="indigo">Yearly</Badge>
            </div>
            <div className="mt-2 flex items-baseline gap-2">
              <span className="text-xs font-semibold text-slate-400 line-through">₹7,200</span>
              <span className="text-xl font-extrabold text-[#0F3D2E] tabular-nums">₹4,449</span>
              <span className="text-xs text-slate-600">/ year</span>
            </div>
            <p className="mt-1 text-[11px] font-semibold text-[#15803D]">Save ₹2,751/yr • Effective ₹371/mo</p>
          </button>
        </div>

        <ul className="space-y-1.5 rounded-xl border border-slate-200 bg-[#FAFBF9] p-3 text-xs text-slate-700">
          {PRO_HIGHLIGHTS.map((item) => (
            <li key={item} className="flex items-start gap-2">
              <Check className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#15803D]" />
              <span>{item}</span>
            </li>
          ))}
        </ul>

        <Input
          label="UPI / Payment Reference (optional)"
          value={paymentRef}
          onChange={(e) => setPaymentRef(e.target.value)}
          placeholder="e.g., UTR / Transaction ref if already paid"
        />
        <Textarea
          label="Note for Onboarding Team (optional)"
          rows={2}
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder="Preferred activation time or question..."
        />

        <div className="flex flex-col gap-2 sm:flex-row">
          <Button type="submit" disabled={busy} className="min-h-[48px] flex-1">
            <Sparkles className="h-4 w-4" />
            <span>
              {busy
                ? 'Submitting...'
                : cycle === 'MONTHLY'
                  ? 'Get Pro Monthly — ₹399'
                  : 'Get Pro Yearly — ₹4,449'}
            </span>
          </Button>
          <Link to="/owner/pricing" onClick={onClose} className="sm:w-auto">
            <Button type="button" variant="outline" className="min-h-[48px] w-full">
              Compare Plans
            </Button>
          </Link>
        </div>
      </form>
    </Modal>
  );
}
