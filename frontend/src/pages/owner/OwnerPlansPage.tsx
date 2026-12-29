import React, { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { CalendarClock, Plus } from 'lucide-react';
import { OwnerLayout } from '../../components/layout/Layouts';
import {
  Badge,
  Button,
  Card,
  Input,
  Modal,
  Select,
  Skeleton,
  Textarea,
  Toggle,
  useOnlineStatus,
} from '../../components/ui/Primitives';
import { useToast } from '../../context/ToastContext';
import { ApiError, apiRequest } from '../../lib/api';
import { SubscriptionPlan } from '../../types';

export function OwnerPlansPage() {
  const { showToast } = useToast();
  const online = useOnlineStatus();
  const queryClient = useQueryClient();

  const { data: plans, isLoading } = useQuery({
    queryKey: ['owner-plans'],
    queryFn: () => apiRequest<SubscriptionPlan[]>('/owner/plans'),
  });

  const [modalOpen, setModalOpen] = useState(false);
  const [form, setForm] = useState({
    name: '',
    description: '',
    plan_type: 'CALENDAR' as 'CALENDAR' | 'MEAL_COUNT',
    duration_days: '30',
    total_meals: '30',
    included_slots: ['LUNCH', 'DINNER'],
    price: '2500',
  });

  const toggleSlot = (slot: string) => {
    setForm((p) => {
      const has = p.included_slots.includes(slot);
      const next = has ? p.included_slots.filter((s) => s !== slot) : [...p.included_slots, slot];
      return { ...p, included_slots: next.length ? next : p.included_slots };
    });
  };

  const createPlan = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await apiRequest('/owner/plans', {
        method: 'POST',
        body: JSON.stringify({
          name: form.name,
          description: form.description || undefined,
          plan_type: form.plan_type,
          duration_days: Number(form.duration_days),
          total_meals: form.plan_type === 'MEAL_COUNT' ? Number(form.total_meals) : null,
          included_slots: form.included_slots,
          price: Number(form.price),
          is_active: true,
        }),
      });
      showToast('Subscription plan created!', 'success');
      setModalOpen(false);
      setForm({
        name: '',
        description: '',
        plan_type: 'CALENDAR',
        duration_days: '30',
        total_meals: '30',
        included_slots: ['LUNCH', 'DINNER'],
        price: '2500',
      });
      queryClient.invalidateQueries({ queryKey: ['owner-plans'] });
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Failed to create plan', 'error');
    }
  };

  const togglePlanActive = async (plan: SubscriptionPlan) => {
    try {
      await apiRequest(`/owner/plans/${plan.id}`, {
        method: 'PATCH',
        body: JSON.stringify({ is_active: !plan.is_active }),
      });
      showToast(`Plan ${!plan.is_active ? 'activated' : 'paused'}.`, 'success');
      queryClient.invalidateQueries({ queryKey: ['owner-plans'] });
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Failed to update plan', 'error');
    }
  };

  return (
    <OwnerLayout>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-extrabold text-[#0F3D2E]">Subscription Plans</h1>
            <p className="text-sm text-gray-500">
              Create Calendar Monthly plans and flexible Meal-Count thali packs.
            </p>
          </div>
          <Button onClick={() => setModalOpen(true)} disabled={!online}>
            <Plus className="h-4 w-4" />
            <span>Create Plan</span>
          </Button>
        </div>

        {isLoading ? (
          <Skeleton className="h-56" />
        ) : (
          <div className="grid gap-4 md:grid-cols-2">
            {(plans || []).map((p) => (
              <Card key={p.id} className="flex flex-col justify-between p-5">
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <Badge tone="indigo">
                      {p.plan_type === 'MEAL_COUNT' ? `${p.total_meals} Meals Pack` : 'Monthly Calendar'}
                    </Badge>
                    <Toggle checked={Boolean(p.is_active)} onChange={() => togglePlanActive(p)} label="Active" />
                  </div>
                  <h3 className="mt-2.5 flex items-center gap-2 text-lg font-extrabold text-gray-900">
                    <CalendarClock className="h-5 w-5 text-[#4338CA]" />
                    <span>{p.name}</span>
                  </h3>
                  {p.description && <p className="mt-1 text-sm text-gray-600">{p.description}</p>}
                  <p className="mt-2 text-xs font-semibold text-gray-500 tabular-nums">
                    Duration: {p.duration_days} days • Slots: {p.included_slots.join(', ')}
                  </p>
                </div>
                <div className="mt-4 border-t border-gray-100 pt-3">
                  <span className="text-2xl font-extrabold text-[#0F3D2E] tabular-nums">
                    ₹{Number(p.price).toFixed(0)}
                  </span>
                </div>
              </Card>
            ))}
          </div>
        )}
      </div>

      <Modal open={modalOpen} onClose={() => setModalOpen(false)} title="Create Subscription Plan">
        <form onSubmit={createPlan} className="space-y-4">
          <Input
            label="Plan Name"
            required
            value={form.name}
            onChange={(e) => setForm({ ...form, name: e.target.value })}
            placeholder="e.g., 30-Thali Flex Pack"
          />
          <Select
            label="Plan Type"
            value={form.plan_type}
            onChange={(e) => setForm({ ...form, plan_type: e.target.value as 'CALENDAR' | 'MEAL_COUNT' })}
          >
            <option value="CALENDAR">Calendar Plan (Monthly Days)</option>
            <option value="MEAL_COUNT">Meal-Count Pack (Fixed Thalis)</option>
          </Select>
          <div className="grid grid-cols-2 gap-3">
            <Input
              label="Validity (Days)"
              type="number"
              min={1}
              required
              value={form.duration_days}
              onChange={(e) => setForm({ ...form, duration_days: e.target.value })}
            />
            <Input
              label="Price (₹)"
              type="number"
              min={1}
              required
              value={form.price}
              onChange={(e) => setForm({ ...form, price: e.target.value })}
            />
          </div>
          {form.plan_type === 'MEAL_COUNT' && (
            <Input
              label="Total Meals Included"
              type="number"
              min={1}
              required
              value={form.total_meals}
              onChange={(e) => setForm({ ...form, total_meals: e.target.value })}
            />
          )}
          <div>
            <span className="mb-1.5 block text-sm font-semibold text-gray-700">Included Meal Slots</span>
            <div className="flex gap-2">
              {['BREAKFAST', 'LUNCH', 'DINNER'].map((s) => (
                <button
                  key={s}
                  type="button"
                  onClick={() => toggleSlot(s)}
                  className={`rounded-xl border px-3 py-2 text-xs font-bold ${
                    form.included_slots.includes(s)
                      ? 'border-[#16A34A] bg-emerald-50 text-[#15803D]'
                      : 'border-gray-200 text-gray-500'
                  }`}
                >
                  {s}
                </button>
              ))}
            </div>
          </div>
          <Textarea
            label="Description"
            rows={2}
            value={form.description}
            onChange={(e) => setForm({ ...form, description: e.target.value })}
          />
          <Button type="submit" className="w-full">
            Save Subscription Plan
          </Button>
        </form>
      </Modal>
    </OwnerLayout>
  );
}
