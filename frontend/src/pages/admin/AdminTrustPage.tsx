import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { CheckCircle2, ShieldCheck, XCircle } from 'lucide-react';
import { AdminLayout } from '../../components/layout/Layouts';
import { Badge, Button, Card, EmptyState, Skeleton, statusBadgeTone, Textarea } from '../../components/ui/Primitives';
import { useToast } from '../../context/ToastContext';
import { ApiError, apiRequest } from '../../lib/api';
import { TrustDisputeItem } from '../../types';

export function AdminTrustPage() {
  const { showToast } = useToast();
  const queryClient = useQueryClient();
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [resolvingId, setResolvingId] = useState<string | null>(null);

  const { data: disputes, isLoading } = useQuery({
    queryKey: ['admin-trust-disputes'],
    queryFn: () => apiRequest<TrustDisputeItem[]>('/admin/trust/disputes'),
  });

  const resolveDispute = async (id: string, nextStatus: 'RESOLVED' | 'DISMISSED') => {
    const admin_note = (notes[id] || '').trim();
    if (admin_note.length < 5) {
      showToast('Enter an admin resolution note (at least 5 characters)', 'error');
      return;
    }
    setResolvingId(id);
    try {
      await apiRequest(`/admin/trust/disputes/${id}/resolve`, {
        method: 'POST',
        body: JSON.stringify({ status: nextStatus, admin_note }),
      });
      showToast(`Dispute ${nextStatus.toLowerCase()} & trust score recalculated from real DB signals`, 'success');
      queryClient.invalidateQueries({ queryKey: ['admin-trust-disputes'] });
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Failed to resolve dispute', 'error');
    } finally {
      setResolvingId(null);
    }
  };

  return (
    <AdminLayout>
      <div className="space-y-6">
        <div>
          <Badge tone="emerald">Tamper-Proof Governance</Badge>
          <h1 className="mt-2 text-2xl font-extrabold text-[#0F3D2E] sm:text-3xl">
            Messora Trust Disputes &amp; Audits
          </h1>
          <p className="text-sm text-slate-600">
            Review owner trust disputes and trigger an authoritative recalculation. Manual numeric score overrides are blocked by policy.
          </p>
        </div>

        {isLoading ? (
          <Skeleton className="h-64" />
        ) : !disputes || disputes.length === 0 ? (
          <EmptyState
            icon={<ShieldCheck className="h-7 w-7" />}
            title="No trust score disputes"
            description="When a mess owner requests a Trust Score review, it appears here for audit."
          />
        ) : (
          <div className="space-y-4">
            {disputes.map((d) => (
              <Card key={d.id} className="space-y-3 p-5 sm:p-6">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h2 className="text-lg font-extrabold text-[#0F3D2E]">{d.mess_name || 'Mess'}</h2>
                    <p className="text-xs text-slate-500">
                      Submitted {new Date(d.created_at).toLocaleString('en-IN')} • Computed Score:{' '}
                      <strong className="text-slate-900">
                        {d.trust_score != null ? `${d.trust_score}/100` : 'Not enough data'}
                      </strong>
                    </p>
                  </div>
                  <Badge tone={statusBadgeTone(d.status)}>{d.status}</Badge>
                </div>

                <div className="rounded-xl border border-slate-200 bg-[#FAFBF9] p-3 text-sm text-slate-800">
                  {d.reason}
                </div>

                {(d.status === 'OPEN' || d.status === 'UNDER_REVIEW') ? (
                  <div className="space-y-3 border-t border-slate-100 pt-3">
                    <Textarea
                      label="Audit Note (sent to Mess Owner)"
                      rows={2}
                      value={notes[d.id] || ''}
                      onChange={(e) => setNotes({ ...notes, [d.id]: e.target.value })}
                      placeholder="Document why metrics were recalculated or confirmed..."
                    />
                    <div className="flex flex-wrap gap-2">
                      <Button
                        className="min-h-[48px]"
                        disabled={resolvingId === d.id}
                        onClick={() => void resolveDispute(d.id, 'RESOLVED')}
                      >
                        <CheckCircle2 className="h-4 w-4" />
                        <span>Approve Audit &amp; Recalculate</span>
                      </Button>
                      <Button
                        variant="outline"
                        className="min-h-[48px]"
                        disabled={resolvingId === d.id}
                        onClick={() => void resolveDispute(d.id, 'DISMISSED')}
                      >
                        <XCircle className="h-4 w-4" />
                        <span>Dismiss Dispute</span>
                      </Button>
                    </div>
                  </div>
                ) : (
                  d.admin_note && (
                    <p className="rounded-xl bg-emerald-50 p-3 text-xs font-medium text-[#0F3D2E]">
                      <strong>Resolution Note:</strong> {d.admin_note}
                    </p>
                  )
                )}
              </Card>
            ))}
          </div>
        )}
      </div>
    </AdminLayout>
  );
}
