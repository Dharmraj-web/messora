import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Send, ShieldCheck } from 'lucide-react';
import { OwnerLayout } from '../../components/layout/Layouts';
import { Badge, Button, Card, Skeleton, statusBadgeTone, Textarea, useOnlineStatus } from '../../components/ui/Primitives';
import { useToast } from '../../context/ToastContext';
import { ApiError, apiRequest } from '../../lib/api';
import { MessTrustProfile, TrustDisputeItem } from '../../types';

interface OwnerTrustResponse {
  trust: MessTrustProfile;
  disputes: TrustDisputeItem[];
}

export function OwnerTrustPage() {
  const { showToast } = useToast();
  const online = useOnlineStatus();
  const queryClient = useQueryClient();
  const [reason, setReason] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const { data, isLoading } = useQuery({
    queryKey: ['owner-trust'],
    queryFn: () => apiRequest<OwnerTrustResponse>('/owner/trust'),
  });

  const submitDispute = async (e: React.FormEvent) => {
    e.preventDefault();
    if (reason.trim().length < 15) {
      showToast('Please provide at least 15 characters explaining your trust score review request.', 'error');
      return;
    }
    setSubmitting(true);
    try {
      await apiRequest('/owner/trust/dispute', {
        method: 'POST',
        body: JSON.stringify({ reason: reason.trim() }),
      });
      showToast('Trust score review dispute sent to Super Admin', 'success');
      setReason('');
      queryClient.invalidateQueries({ queryKey: ['owner-trust'] });
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Failed to submit dispute', 'error');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <OwnerLayout>
      <div className="space-y-6">
        <div>
          <Badge tone="emerald">Deterministic Reputation Engine</Badge>
          <h1 className="mt-2 text-2xl font-extrabold text-[#0F3D2E] sm:text-3xl">Messora Trust Score</h1>
          <p className="text-sm text-slate-600">
            100% earned from verified approvals, diner reviews, complaint resolution speed, fulfilled meal passes, and profile hygiene.
          </p>
        </div>

        {isLoading || !data ? (
          <Skeleton className="h-80" />
        ) : (
          <div className="grid gap-6 lg:grid-cols-12">
            <Card className="space-y-5 p-6 lg:col-span-7">
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-emerald-200 bg-emerald-50/70 p-4">
                <div>
                  <p className="text-xs font-bold uppercase tracking-wider text-[#0F3D2E]">Current Trust Score</p>
                  <p className="mt-1 text-3xl font-extrabold text-[#0F3D2E] tabular-nums">
                    {data.trust.score != null ? `${data.trust.score}/100` : 'Not enough data'}
                  </p>
                  <p className="mt-1 text-xs text-slate-700">{data.trust.label}</p>
                </div>
                <Badge tone="emerald" className="text-sm">
                  <ShieldCheck className="h-4 w-4" />
                  <span>{data.trust.tier.replace('_', ' ')}</span>
                </Badge>
              </div>

              <div className="space-y-3">
                <h2 className="text-sm font-extrabold uppercase tracking-wide text-slate-600">
                  Weighted Factor Breakdown
                </h2>
                {data.trust.components.length > 0 ? (
                  data.trust.components.map((c) => (
                    <div key={c.key} className="rounded-xl border border-slate-200 bg-[#FAFBF9] p-3.5">
                      <div className="flex items-center justify-between text-sm font-bold text-slate-900">
                        <span>{c.label}</span>
                        <span className="tabular-nums text-[#15803D]">
                          {c.score} / {c.max}
                        </span>
                      </div>
                    </div>
                  ))
                ) : (
                  <p className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
                    {data.trust.requirements_note}
                  </p>
                )}
              </div>

              <p className="rounded-xl bg-slate-100 p-3 text-xs text-slate-700">{data.trust.transparency_note}</p>
            </Card>

            <div className="space-y-6 lg:col-span-5">
              <Card className="p-6">
                <h2 className="text-base font-extrabold text-[#0F3D2E]">Request Super Admin Audit / Dispute</h2>
                <p className="mt-1 text-xs text-slate-600">
                  Notice stale signals or an unfair resolved-complaint count? Submit a formal dispute for Super Admin recalculation review.
                </p>
                <form onSubmit={submitDispute} className="mt-4 space-y-4">
                  <Textarea
                    label="Explain what should be reviewed"
                    rows={4}
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                    placeholder="e.g., Complaint #42 was closed directly with student but reflected late..."
                  />
                  <Button type="submit" className="min-h-[48px] w-full" disabled={submitting || !online}>
                    <Send className="h-4 w-4" />
                    <span>{submitting ? 'Submitting...' : 'Submit Trust Dispute'}</span>
                  </Button>
                </form>
              </Card>

              <Card className="space-y-3 p-6">
                <h2 className="text-base font-extrabold text-[#0F3D2E]">Submitted Disputes ({data.disputes.length})</h2>
                {data.disputes.length === 0 ? (
                  <p className="text-xs text-slate-500">No disputes submitted.</p>
                ) : (
                  <div className="space-y-2.5">
                    {data.disputes.map((d) => (
                      <div key={d.id} className="rounded-xl border border-slate-200 bg-[#FAFBF9] p-3 text-xs">
                        <div className="flex items-center justify-between gap-2">
                          <Badge tone={statusBadgeTone(d.status)}>{d.status}</Badge>
                          <span className="text-slate-500">
                            {new Date(d.created_at).toLocaleDateString('en-IN')}
                          </span>
                        </div>
                        <p className="mt-1.5 font-medium text-slate-800">{d.reason}</p>
                        {d.admin_note && (
                          <p className="mt-1.5 rounded-lg bg-white p-2 text-slate-700">
                            <strong>Admin Note:</strong> {d.admin_note}
                          </p>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </Card>
            </div>
          </div>
        )}
      </div>
    </OwnerLayout>
  );
}
