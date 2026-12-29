import React, { useEffect, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { History, ShieldCheck } from 'lucide-react';
import { OwnerLayout } from '../../components/layout/Layouts';
import {
  Badge,
  Button,
  Card,
  Input,
  Select,
  Skeleton,
  Tabs,
  Textarea,
  Toggle,
  useOnlineStatus,
} from '../../components/ui/Primitives';
import { useToast } from '../../context/ToastContext';
import { ApiError, apiRequest } from '../../lib/api';
import { MessPolicy } from '../../types';

export function OwnerPoliciesPage() {
  const [policyType, setPolicyType] = useState<'SUBSCRIPTION' | 'INDIVIDUAL_MEAL'>('INDIVIDUAL_MEAL');
  const { showToast } = useToast();
  const online = useOnlineStatus();
  const queryClient = useQueryClient();

  const { data: policies, isLoading } = useQuery({
    queryKey: ['owner-policies'],
    queryFn: () => apiRequest<MessPolicy[]>('/owner/policies'),
  });

  const filtered = (policies || []).filter((p) => p.policy_type === policyType);
  const current = filtered.find((p) => p.is_current) || filtered[0];

  const [form, setForm] = useState({
    cancellation_allowed: true,
    cancellation_deadline_hours: '2',
    refund_rule: 'FULL_REFUND' as 'FULL_REFUND' | 'PARTIAL_REFUND' | 'NO_REFUND' | 'PRO_RATA',
    refund_percentage: '100',
    carry_forward_allowed: false,
    pause_allowed: false,
    extension_allowed: false,
    custom_terms: '',
  });

  useEffect(() => {
    if (current) {
      setForm({
        cancellation_allowed: current.cancellation_allowed,
        cancellation_deadline_hours: String(current.cancellation_deadline_hours),
        refund_rule: current.refund_rule,
        refund_percentage: String(current.refund_percentage),
        carry_forward_allowed: current.carry_forward_allowed,
        pause_allowed: current.pause_allowed,
        extension_allowed: current.extension_allowed,
        custom_terms: current.custom_terms || '',
      });
    }
  }, [current]);

  const publishNewVersion = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const created = await apiRequest<MessPolicy>('/owner/policies', {
        method: 'POST',
        body: JSON.stringify({
          policy_type: policyType,
          cancellation_allowed: form.cancellation_allowed,
          cancellation_deadline_hours: Number(form.cancellation_deadline_hours),
          refund_rule: form.refund_rule,
          refund_percentage: Number(form.refund_percentage),
          carry_forward_allowed: form.carry_forward_allowed,
          pause_allowed: form.pause_allowed,
          extension_allowed: form.extension_allowed,
          custom_terms: form.custom_terms || undefined,
        }),
      });
      showToast(`Published ${policyType} Policy v${created.version_number}!`, 'success');
      queryClient.invalidateQueries({ queryKey: ['owner-policies'] });
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Publish failed', 'error');
    }
  };

  return (
    <OwnerLayout>
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-extrabold text-[#0F3D2E]">Cancellation &amp; Refund Policies</h1>
          <p className="text-sm text-gray-500">
            Configure separate non-retroactive policies for Subscriptions vs Individual Meals. Every checkout stores
            an immutable snapshot so past orders remain protected.
          </p>
        </div>

        <Tabs
          value={policyType}
          onChange={setPolicyType}
          tabs={[
            { value: 'INDIVIDUAL_MEAL', label: 'Individual Meal Policy' },
            { value: 'SUBSCRIPTION', label: 'Subscription Policy' },
          ]}
        />

        {isLoading ? (
          <Skeleton className="h-72" />
        ) : (
          <div className="grid gap-6 lg:grid-cols-12">
            <Card className="p-6 lg:col-span-7">
              <div className="mb-4 flex items-center justify-between">
                <h2 className="flex items-center gap-2 text-base font-extrabold text-gray-900">
                  <ShieldCheck className="h-5 w-5 text-[#16A34A]" />
                  <span>
                    {policyType === 'INDIVIDUAL_MEAL' ? 'Individual Meal' : 'Subscription'} Policy Builder
                  </span>
                </h2>
                {current && <Badge tone="emerald">Current: v{current.version_number}</Badge>}
              </div>

              <form onSubmit={publishNewVersion} className="space-y-4">
                <Toggle
                  checked={form.cancellation_allowed}
                  onChange={(next) => setForm({ ...form, cancellation_allowed: next })}
                  label="Allow Cancellations"
                />

                <div className="grid gap-3 sm:grid-cols-3">
                  <Input
                    label="Deadline (Hours)"
                    type="number"
                    min={0}
                    value={form.cancellation_deadline_hours}
                    onChange={(e) => setForm({ ...form, cancellation_deadline_hours: e.target.value })}
                  />
                  <Select
                    label="Refund Rule"
                    value={form.refund_rule}
                    onChange={(e) =>
                      setForm({
                        ...form,
                        refund_rule: e.target.value as 'FULL_REFUND' | 'PARTIAL_REFUND' | 'NO_REFUND' | 'PRO_RATA',
                      })
                    }
                  >
                    <option value="FULL_REFUND">Full Refund</option>
                    <option value="PARTIAL_REFUND">Partial Refund</option>
                    <option value="PRO_RATA">Pro-Rata Refund</option>
                    <option value="NO_REFUND">No Refund</option>
                  </Select>
                  <Input
                    label="Refund (%)"
                    type="number"
                    min={0}
                    max={100}
                    value={form.refund_percentage}
                    onChange={(e) => setForm({ ...form, refund_percentage: e.target.value })}
                  />
                </div>

                {policyType === 'SUBSCRIPTION' && (
                  <div className="flex flex-wrap gap-4 rounded-xl bg-indigo-50/60 p-3.5">
                    <Toggle
                      checked={form.carry_forward_allowed}
                      onChange={(next) => setForm({ ...form, carry_forward_allowed: next })}
                      label="Carry-Forward Unused Meals"
                    />
                    <Toggle
                      checked={form.pause_allowed}
                      onChange={(next) => setForm({ ...form, pause_allowed: next })}
                      label="Allow Pause"
                    />
                    <Toggle
                      checked={form.extension_allowed}
                      onChange={(next) => setForm({ ...form, extension_allowed: next })}
                      label="Allow Extension"
                    />
                  </div>
                )}

                <Textarea
                  label="Plain-English Terms Shown to Customers"
                  rows={3}
                  value={form.custom_terms}
                  onChange={(e) => setForm({ ...form, custom_terms: e.target.value })}
                />

                <Button type="submit" disabled={!online}>
                  Publish New Policy Version (v{(current?.version_number || 0) + 1})
                </Button>
              </form>
            </Card>

            <Card className="p-5 lg:col-span-5">
              <h3 className="mb-3 flex items-center gap-2 text-base font-extrabold text-gray-900">
                <History className="h-4.5 w-4.5 text-[#16A34A]" />
                <span>Version History</span>
              </h3>
              <div className="space-y-3">
                {filtered.map((p) => (
                  <div
                    key={p.id}
                    className={`rounded-xl border p-3.5 text-xs ${
                      p.is_current ? 'border-emerald-300 bg-emerald-50/50' : 'border-gray-200 bg-white'
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-extrabold text-gray-900">Version {p.version_number}</span>
                      <Badge tone={p.is_current ? 'emerald' : 'slate'}>
                        {p.is_current ? 'Current Live' : 'Archived'}
                      </Badge>
                    </div>
                    <p className="mt-1 text-gray-700">
                      {p.refund_rule.replace('_', ' ')} ({p.refund_percentage}%) • {p.cancellation_deadline_hours}h
                      deadline
                    </p>
                    {p.custom_terms && <p className="mt-1 text-gray-500">{p.custom_terms}</p>}
                  </div>
                ))}
              </div>
            </Card>
          </div>
        )}
      </div>
    </OwnerLayout>
  );
}
