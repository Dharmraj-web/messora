import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowRight, CheckCircle2, XCircle } from 'lucide-react';
import { AdminLayout } from '../../components/layout/Layouts';
import { Badge, Button, Card, Modal, Skeleton, statusBadgeTone, Tabs, Textarea } from '../../components/ui/Primitives';
import { useToast } from '../../context/ToastContext';
import { ApiError, apiRequest } from '../../lib/api';
import { MessChangeRequest } from '../../types';

export function AdminChangeRequestsPage() {
  const [filter, setFilter] = useState('PENDING');
  const [rejectTarget, setRejectTarget] = useState<MessChangeRequest | null>(null);
  const [rejectNote, setRejectNote] = useState('');

  const { showToast } = useToast();
  const queryClient = useQueryClient();

  const { data: requests, isLoading } = useQuery({
    queryKey: ['admin-change-requests', filter],
    queryFn: () => apiRequest<MessChangeRequest[]>(`/admin/change-requests?status_filter=${filter}`),
  });

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['admin-change-requests'] });
    queryClient.invalidateQueries({ queryKey: ['admin-overview-badge'] });
  };

  const approve = async (cr: MessChangeRequest) => {
    try {
      await apiRequest(`/admin/change-requests/${cr.id}/approve`, {
        method: 'POST',
        body: JSON.stringify({ review_note: 'Verified and applied' }),
      });
      showToast(`Applied changes for ${cr.mess_name}!`, 'success');
      invalidate();
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Approval failed', 'error');
    }
  };

  const reject = async () => {
    if (!rejectTarget) return;
    try {
      await apiRequest(`/admin/change-requests/${rejectTarget.id}/reject`, {
        method: 'POST',
        body: JSON.stringify({ review_note: rejectNote }),
      });
      showToast('Change request rejected.', 'info');
      setRejectTarget(null);
      setRejectNote('');
      invalidate();
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Rejection failed', 'error');
    }
  };

  return (
    <AdminLayout>
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-extrabold text-[#0F3D2E]">Sensitive Change Requests</h1>
          <p className="text-sm text-gray-500">
            Review side-by-side diffs for Mess Name, Registered Address, and Ownership updates before publishing.
          </p>
        </div>

        <Tabs
          value={filter}
          onChange={setFilter}
          tabs={[
            { value: 'PENDING', label: 'Pending' },
            { value: 'APPROVED', label: 'Approved' },
            { value: 'REJECTED', label: 'Rejected' },
            { value: 'ALL', label: 'All' },
          ]}
        />

        {isLoading ? (
          <Skeleton className="h-56" />
        ) : !requests || requests.length === 0 ? (
          <Card className="p-8 text-center text-sm text-gray-500">No change requests in "{filter}".</Card>
        ) : (
          <div className="space-y-4">
            {requests.map((cr) => (
              <Card key={cr.id} className="space-y-4 p-5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h3 className="text-lg font-extrabold text-gray-900">{cr.mess_name || cr.mess_id}</h3>
                    {cr.reason && <p className="text-xs text-gray-500">Reason: {cr.reason}</p>}
                  </div>
                  <Badge tone={statusBadgeTone(cr.status)}>{cr.status}</Badge>
                </div>

                {/* Side-by-side Old vs New diff */}
                <div className="grid gap-3 md:grid-cols-2">
                  <div className="rounded-xl border border-red-200 bg-red-50/40 p-3.5 text-xs">
                    <p className="mb-1.5 font-bold uppercase text-red-700">Current Live Value</p>
                    {Object.entries(cr.old_values).map(([k, v]) => (
                      <p key={k} className="text-gray-700">
                        <strong>{k}:</strong> {typeof v === 'string' ? v : JSON.stringify(v)}
                      </p>
                    ))}
                  </div>
                  <div className="rounded-xl border border-emerald-200 bg-emerald-50/50 p-3.5 text-xs">
                    <p className="mb-1.5 flex items-center gap-1 font-bold uppercase text-[#15803D]">
                      <ArrowRight className="h-3.5 w-3.5" /> Requested New Value
                    </p>
                    {Object.entries(cr.new_values).map(([k, v]) => (
                      <p key={k} className="text-gray-900">
                        <strong>{k}:</strong> {typeof v === 'string' ? v : JSON.stringify(v)}
                      </p>
                    ))}
                  </div>
                </div>

                {cr.status === 'PENDING' && (
                  <div className="flex flex-wrap gap-2">
                    <Button onClick={() => approve(cr)}>
                      <CheckCircle2 className="h-4 w-4" />
                      <span>Approve &amp; Apply</span>
                    </Button>
                    <Button variant="danger" onClick={() => setRejectTarget(cr)}>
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

      <Modal open={Boolean(rejectTarget)} onClose={() => setRejectTarget(null)} title="Reject Change Request">
        <div className="space-y-4">
          <Textarea
            label="Rejection Reason"
            rows={3}
            value={rejectNote}
            onChange={(e) => setRejectNote(e.target.value)}
            placeholder="Provide reason for the mess owner..."
          />
          <Button variant="danger" className="w-full" disabled={!rejectNote.trim()} onClick={reject}>
            Confirm Rejection
          </Button>
        </div>
      </Modal>
    </AdminLayout>
  );
}
