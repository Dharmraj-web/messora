import { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { CheckCircle2, Crown, FileText, MapPin, Phone, Users } from 'lucide-react';
import { AdminLayout } from '../../components/layout/Layouts';
import {
  Badge,
  Button,
  Card,
  Drawer,
  FoodFallbackImage,
  Input,
  Modal,
  Select,
  Skeleton,
  statusBadgeTone,
  Tabs,
  Textarea,
} from '../../components/ui/Primitives';
import { useToast } from '../../context/ToastContext';
import { ApiError, apiRequest, resolveAssetUrl } from '../../lib/api';
import { MessAdminOut, ProUpgradeRequestItem } from '../../types';

export function AdminMessApprovalsPage({ defaultFilter = 'PENDING' }: { defaultFilter?: string }) {
  const [searchParams] = useSearchParams();
  const [filter, setFilter] = useState(defaultFilter);
  const [selected, setSelected] = useState<MessAdminOut | null>(null);
  const [noteModal, setNoteModal] = useState<{
    mess: MessAdminOut;
    action: 'reject' | 'request-resubmission' | 'suspend';
    title: string;
  } | null>(null);
  const [noteText, setNoteText] = useState('');
  const [payoutForm, setPayoutForm] = useState({
    payout_mode: 'LEDGER_MANUAL',
    payout_status: 'PENDING_SETUP',
    razorpay_account_id: '',
    settlement_bank_ref: '',
  });
  const [payoutBusy, setPayoutBusy] = useState(false);

  const { showToast } = useToast();
  const queryClient = useQueryClient();

  const { data: messes, isLoading } = useQuery({
    queryKey: ['admin-messes', filter],
    queryFn: () => apiRequest<MessAdminOut[]>(`/admin/messes?status_filter=${filter}`),
  });

  const { data: planRequests } = useQuery({
    queryKey: ['admin-plan-requests'],
    queryFn: () => apiRequest<ProUpgradeRequestItem[]>('/admin/plan-requests?status_filter=PENDING'),
  });

  useEffect(() => {
    const messParam = searchParams.get('mess');
    if (messParam && messes) {
      const found = messes.find((m) => m.id === messParam);
      if (found) setSelected(found);
    }
  }, [searchParams, messes]);

  useEffect(() => {
    if (selected) {
      setPayoutForm({
        payout_mode: selected.payout_mode || 'LEDGER_MANUAL',
        payout_status: selected.payout_status || 'PENDING_SETUP',
        razorpay_account_id: selected.razorpay_account_id || '',
        settlement_bank_ref: selected.settlement_bank_ref || '',
      });
    }
  }, [selected]);

  const savePayoutConfig = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selected) return;
    setPayoutBusy(true);
    try {
      const updated = await apiRequest<MessAdminOut>(`/admin/messes/${selected.id}/payout`, {
        method: 'PATCH',
        body: JSON.stringify({
          payout_mode: payoutForm.payout_mode,
          payout_status: payoutForm.payout_status,
          razorpay_account_id: payoutForm.razorpay_account_id.trim() || null,
          settlement_bank_ref: payoutForm.settlement_bank_ref.trim() || null,
        }),
      });
      setSelected(updated);
      showToast(`Saved Route & Payout config for ${selected.name}.`, 'success');
      invalidate();
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Failed to save payout settings', 'error');
    } finally {
      setPayoutBusy(false);
    }
  };

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['admin-messes'] });
    queryClient.invalidateQueries({ queryKey: ['admin-plan-requests'] });
    queryClient.invalidateQueries({ queryKey: ['admin-overview'] });
    queryClient.invalidateQueries({ queryKey: ['admin-overview-badge'] });
  };

  const updateMessPlan = async (
    messId: string,
    payload: {
      plan_tier: 'FREE' | 'PRO';
      billing_cycle?: 'MONTHLY' | 'YEARLY' | 'TRIAL';
      request_id?: string;
      request_action?: 'APPROVE' | 'REJECT';
    }
  ) => {
    try {
      await apiRequest(`/admin/messes/${messId}/plan`, {
        method: 'POST',
        body: JSON.stringify(payload),
      });
      showToast(
        payload.request_action === 'REJECT'
          ? 'Upgrade request declined.'
          : `Updated mess plan to ${payload.plan_tier}${payload.billing_cycle ? ` (${payload.billing_cycle})` : ''}.`,
        'success'
      );
      invalidate();
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Plan update failed', 'error');
    }
  };

  const approveOrReactivate = async (mess: MessAdminOut, action: 'approve' | 'reactivate') => {
    try {
      const updated = await apiRequest<MessAdminOut>(`/admin/messes/${mess.id}/${action}`, {
        method: 'POST',
        body: JSON.stringify({ note: 'Verified by Messora Super Admin' }),
      });
      showToast(`${mess.name} is now APPROVED.`, 'success');
      setSelected(updated);
      invalidate();
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Action failed', 'error');
    }
  };

  const submitNoteAction = async () => {
    if (!noteModal) return;
    try {
      const updated = await apiRequest<MessAdminOut>(`/admin/messes/${noteModal.mess.id}/${noteModal.action}`, {
        method: 'POST',
        body: JSON.stringify({ note: noteText }),
      });
      showToast(`Updated ${noteModal.mess.name} status to ${updated.status}.`, 'success');
      setSelected(updated);
      setNoteModal(null);
      setNoteText('');
      invalidate();
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Action failed', 'error');
    }
  };

  return (
    <AdminLayout>
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-extrabold text-[#0F3D2E]">
            {defaultFilter === 'ALL' ? 'All Registered Messes' : 'Mess Approvals Queue'}
          </h1>
          <p className="text-sm text-gray-500">
            Review verification documents, approve listings, or request resubmission with mandatory feedback.
          </p>
        </div>

        {planRequests && planRequests.length > 0 && (
          <Card className="border-amber-300 bg-amber-50/70 p-4 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-sm font-extrabold text-[#0F3D2E]">
                <Crown className="h-4 w-4 text-[#F59E0B]" />
                <span>Pending Messora Pro Upgrade Requests ({planRequests.length})</span>
              </div>
            </div>
            <div className="grid gap-3 md:grid-cols-2">
              {planRequests.map((req) => (
                <div key={req.id} className="rounded-xl border border-amber-200 bg-white p-3.5 text-xs space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <strong className="text-sm text-[#0F3D2E]">{req.mess_name || 'Mess'}</strong>
                    <Badge tone="indigo">
                      {req.billing_cycle} • ₹{req.quoted_amount_inr}
                    </Badge>
                  </div>
                  <p className="text-slate-600">
                    Owner: {req.owner_name || 'Owner'}
                    {req.payment_reference ? ` • Ref: ${req.payment_reference}` : ''}
                  </p>
                  {req.owner_note && <p className="text-slate-700">Note: {req.owner_note}</p>}
                  <div className="flex flex-wrap gap-2 pt-1">
                    <Button
                      className="min-h-[40px] px-3 text-xs"
                      onClick={() =>
                        updateMessPlan(req.mess_id, {
                          plan_tier: 'PRO',
                          billing_cycle: req.billing_cycle,
                          request_id: req.id,
                          request_action: 'APPROVE',
                        })
                      }
                    >
                      Activate Pro
                    </Button>
                    <Button
                      variant="outline"
                      className="min-h-[40px] px-3 text-xs"
                      onClick={() =>
                        updateMessPlan(req.mess_id, {
                          plan_tier: 'FREE',
                          request_id: req.id,
                          request_action: 'REJECT',
                        })
                      }
                    >
                      Decline
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          </Card>
        )}

        <Tabs
          value={filter}
          onChange={setFilter}
          tabs={[
            { value: 'PENDING', label: 'Pending' },
            { value: 'APPROVED', label: 'Approved' },
            { value: 'RESUBMISSION_REQUIRED', label: 'Resubmission' },
            { value: 'REJECTED', label: 'Rejected' },
            { value: 'SUSPENDED', label: 'Suspended' },
            { value: 'ALL', label: 'All' },
          ]}
        />

        {isLoading ? (
          <Skeleton className="h-56" />
        ) : !messes || messes.length === 0 ? (
          <Card className="p-8 text-center text-sm text-gray-500">No messes in "{filter}" status.</Card>
        ) : (
          <div className="grid gap-4 md:grid-cols-2">
            {messes.map((m) => (
              <Card key={m.id} className="flex flex-col justify-between p-5">
                <div>
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <Badge tone={statusBadgeTone(m.status)}>{m.status}</Badge>
                        <Badge tone={m.is_pro ? 'indigo' : 'slate'}>{m.is_pro ? 'PRO 👑' : 'FREE'}</Badge>
                      </div>
                      <h3 className="mt-2 text-lg font-extrabold text-gray-900">{m.name}</h3>
                    </div>
                    <span className="rounded-lg bg-gray-100 px-2 py-0.5 text-[11px] font-bold text-gray-600">
                      {m.category}
                    </span>
                  </div>
                  <p className="mt-1.5 flex items-center gap-1.5 text-xs text-gray-600">
                    <MapPin className="h-3.5 w-3.5 text-[#16A34A]" />
                    <span>
                      {m.area}, {m.city} ({m.pincode})
                    </span>
                  </p>
                  <p className="mt-1 text-xs text-gray-500">
                    Owner: {m.owner_name} ({m.owner_email}) • Staff: {m.employee_count}
                  </p>
                </div>

                <div className="mt-4 flex flex-wrap gap-2 border-t border-gray-100 pt-3">
                  <Button variant="outline" className="min-h-[38px] text-xs" onClick={() => setSelected(m)}>
                    Inspect Details
                  </Button>
                  {m.status === 'PENDING' && (
                    <Button
                      className="min-h-[38px] text-xs"
                      onClick={() => approveOrReactivate(m, 'approve')}
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      <span>Approve</span>
                    </Button>
                  )}
                </div>
              </Card>
            ))}
          </div>
        )}
      </div>

      {/* Inspection Drawer */}
      <Drawer open={Boolean(selected)} onClose={() => setSelected(null)} title={selected?.name || 'Mess Details'}>
        {selected && (
          <div className="space-y-5">
            <div className="flex items-center justify-between">
              <Badge tone={statusBadgeTone(selected.status)}>{selected.status}</Badge>
              <span className="text-xs font-semibold text-gray-500">Slug: {selected.slug}</span>
            </div>

            {selected.photos[0] && (
              <FoodFallbackImage
                src={selected.photos[0].photo_url}
                alt={selected.name}
                className="h-44 w-full rounded-xl object-cover"
              />
            )}

            <div className="space-y-2 rounded-2xl bg-[#FAFBF9] p-4 text-sm">
              <p>
                <strong>Address:</strong> {selected.registered_address}, {selected.area}, {selected.city} -{' '}
                {selected.pincode}
              </p>
              <p className="flex items-center gap-1.5">
                <Phone className="h-4 w-4 text-[#16A34A]" />
                <span>{selected.contact_phone}</span>
              </p>
              <p className="flex items-center gap-1.5">
                <Users className="h-4 w-4 text-[#16A34A]" />
                <span>
                  Owner: {selected.owner_name} ({selected.owner_mobile}) • {selected.employee_count} staff
                </span>
              </p>
              <p>
                <strong>Ownership Info:</strong> {JSON.stringify(selected.ownership_info)}
              </p>
              {selected.description && (
                <p>
                  <strong>Description:</strong> {selected.description}
                </p>
              )}
            </div>

            <div>
              <h4 className="mb-2 text-xs font-bold uppercase text-gray-500">Verification Documents</h4>
              {selected.documents.length === 0 ? (
                <p className="text-xs text-gray-500">No documents uploaded.</p>
              ) : (
                <div className="space-y-2">
                  {selected.documents.map((d) => (
                    <a
                      key={d.id}
                      href={resolveAssetUrl(d.file_url)}
                      target="_blank"
                      rel="noreferrer"
                      className="flex items-center justify-between rounded-xl border border-gray-200 px-3.5 py-2.5 text-xs font-semibold text-[#0F3D2E] hover:bg-emerald-50"
                    >
                      <span className="flex items-center gap-2">
                        <FileText className="h-4 w-4 text-[#16A34A]" />
                        {d.file_name}
                      </span>
                      <span>{d.doc_type}</span>
                    </a>
                  ))}
                </div>
              )}
            </div>

            {selected.admin_review_note && (
              <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-950">
                <strong>Last Review Note:</strong> {selected.admin_review_note}
              </div>
            )}

            <form onSubmit={savePayoutConfig} className="space-y-3 rounded-2xl border border-gray-200 bg-[#FAFBF9] p-4">
              <div className="flex items-center justify-between">
                <h4 className="text-xs font-bold uppercase tracking-wide text-[#0F3D2E]">
                  Razorpay Route &amp; Payout Settings
                </h4>
                <Badge tone={statusBadgeTone(payoutForm.payout_status)}>
                  {payoutForm.payout_status.replace(/_/g, ' ')}
                </Badge>
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <Select
                  label="Payout Mode"
                  value={payoutForm.payout_mode}
                  onChange={(e) => setPayoutForm({ ...payoutForm, payout_mode: e.target.value })}
                >
                  <option value="LEDGER_MANUAL">LEDGER_MANUAL</option>
                  <option value="ROUTE_LINKED">ROUTE_LINKED</option>
                  <option value="CASH_ONLY">CASH_ONLY</option>
                </Select>
                <Select
                  label="Payout Status"
                  value={payoutForm.payout_status}
                  onChange={(e) => setPayoutForm({ ...payoutForm, payout_status: e.target.value })}
                >
                  <option value="PENDING_SETUP">PENDING_SETUP</option>
                  <option value="VERIFIED">VERIFIED</option>
                  <option value="SUSPENDED">SUSPENDED</option>
                </Select>
                <Input
                  label="Razorpay Linked Account ID"
                  value={payoutForm.razorpay_account_id}
                  onChange={(e) => setPayoutForm({ ...payoutForm, razorpay_account_id: e.target.value })}
                  placeholder="acc_xxxxxxxxxxxxxx"
                />
                <Input
                  label="Settlement Bank Ref (Masked)"
                  value={payoutForm.settlement_bank_ref}
                  onChange={(e) => setPayoutForm({ ...payoutForm, settlement_bank_ref: e.target.value })}
                  placeholder="e.g., HDFC •••• 4321"
                />
              </div>
              <Button type="submit" variant="secondary" className="min-h-[48px] w-full" disabled={payoutBusy}>
                {payoutBusy ? 'Saving Payout Config...' : 'Save Payout & Route Config'}
              </Button>
            </form>

            <div className="space-y-3 rounded-2xl border border-emerald-200 bg-emerald-50/40 p-4">
              <div className="flex items-center justify-between gap-2">
                <h4 className="text-xs font-bold uppercase tracking-wide text-[#0F3D2E]">
                  Messora SaaS Plan Tier
                </h4>
                <Badge tone={selected.is_pro ? 'indigo' : 'slate'}>
                  {selected.is_pro ? `PRO (${selected.billing_cycle || 'ACTIVE'})` : 'FREE'}
                </Badge>
              </div>
              <div className="flex flex-wrap gap-2">
                <Button
                  type="button"
                  variant="secondary"
                  className="min-h-[42px] text-xs"
                  onClick={() => updateMessPlan(selected.id, { plan_tier: 'PRO', billing_cycle: 'MONTHLY' })}
                >
                  Activate Pro Monthly
                </Button>
                <Button
                  type="button"
                  className="min-h-[42px] text-xs"
                  onClick={() => updateMessPlan(selected.id, { plan_tier: 'PRO', billing_cycle: 'YEARLY' })}
                >
                  Activate Pro Yearly
                </Button>
                {selected.is_pro && (
                  <Button
                    type="button"
                    variant="outline"
                    className="min-h-[42px] text-xs"
                    onClick={() => updateMessPlan(selected.id, { plan_tier: 'FREE' })}
                  >
                    Downgrade to Free
                  </Button>
                )}
              </div>
            </div>

            <div className="flex flex-wrap gap-2 border-t border-gray-100 pt-4">
              {selected.status !== 'APPROVED' && (
                <Button onClick={() => approveOrReactivate(selected, selected.status === 'SUSPENDED' ? 'reactivate' : 'approve')}>
                  {selected.status === 'SUSPENDED' ? 'Reactivate Mess' : 'Approve Mess'}
                </Button>
              )}
              {selected.status === 'PENDING' && (
                <>
                  <Button
                    variant="outline"
                    onClick={() =>
                      setNoteModal({
                        mess: selected,
                        action: 'request-resubmission',
                        title: 'Request Resubmission',
                      })
                    }
                  >
                    Request Resubmission
                  </Button>
                  <Button
                    variant="danger"
                    onClick={() =>
                      setNoteModal({
                        mess: selected,
                        action: 'reject',
                        title: 'Reject Mess Application',
                      })
                    }
                  >
                    Reject
                  </Button>
                </>
              )}
              {selected.status === 'APPROVED' && (
                <Button
                  variant="danger"
                  onClick={() =>
                    setNoteModal({
                      mess: selected,
                      action: 'suspend',
                      title: 'Suspend Mess',
                    })
                  }
                >
                  Suspend Mess
                </Button>
              )}
            </div>
          </div>
        )}
      </Drawer>

      <Modal open={Boolean(noteModal)} onClose={() => setNoteModal(null)} title={noteModal?.title || 'Review Note'}>
        <div className="space-y-4">
          <Textarea
            label="Mandatory Review Note"
            required
            rows={3}
            value={noteText}
            onChange={(e) => setNoteText(e.target.value)}
            placeholder="Explain clearly why this action is being taken..."
          />
          <Button
            variant={noteModal?.action === 'request-resubmission' ? 'secondary' : 'danger'}
            className="w-full"
            disabled={!noteText.trim()}
            onClick={submitNoteAction}
          >
            Confirm Action
          </Button>
        </div>
      </Modal>
    </AdminLayout>
  );
}
