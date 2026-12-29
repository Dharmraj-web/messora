import React, { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Download, Eye, Link2, PauseCircle, PlayCircle, RefreshCw, Search, UserPlus, Users } from 'lucide-react';
import { OwnerLayout } from '../../components/layout/Layouts';
import {
  Badge,
  Button,
  Card,
  EmptyState,
  Input,
  Modal,
  Skeleton,
  statusBadgeTone,
  Textarea,
  useOnlineStatus,
} from '../../components/ui/Primitives';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { ApiError, apiRequest, downloadAuthenticatedFile } from '../../lib/api';
import { MessStudentOut } from '../../types';

interface StudentDetailResponse {
  student: {
    id: string;
    user_id?: string | null;
    full_name: string;
    mobile_number: string;
    email?: string | null;
    plan_notes?: string | null;
    enrollment_source: string;
    status: string;
    notes?: string | null;
    linked_account: boolean;
    created_at: string;
  };
  subscriptions: Array<{
    id: string;
    plan_id: string;
    plan_name: string;
    plan_type: string;
    price?: number | null;
    request_status: string;
    payment_status: string;
    subscription_status: string;
    start_date?: string | null;
    end_date?: string | null;
    remaining_meals?: number | null;
    pause_allowed: boolean;
    created_at: string;
  }>;
  payments: Array<{
    id: string;
    amount: number;
    method: string;
    status: string;
    receipt_number?: string | null;
    utr_number?: string | null;
    created_at: string;
  }>;
  recent_attendance: Array<{
    id: string;
    meal_date: string;
    meal_slot: string;
    entitlement_type: string;
    status: string;
    served_at?: string | null;
  }>;
  recent_orders: Array<{
    id: string;
    order_code: string;
    meal_date: string;
    slot: string;
    quantity: number;
    total_amount: number;
    payment_status: string;
    order_status: string;
  }>;
  complaints: Array<{
    id: string;
    subject: string;
    status: string;
    created_at: string;
  }>;
}

const ROSTER_FILTERS = [
  { key: 'ALL', label: 'All' },
  { key: 'ACTIVE', label: 'Active' },
  { key: 'EXPIRING', label: 'Expiring ≤7d' },
  { key: 'EXPIRED', label: 'Expired' },
  { key: 'PENDING', label: 'Pending' },
  { key: 'PAUSED', label: 'Paused' },
  { key: 'INACTIVE', label: 'Inactive' },
];

export function OwnerStudentsPage() {
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('ALL');
  const [addOpen, setAddOpen] = useState(false);
  const [detailId, setDetailId] = useState<string | null>(null);
  const [actionBusy, setActionBusy] = useState(false);
  const [form, setForm] = useState({ full_name: '', mobile_number: '', email: '', plan_notes: '', notes: '' });

  const { user } = useAuth();
  const { showToast } = useToast();
  const online = useOnlineStatus();
  const queryClient = useQueryClient();

  const qs = new URLSearchParams({
    ...(search.trim() ? { q: search.trim() } : {}),
    ...(statusFilter !== 'ALL' ? { status_filter: statusFilter } : {}),
  }).toString();

  const { data: students, isLoading } = useQuery({
    queryKey: ['owner-students', qs],
    queryFn: () => apiRequest<MessStudentOut[]>(`/owner/students${qs ? `?${qs}` : ''}`),
  });

  const { data: detail, isLoading: detailLoading } = useQuery({
    queryKey: ['owner-student-detail', detailId],
    queryFn: () => apiRequest<StudentDetailResponse>(`/owner/students/${detailId}/detail`),
    enabled: Boolean(detailId),
  });

  const addStudent = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const created = await apiRequest<MessStudentOut>('/owner/students', {
        method: 'POST',
        body: JSON.stringify({
          full_name: form.full_name,
          mobile_number: form.mobile_number,
          email: form.email || undefined,
          plan_notes: form.plan_notes || undefined,
          notes: form.notes || undefined,
        }),
      });
      showToast(
        created.linked_account
          ? `Added & auto-linked to existing Messora account!`
          : `Offline student added! Will auto-link when they sign up.`,
        'success'
      );
      setAddOpen(false);
      setForm({ full_name: '', mobile_number: '', email: '', plan_notes: '', notes: '' });
      queryClient.invalidateQueries({ queryKey: ['owner-students'] });
      queryClient.invalidateQueries({ queryKey: ['owner-dashboard'] });
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Failed to add student', 'error');
    }
  };

  const toggleStatus = async (s: MessStudentOut) => {
    const next = s.status === 'ACTIVE' ? 'INACTIVE' : 'ACTIVE';
    try {
      await apiRequest(`/owner/students/${s.id}`, {
        method: 'PATCH',
        body: JSON.stringify({ status: next }),
      });
      showToast(`${s.full_name} marked ${next}.`, 'success');
      queryClient.invalidateQueries({ queryKey: ['owner-students'] });
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Update failed', 'error');
    }
  };

  const runSubscriptionAction = async (action: 'PAUSE' | 'RESUME' | 'RENEW', planId?: string) => {
    if (!detailId) return;
    setActionBusy(true);
    try {
      await apiRequest(`/owner/students/${detailId}/subscription-action`, {
        method: 'POST',
        body: JSON.stringify({ action, plan_id: planId }),
      });
      showToast(
        action === 'RENEW'
          ? 'Renewal created (PAYMENT_PENDING) — student can pay via UPI or Cash!'
          : `Subscription ${action.toLowerCase()}d cleanly.`,
        'success'
      );
      queryClient.invalidateQueries({ queryKey: ['owner-student-detail', detailId] });
      queryClient.invalidateQueries({ queryKey: ['owner-students'] });
      queryClient.invalidateQueries({ queryKey: ['owner-dashboard'] });
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Action blocked', 'error');
    } finally {
      setActionBusy(false);
    }
  };

  const latestSub = detail?.subscriptions?.[0];

  return (
    <OwnerLayout>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-extrabold text-[#0F3D2E]">Student Directory &amp; Subscriptions</h1>
            <p className="text-sm text-slate-600">
              Filter by expiring, expired, paused, or pending-payment students and inspect full meal/payment history.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {user?.role === 'MESS_OWNER' && (
              <Button
                variant="outline"
                className="min-h-[48px]"
                disabled={!online}
                onClick={async () => {
                  try {
                    await downloadAuthenticatedFile('/owner/export/students', 'mess-students.csv');
                    showToast('Students CSV downloaded.', 'success');
                  } catch (err) {
                    showToast(err instanceof ApiError ? err.message : 'Export failed', 'error');
                  }
                }}
              >
                <Download className="h-4 w-4" />
                <span>Export CSV</span>
              </Button>
            )}
            <Button className="min-h-[48px]" onClick={() => setAddOpen(true)} disabled={!online}>
              <UserPlus className="h-4 w-4" />
              <span>Add Offline Student</span>
            </Button>
          </div>
        </div>

        {/* Filter Pills + Search */}
        <div className="space-y-3">
          <div className="flex flex-wrap gap-2">
            {ROSTER_FILTERS.map((rf) => (
              <button
                key={rf.key}
                type="button"
                onClick={() => setStatusFilter(rf.key)}
                className={`min-h-[40px] rounded-full border px-3.5 py-1.5 text-xs font-bold transition ${
                  statusFilter === rf.key
                    ? 'border-[#15803D] bg-[#0F3D2E] text-white'
                    : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'
                }`}
              >
                {rf.label}
              </button>
            ))}
          </div>

          <Card className="p-4">
            <div className="flex items-center gap-2.5 rounded-xl border border-slate-200 bg-[#FAFBF9] px-3.5">
              <Search className="h-4.5 w-4.5 text-slate-400" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search by student name, mobile number, or plan notes..."
                className="min-h-[48px] w-full bg-transparent text-base focus:outline-none"
              />
            </div>
          </Card>
        </div>

        {isLoading ? (
          <Skeleton className="h-56" />
        ) : !students || students.length === 0 ? (
          <EmptyState
            icon={<Users className="h-6 w-6" />}
            title="No students match this view"
            description="Adjust your roster filter or add an offline cash-register student to auto-link when they sign up."
            action={<Button className="min-h-[48px]" onClick={() => setAddOpen(true)}>Add Offline Student</Button>}
          />
        ) : (
          <>
            {/* Desktop Table */}
            <Card className="hidden overflow-hidden md:block">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-200 bg-[#FAFBF9] text-xs font-bold uppercase text-slate-500">
                  <tr>
                    <th className="px-5 py-3.5">Student</th>
                    <th className="px-5 py-3.5">Mobile</th>
                    <th className="px-5 py-3.5">Plan / Subscription</th>
                    <th className="px-5 py-3.5">App Link</th>
                    <th className="px-5 py-3.5">Status</th>
                    <th className="px-5 py-3.5 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {students.map((s) => (
                    <tr key={s.id} className="hover:bg-slate-50/70">
                      <td className="px-5 py-3.5 font-bold text-slate-900">{s.full_name}</td>
                      <td className="px-5 py-3.5 tabular-nums text-slate-700">{s.mobile_number}</td>
                      <td className="px-5 py-3.5 text-slate-700">
                        <p className="font-semibold text-slate-900">{s.active_plan_name || s.plan_notes || '—'}</p>
                        <div className="mt-0.5 flex flex-wrap gap-1.5">
                          {s.subscription_status && (
                            <Badge tone={statusBadgeTone(s.subscription_status)}>{s.subscription_status}</Badge>
                          )}
                          {s.expires_in_days != null && s.expires_in_days >= 0 && s.expires_in_days <= 7 && (
                            <Badge tone="amber">Expires in {s.expires_in_days}d</Badge>
                          )}
                          {s.has_pending_payment && <Badge tone="saffron">Payment Pending</Badge>}
                        </div>
                      </td>
                      <td className="px-5 py-3.5">
                        {s.linked_account ? (
                          <Badge tone="emerald">
                            <Link2 className="h-3 w-3" /> Linked
                          </Badge>
                        ) : (
                          <Badge tone="amber">Awaiting Signup</Badge>
                        )}
                      </td>
                      <td className="px-5 py-3.5">
                        <Badge tone={statusBadgeTone(s.status)}>{s.status}</Badge>
                      </td>
                      <td className="px-5 py-3.5 text-right">
                        <div className="inline-flex items-center gap-2">
                          <Button
                            variant="outline"
                            className="min-h-[40px] px-3 py-1 text-xs"
                            onClick={() => setDetailId(s.id)}
                          >
                            <Eye className="h-3.5 w-3.5" />
                            <span>Inspect</span>
                          </Button>
                          <Button
                            variant="outline"
                            className="min-h-[40px] px-3 py-1 text-xs"
                            onClick={() => toggleStatus(s)}
                          >
                            {s.status === 'ACTIVE' ? 'Deactivate' : 'Activate'}
                          </Button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>

            {/* Mobile Cards */}
            <div className="space-y-3 md:hidden">
              {students.map((s) => (
                <Card key={s.id} className="space-y-2 p-4">
                  <div className="flex items-start justify-between">
                    <div>
                      <p className="font-bold text-slate-900">{s.full_name}</p>
                      <p className="text-xs text-slate-500 tabular-nums">{s.mobile_number}</p>
                    </div>
                    <Badge tone={statusBadgeTone(s.status)}>{s.status}</Badge>
                  </div>
                  {(s.active_plan_name || s.plan_notes) && (
                    <p className="text-xs font-medium text-slate-700">{s.active_plan_name || s.plan_notes}</p>
                  )}
                  <div className="flex flex-wrap gap-1.5">
                    {s.subscription_status && (
                      <Badge tone={statusBadgeTone(s.subscription_status)}>{s.subscription_status}</Badge>
                    )}
                    {s.has_pending_payment && <Badge tone="saffron">Payment Pending</Badge>}
                    <Badge tone={s.linked_account ? 'emerald' : 'amber'}>
                      {s.linked_account ? 'Linked' : 'Awaiting Signup'}
                    </Badge>
                  </div>
                  <div className="flex items-center justify-end gap-2 pt-2">
                    <Button
                      variant="outline"
                      className="min-h-[44px] flex-1 text-xs"
                      onClick={() => setDetailId(s.id)}
                    >
                      <Eye className="h-3.5 w-3.5" />
                      <span>Inspect History</span>
                    </Button>
                    <Button variant="outline" className="min-h-[44px] px-3 text-xs" onClick={() => toggleStatus(s)}>
                      {s.status === 'ACTIVE' ? 'Deactivate' : 'Activate'}
                    </Button>
                  </div>
                </Card>
              ))}
            </div>
          </>
        )}
      </div>

      {/* Add Student Modal */}
      <Modal open={addOpen} onClose={() => setAddOpen(false)} title="Add Existing Offline Student">
        <form onSubmit={addStudent} className="space-y-4">
          <Input
            label="Student Full Name"
            required
            value={form.full_name}
            onChange={(e) => setForm({ ...form, full_name: e.target.value })}
          />
          <Input
            label="Mobile Number (used for auto-linking)"
            required
            value={form.mobile_number}
            onChange={(e) => setForm({ ...form, mobile_number: e.target.value })}
            placeholder="10-digit mobile number"
          />
          <Input
            label="Email (Optional)"
            type="email"
            value={form.email}
            onChange={(e) => setForm({ ...form, email: e.target.value })}
          />
          <Input
            label="Current Plan / Cash Register Note"
            value={form.plan_notes}
            onChange={(e) => setForm({ ...form, plan_notes: e.target.value })}
            placeholder="e.g., Monthly Lunch+Dinner (Paid Cash ₹2,600)"
          />
          <Textarea
            label="Internal Notes"
            rows={2}
            value={form.notes}
            onChange={(e) => setForm({ ...form, notes: e.target.value })}
          />
          <Button type="submit" className="min-h-[48px] w-full">
            Save Student to Directory
          </Button>
        </form>
      </Modal>

      {/* Student Detail Drawer / Modal */}
      <Modal
        open={Boolean(detailId)}
        onClose={() => setDetailId(null)}
        title={detail?.student?.full_name ? `Student History — ${detail.student.full_name}` : 'Student Details'}
        maxWidth="max-w-2xl"
      >
        {detailLoading || !detail ? (
          <Skeleton className="h-64" />
        ) : (
          <div className="space-y-5 text-sm">
            <div className="grid gap-3 rounded-2xl border border-slate-200 bg-[#FAFBF9] p-4 sm:grid-cols-2">
              <div>
                <p className="text-xs font-bold uppercase text-slate-500">Contact</p>
                <p className="font-bold text-slate-900">{detail.student.mobile_number}</p>
                <p className="text-xs text-slate-600">{detail.student.email || 'No email'}</p>
              </div>
              <div>
                <p className="text-xs font-bold uppercase text-slate-500">Account Link &amp; Notes</p>
                <Badge tone={detail.student.linked_account ? 'emerald' : 'amber'}>
                  {detail.student.linked_account ? 'App Account Linked' : 'Offline Directory Only'}
                </Badge>
                {detail.student.plan_notes && <p className="mt-1 text-xs text-slate-700">{detail.student.plan_notes}</p>}
              </div>
            </div>

            {/* Policy-Checked Subscription Actions */}
            {detail.student.linked_account && (
              <div className="space-y-2 rounded-2xl border border-emerald-200 bg-emerald-50/50 p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-xs font-extrabold uppercase tracking-wide text-[#0F3D2E]">
                    Subscription Controls
                  </p>
                  {latestSub && (
                    <Badge tone={statusBadgeTone(latestSub.subscription_status)}>
                      {latestSub.plan_name}: {latestSub.subscription_status}
                    </Badge>
                  )}
                </div>
                <div className="flex flex-wrap gap-2 pt-1">
                  {latestSub?.subscription_status === 'ACTIVE' && (
                    <Button
                      variant="outline"
                      className="min-h-[44px] px-3 py-1.5 text-xs"
                      disabled={actionBusy || !online || !latestSub.pause_allowed}
                      title={!latestSub.pause_allowed ? 'Frozen policy does not allow pausing' : ''}
                      onClick={() => void runSubscriptionAction('PAUSE')}
                    >
                      <PauseCircle className="h-4 w-4" />
                      <span>{latestSub.pause_allowed ? 'Pause Subscription' : 'Pause Blocked by Policy'}</span>
                    </Button>
                  )}
                  {latestSub?.subscription_status === 'PAUSED' && (
                    <Button
                      className="min-h-[44px] px-3 py-1.5 text-xs"
                      disabled={actionBusy || !online}
                      onClick={() => void runSubscriptionAction('RESUME')}
                    >
                      <PlayCircle className="h-4 w-4" />
                      <span>Resume Subscription</span>
                    </Button>
                  )}
                  {latestSub && (
                    <Button
                      variant="outline"
                      className="min-h-[44px] px-3 py-1.5 text-xs"
                      disabled={actionBusy || !online}
                      onClick={() => void runSubscriptionAction('RENEW', latestSub.plan_id)}
                    >
                      <RefreshCw className="h-4 w-4" />
                      <span>Create Renewal (Unpaid Request)</span>
                    </Button>
                  )}
                </div>
              </div>
            )}

            {/* Attendance */}
            <div>
              <h3 className="mb-2 text-xs font-extrabold uppercase tracking-wide text-slate-600">
                Recent Attendance ({detail.recent_attendance.length})
              </h3>
              {detail.recent_attendance.length === 0 ? (
                <p className="text-xs text-slate-500">No meal passes yet.</p>
              ) : (
                <div className="max-h-40 space-y-1.5 overflow-y-auto">
                  {detail.recent_attendance.map((a) => (
                    <div key={a.id} className="flex items-center justify-between rounded-xl border border-slate-200 px-3 py-2 text-xs">
                      <span className="font-semibold text-slate-800">
                        {a.meal_date} • {a.meal_slot}
                      </span>
                      <Badge tone={statusBadgeTone(a.status)}>{a.status}</Badge>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Payments (only shown when permitted) */}
            {detail.payments.length > 0 && (
              <div>
                <h3 className="mb-2 text-xs font-extrabold uppercase tracking-wide text-slate-600">
                  Payments ({detail.payments.length})
                </h3>
                <div className="max-h-36 space-y-1.5 overflow-y-auto">
                  {detail.payments.map((p) => (
                    <div key={p.id} className="flex items-center justify-between rounded-xl border border-slate-200 px-3 py-2 text-xs">
                      <span>
                        <strong>₹{p.amount.toFixed(0)}</strong> via {p.method}{' '}
                        {p.utr_number ? `(${p.utr_number})` : ''}
                      </span>
                      <Badge tone={statusBadgeTone(p.status)}>{p.status}</Badge>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </Modal>
    </OwnerLayout>
  );
}
