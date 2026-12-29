import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { CheckCircle2, Search, XCircle } from 'lucide-react';
import { OwnerLayout } from '../../components/layout/Layouts';
import {
  Badge,
  Button,
  Card,
  EmptyState,
  Modal,
  Skeleton,
  statusBadgeTone,
  Tabs,
  Textarea,
  useOnlineStatus,
} from '../../components/ui/Primitives';
import { useToast } from '../../context/ToastContext';
import { ApiError, apiRequest } from '../../lib/api';
import { SubscriptionItem } from '../../types';

export function OwnerSubscriptionsPage() {
  const { showToast } = useToast();
  const online = useOnlineStatus();
  const queryClient = useQueryClient();

  const [tab, setTab] = useState<'PENDING_APPROVAL' | 'APPROVED' | 'ACTIVE' | 'ALL'>('PENDING_APPROVAL');
  const [search, setSearch] = useState('');
  const [rejectTarget, setRejectTarget] = useState<SubscriptionItem | null>(null);
  const [rejectReason, setRejectReason] = useState('');

  const { data: subs, isLoading } = useQuery({
    queryKey: ['owner-subscriptions', tab, search],
    queryFn: () => {
      const params = new URLSearchParams();
      if (tab === 'PENDING_APPROVAL' || tab === 'APPROVED') params.set('request_status', tab);
      if (tab === 'ACTIVE') params.set('subscription_status', 'ACTIVE');
      if (search.trim()) params.set('q', search.trim());
      return apiRequest<SubscriptionItem[]>(`/owner/subscriptions?${params.toString()}`);
    },
  });

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['owner-subscriptions'] });
    queryClient.invalidateQueries({ queryKey: ['owner-dashboard'] });
  };

  const approve = async (s: SubscriptionItem) => {
    try {
      await apiRequest(`/owner/subscriptions/${s.id}/approve`, { method: 'POST' });
      showToast(`Approved ${s.student_name}'s request — awaiting their online or cash payment.`, 'success');
      invalidate();
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Approval failed', 'error');
    }
  };

  const reject = async () => {
    if (!rejectTarget) return;
    try {
      await apiRequest(`/owner/subscriptions/${rejectTarget.id}/reject`, {
        method: 'POST',
        body: JSON.stringify({ rejection_reason: rejectReason }),
      });
      showToast('Subscription request rejected.', 'info');
      setRejectTarget(null);
      setRejectReason('');
      invalidate();
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Rejection failed', 'error');
    }
  };

  return (
    <OwnerLayout>
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-extrabold text-[#0F3D2E]">Student Subscriptions</h1>
          <p className="text-sm text-gray-500">
            Approving a request lets the student pay online or cash; activation happens only after payment verification.
          </p>
        </div>

        <Tabs
          value={tab}
          onChange={setTab}
          tabs={[
            { value: 'PENDING_APPROVAL', label: 'Pending Approval' },
            { value: 'APPROVED', label: 'Approved (Pay Pending)' },
            { value: 'ACTIVE', label: 'Active' },
            { value: 'ALL', label: 'All' },
          ]}
        />

        <Card className="p-3.5">
          <div className="flex items-center gap-2 rounded-xl border border-gray-200 bg-[#FAFBF9] px-3">
            <Search className="h-4 w-4 text-gray-400" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search student name, mobile, or plan..."
              className="min-h-[42px] w-full bg-transparent text-sm focus:outline-none"
            />
          </div>
        </Card>

        {isLoading ? (
          <Skeleton className="h-56" />
        ) : !subs || subs.length === 0 ? (
          <EmptyState
            title="No subscriptions in this view"
            description="Student subscription requests and active plans appear here."
          />
        ) : (
          <div className="space-y-3">
            {subs.map((s) => (
              <Card key={s.id} className="flex flex-wrap items-center justify-between gap-4 p-5">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone={statusBadgeTone(s.request_status)}>{s.request_status.replace('_', ' ')}</Badge>
                    <Badge tone={statusBadgeTone(s.payment_status)}>{s.payment_status.replace('_', ' ')}</Badge>
                    <Badge tone={statusBadgeTone(s.subscription_status)}>{s.subscription_status}</Badge>
                  </div>
                  <h3 className="text-lg font-extrabold text-gray-900">
                    {s.student_name}{' '}
                    <span className="text-sm font-medium text-gray-500 tabular-nums">({s.student_mobile})</span>
                  </h3>
                  <p className="text-xs font-semibold text-gray-600 tabular-nums">
                    {s.plan_name} • ₹{s.amount_inr.toFixed(0)} • Slots: {s.included_slots.join(', ')}
                    {s.start_date && ` • ${s.start_date} to ${s.end_date}`}
                  </p>
                </div>

                {s.request_status === 'PENDING_APPROVAL' && (
                  <div className="flex items-center gap-2">
                    <Button disabled={!online} onClick={() => approve(s)}>
                      <CheckCircle2 className="h-4 w-4" />
                      <span>Approve</span>
                    </Button>
                    <Button variant="danger" disabled={!online} onClick={() => setRejectTarget(s)}>
                      <XCircle className="h-4 w-4" />
                      <span>Reject</span>
                    </Button>
                  </div>
                )}
              </Card>
            ))}
          </div>
        )}
      </div>

      <Modal open={Boolean(rejectTarget)} onClose={() => setRejectTarget(null)} title="Reject Subscription Request">
        <div className="space-y-4">
          <Textarea
            label="Reason for Rejection"
            rows={3}
            value={rejectReason}
            onChange={(e) => setRejectReason(e.target.value)}
            placeholder="e.g., Mess capacity full for Lunch this month"
          />
          <Button variant="danger" className="w-full" disabled={rejectReason.trim().length < 3} onClick={reject}>
            Confirm Rejection
          </Button>
        </div>
      </Modal>
    </OwnerLayout>
  );
}
