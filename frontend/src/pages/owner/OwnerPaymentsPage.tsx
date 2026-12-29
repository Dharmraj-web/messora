import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Banknote,
  BellRing,
  CheckCircle2,
  Clock,
  Crown,
  Download,
  FileText,
  Printer,
  Smartphone,
  XCircle,
} from 'lucide-react';
import { OwnerLayout } from '../../components/layout/Layouts';
import {
  Badge,
  Button,
  Card,
  EmptyState,
  Input,
  MessoraLogo,
  Modal,
  Skeleton,
  statusBadgeTone,
  Tabs,
  useOnlineStatus,
} from '../../components/ui/Primitives';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { usePageVisible } from '../../hooks/usePageVisible';
import { ApiError, apiRequest, downloadAuthenticatedFile } from '../../lib/api';
import { PaymentItem } from '../../types';

export function OwnerPaymentsPage() {
  const { user } = useAuth();
  const { showToast } = useToast();
  const online = useOnlineStatus();
  const visible = usePageVisible();
  const queryClient = useQueryClient();

  const [tab, setTab] = useState<'PENDING' | 'VERIFIED' | 'ALL'>('PENDING');
  const [approveTarget, setApproveTarget] = useState<PaymentItem | null>(null);
  const [denyTarget, setDenyTarget] = useState<PaymentItem | null>(null);
  const [denyReason, setDenyReason] = useState('');
  const [receiptTarget, setReceiptTarget] = useState<PaymentItem | null>(null);
  const [busy, setBusy] = useState(false);

  const { data: pendingQueue, isLoading: pendingLoading } = useQuery({
    queryKey: ['owner-payments-pending'],
    queryFn: () => apiRequest<PaymentItem[]>('/owner/payments/pending?limit=50'),
    enabled: Boolean(user && online),
    refetchInterval: user && online && visible ? 45_000 : false,
    refetchIntervalInBackground: false,
  });

  const { data: payments, isLoading } = useQuery({
    queryKey: ['owner-payments'],
    queryFn: () => apiRequest<PaymentItem[]>('/owner/payments'),
  });

  const pendingList = pendingQueue || [];
  const verifiedList = (payments || []).filter((p) => p.status === 'VERIFIED' || p.status === 'APPROVED');
  const shown = tab === 'PENDING' ? pendingList : tab === 'VERIFIED' ? verifiedList : payments || [];

  const invalidateAll = () => {
    queryClient.invalidateQueries({ queryKey: ['owner-payments-pending'] });
    queryClient.invalidateQueries({ queryKey: ['owner-payments'] });
    queryClient.invalidateQueries({ queryKey: ['owner-subscriptions'] });
    queryClient.invalidateQueries({ queryKey: ['owner-dashboard'] });
    queryClient.invalidateQueries({ queryKey: ['notifications'] });
  };

  const approvePayment = async () => {
    if (!approveTarget) return;
    setBusy(true);
    try {
      const endpoint =
        approveTarget.method === 'CASH' && approveTarget.status === 'INITIATED'
          ? `/owner/payments/${approveTarget.id}/confirm-cash`
          : `/owner/payments/${approveTarget.id}/approve`;
      const res = await apiRequest<{ receipt_number: string }>(endpoint, { method: 'POST' });
      showToast(`Approved! Receipt ${res.receipt_number} issued & student pass activated.`, 'success');
      setApproveTarget(null);
      invalidateAll();
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Approval failed', 'error');
    } finally {
      setBusy(false);
    }
  };

  const denyPayment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!denyTarget) return;
    setBusy(true);
    try {
      await apiRequest(`/owner/payments/${denyTarget.id}/deny`, {
        method: 'POST',
        body: JSON.stringify({ reason: denyReason.trim() || undefined }),
      });
      showToast('Payment request denied. Student notified and pass remains inactive.', 'info');
      setDenyTarget(null);
      setDenyReason('');
      invalidateAll();
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Could not deny payment', 'error');
    } finally {
      setBusy(false);
    }
  };

  return (
    <OwnerLayout>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-2xl font-extrabold text-[#0F3D2E]">Pending Payments &amp; Ledger</h1>
              {pendingList.length > 0 && (
                <Badge tone="amber">{pendingList.length} Pending Approval</Badge>
              )}
            </div>
            <p className="text-sm text-gray-500">
              1-tap verify Cash receipts and Direct UPI (UTR) references before activating student passes.
            </p>
          </div>
          {user?.role === 'MESS_OWNER' && (
            <div className="flex flex-wrap gap-2">
              {pendingList.length > 0 && (
                <Button
                  variant="secondary"
                  disabled={!online || busy}
                  onClick={async () => {
                    setBusy(true);
                    try {
                      const res = await apiRequest<{ approved_count: number }>('/owner/payments/bulk-approve', {
                        method: 'POST',
                        body: JSON.stringify({ payment_ids: pendingList.map((p) => p.id) }),
                      });
                      showToast(`Bulk-approved ${res.approved_count} payments!`, 'success');
                      invalidateAll();
                    } catch (err) {
                      showToast(err instanceof ApiError ? err.message : 'Bulk approve failed', 'error');
                    } finally {
                      setBusy(false);
                    }
                  }}
                >
                  <Crown className="h-4 w-4 text-[#F59E0B]" />
                  <span>Bulk Approve ({pendingList.length})</span>
                </Button>
              )}
              <Button
                variant="outline"
                disabled={!online || busy}
                onClick={async () => {
                  setBusy(true);
                  try {
                    const res = await apiRequest<{ reminded_count: number }>('/owner/payments/send-reminders', {
                      method: 'POST',
                    });
                    showToast(`Sent payment reminders to ${res.reminded_count} student(s).`, 'info');
                  } catch (err) {
                    showToast(err instanceof ApiError ? err.message : 'Reminder failed', 'error');
                  } finally {
                    setBusy(false);
                  }
                }}
              >
                <BellRing className="h-4 w-4 text-[#15803D]" />
                <span>Reminders (Pro)</span>
              </Button>
              <Button
                variant="outline"
                disabled={!online}
                onClick={async () => {
                  try {
                    await downloadAuthenticatedFile('/owner/export/payments', 'mess-payments.csv');
                    showToast('Payments CSV downloaded.', 'success');
                  } catch (err) {
                    showToast(err instanceof ApiError ? err.message : 'Export failed', 'error');
                  }
                }}
              >
                <Download className="h-4 w-4" />
                <span>Export CSV (Pro)</span>
              </Button>
            </div>
          )}
        </div>

        <Tabs
          value={tab}
          onChange={setTab}
          tabs={[
            { value: 'PENDING', label: 'Pending Payments', count: pendingList.length },
            { value: 'VERIFIED', label: 'Approved Ledger', count: verifiedList.length },
            { value: 'ALL', label: 'All Transactions', count: payments?.length || 0 },
          ]}
        />

        {(tab === 'PENDING' ? pendingLoading : isLoading) ? (
          <Skeleton className="h-56" />
        ) : shown.length === 0 ? (
          <EmptyState
            icon={<Banknote className="h-6 w-6" />}
            title="No payments in this tab"
            description="Pending Cash & Direct UPI verification requests and approved receipts appear here."
          />
        ) : (
          <div className="space-y-3">
            {shown.map((p) => {
              const isPending = p.status === 'PENDING_OWNER_APPROVAL' || (p.method === 'CASH' && p.status === 'INITIATED');
              const isVerified = p.status === 'VERIFIED' || p.status === 'APPROVED';
              const isDigital = p.method === 'UPI_DIRECT' || p.method === 'RAZORPAY_UPI' || p.method === 'ONLINE';
              const methodLabel =
                p.method === 'RAZORPAY_UPI' ? 'Razorpay UPI' : p.method === 'UPI_DIRECT' ? 'UPI' : p.method;

              return (
                <Card key={p.id} className="space-y-4 p-5">
                  <div className="flex flex-wrap items-start justify-between gap-4">
                    <div className="space-y-1.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge tone={isDigital ? 'indigo' : 'amber'}>{methodLabel}</Badge>
                        <Badge tone={statusBadgeTone(p.status)}>{p.status.replace(/_/g, ' ')}</Badge>
                        {p.messora_txn_ref && (
                          <span className="font-mono text-xs font-semibold text-gray-500">{p.messora_txn_ref}</span>
                        )}
                        {p.receipt_number && (
                          <span className="text-xs font-extrabold text-[#0F3D2E] tabular-nums">{p.receipt_number}</span>
                        )}
                      </div>

                      <h3 className="text-base font-extrabold text-gray-900">
                        {p.student_name}
                        {p.student_mobile ? ` (${p.student_mobile})` : ''} •{' '}
                        {String(p.receipt_metadata?.plan_name || p.receipt_metadata?.label || p.target_type.replace('_', ' '))}
                      </h3>

                      {p.owner_message && (
                        <p className="rounded-xl border border-emerald-300 bg-emerald-50 px-3 py-1.5 text-sm font-bold text-[#0F3D2E]">
                          {p.owner_message}
                        </p>
                      )}

                      <p className="flex items-center gap-1.5 text-xs font-medium text-slate-600 tabular-nums">
                        <Clock className="h-3.5 w-3.5" />
                        <span>{new Date(p.created_at).toLocaleString()}</span>
                      </p>

                      {p.utr_number && (
                        <div className="mt-2 inline-flex items-center gap-2 rounded-xl border border-slate-300 bg-slate-50 px-3 py-1.5">
                          <Smartphone className="h-4 w-4 text-[#15803D]" />
                          <span className="text-xs font-semibold text-slate-700">Transaction ID:</span>
                          <strong className="font-mono text-sm tracking-wider text-[#0F3D2E]">
                            {p.utr_number}
                          </strong>
                        </div>
                      )}

                      {p.student_note && (
                        <p className="mt-1 rounded-xl border border-slate-300 bg-slate-50 px-3 py-2 text-xs text-slate-900">
                          <strong className="text-slate-950">Student Note:</strong> {p.student_note}
                        </p>
                      )}

                      {p.rejection_reason && (
                        <p className="rounded-lg border border-red-300 bg-red-50 px-3 py-1.5 text-xs font-semibold text-red-950">
                          Reason: {p.rejection_reason}
                        </p>
                      )}
                    </div>

                    <div className="flex flex-col items-end gap-3">
                      <span className="text-2xl font-extrabold text-[#0F3D2E] tabular-nums">
                        ₹{p.amount_inr.toFixed(0)}
                      </span>

                      {isPending && (
                        <div className="flex flex-wrap gap-2">
                          <Button
                            variant="danger"
                            className="min-h-[48px]"
                            disabled={!online}
                            onClick={() => {
                              setDenyTarget(p);
                              setDenyReason('');
                            }}
                          >
                            <XCircle className="h-4 w-4" />
                            <span>Deny</span>
                          </Button>
                          <Button
                            className="min-h-[48px]"
                            disabled={!online}
                            onClick={() => setApproveTarget(p)}
                          >
                            <CheckCircle2 className="h-4 w-4" />
                            <span>Approve &amp; Activate</span>
                          </Button>
                        </div>
                      )}

                      {isVerified && (
                        <Button variant="outline" className="min-h-[48px]" onClick={() => setReceiptTarget(p)}>
                          <FileText className="h-4 w-4" />
                          <span>Receipt</span>
                        </Button>
                      )}
                    </div>
                  </div>
                </Card>
              );
            })}
          </div>
        )}
      </div>

      {/* Approve & Activate Modal */}
      <Modal
        open={Boolean(approveTarget)}
        onClose={() => setApproveTarget(null)}
        title="Approve Payment & Activate Pass"
      >
        {approveTarget && (
          <div className="space-y-4">
            <p className="text-sm text-gray-700">
              Confirm you received{' '}
              <strong className="tabular-nums">₹{approveTarget.amount_inr.toFixed(0)}</strong> from{' '}
              <strong>{approveTarget.student_name}</strong> via{' '}
              <strong>{approveTarget.method === 'UPI_DIRECT' ? 'Direct UPI' : 'Cash'}</strong>?
            </p>
            {approveTarget.utr_number && (
              <div className="rounded-xl border border-indigo-200 bg-indigo-50 p-3 text-sm">
                Verify UTR in your UPI app / soundbox:{' '}
                <strong className="font-mono text-base tracking-wider text-[#0F3D2E]">
                  {approveTarget.utr_number}
                </strong>
              </div>
            )}
            <p className="rounded-xl bg-emerald-50 p-3 text-xs text-[#15803D]">
              This immediately issues a stamped receipt and activates the student&apos;s subscription or Digital Meal Pass.
            </p>
            <div className="flex gap-2.5">
              <Button variant="outline" className="min-h-[48px] flex-1" onClick={() => setApproveTarget(null)} disabled={busy}>
                Cancel
              </Button>
              <Button className="min-h-[48px] flex-1" onClick={approvePayment} disabled={busy || !online}>
                {busy ? 'Activating...' : 'Approve & Activate'}
              </Button>
            </div>
          </div>
        )}
      </Modal>

      {/* Deny Payment Modal */}
      <Modal
        open={Boolean(denyTarget)}
        onClose={() => setDenyTarget(null)}
        title="Deny Payment Request"
      >
        {denyTarget && (
          <form onSubmit={denyPayment} className="space-y-4">
            <p className="text-sm text-gray-700">
              Decline <strong>{denyTarget.student_name}</strong>&apos;s ₹{denyTarget.amount_inr.toFixed(0)}{' '}
              {denyTarget.method === 'UPI_DIRECT' ? `UPI (UTR ${denyTarget.utr_number || 'N/A'})` : 'Cash'} request?
            </p>
            <Input
              label="Optional Short Reason"
              value={denyReason}
              onChange={(e) => setDenyReason(e.target.value)}
              placeholder="e.g., UTR not found in bank statement / Cash not received"
            />
            <div className="flex gap-2.5">
              <Button
                type="button"
                variant="outline"
                className="min-h-[48px] flex-1"
                onClick={() => setDenyTarget(null)}
                disabled={busy}
              >
                Cancel
              </Button>
              <Button type="submit" variant="danger" className="min-h-[48px] flex-1" disabled={busy || !online}>
                {busy ? 'Denying...' : 'Deny Payment'}
              </Button>
            </div>
          </form>
        )}
      </Modal>

      {/* Printable Digital Receipt Modal */}
      <Modal
        open={Boolean(receiptTarget)}
        onClose={() => setReceiptTarget(null)}
        title={`Digital Receipt — ${receiptTarget?.receipt_number || ''}`}
      >
        {receiptTarget && (
          <div className="space-y-3 text-sm">
            <div className="flex items-center justify-between border-b border-gray-100 pb-3">
              <MessoraLogo variant="horizontal" surface="light" size="sm" subtitle="Verified Payment Receipt" />
              <span className="text-xs font-extrabold text-[#0F3D2E] tabular-nums">{receiptTarget.receipt_number}</span>
            </div>
            <div className="divide-y divide-gray-100 rounded-2xl border border-gray-200 bg-[#FAFBF9] p-4">
              <div className="flex justify-between py-2">
                <span className="text-gray-500">Receipt No</span>
                <strong className="tabular-nums">{receiptTarget.receipt_number}</strong>
              </div>
              <div className="flex justify-between py-2">
                <span className="text-gray-500">Student</span>
                <strong>{receiptTarget.student_name}</strong>
              </div>
              <div className="flex justify-between py-2">
                <span className="text-gray-500">Amount Paid</span>
                <strong className="tabular-nums">₹{receiptTarget.amount_inr.toFixed(2)}</strong>
              </div>
              <div className="flex justify-between py-2">
                <span className="text-gray-500">Method</span>
                <strong>{receiptTarget.method}</strong>
              </div>
              {receiptTarget.utr_number && (
                <div className="flex justify-between py-2">
                  <span className="text-gray-500">UTR Number</span>
                  <strong className="font-mono">{receiptTarget.utr_number}</strong>
                </div>
              )}
            </div>
            <p className="rounded-xl bg-emerald-50 p-3 text-xs font-semibold text-[#15803D]">
              {String(receiptTarget.receipt_metadata?.confirmation_label || 'Verified Payment')}
            </p>
            <Button variant="outline" className="min-h-[48px] w-full" onClick={() => window.print()}>
              <Printer className="h-4 w-4" />
              <span>Print Receipt</span>
            </Button>
          </div>
        )}
      </Modal>
    </OwnerLayout>
  );
}
