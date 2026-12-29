import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Download, FileText, Receipt } from 'lucide-react';
import { PublicLayout } from '../../components/layout/Layouts';
import { DigitalReceiptModal } from '../../components/payments/DigitalReceiptModal';
import { Badge, Button, Card, EmptyState, Skeleton, statusBadgeTone } from '../../components/ui/Primitives';
import { useToast } from '../../context/ToastContext';
import { apiRequest, downloadAuthenticatedFile } from '../../lib/api';
import { PaymentItem } from '../../types';

export function StudentReceiptsPage() {
  const { showToast } = useToast();
  const [filter, setFilter] = useState<'VERIFIED' | 'ALL'>('VERIFIED');
  const [activeReceipt, setActiveReceipt] = useState<PaymentItem | null>(null);

  const { data: payments, isLoading } = useQuery({
    queryKey: ['student-payments-receipts'],
    queryFn: () => apiRequest<PaymentItem[]>('/student/payments?limit=50'),
  });

  const rows = (payments || []).filter((p) =>
    filter === 'VERIFIED' ? p.status === 'VERIFIED' || p.status === 'APPROVED' : true
  );

  return (
    <PublicLayout>
      <div className="mx-auto max-w-5xl space-y-6 px-4 py-8 sm:px-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <Badge tone="emerald">Verified Payment Records</Badge>
            <h1 className="mt-2 text-2xl font-extrabold text-[#0F3D2E] sm:text-3xl">Digital Receipts</h1>
            <p className="text-sm text-slate-600">
              Official Messora receipts for every verified Cash and UPI payment. Download, print, or share anytime.
            </p>
          </div>
          <div className="flex gap-2">
            <Button
              variant={filter === 'VERIFIED' ? 'primary' : 'outline'}
              className="min-h-[44px] px-3 py-1.5 text-xs"
              onClick={() => setFilter('VERIFIED')}
            >
              Verified Only
            </Button>
            <Button
              variant={filter === 'ALL' ? 'primary' : 'outline'}
              className="min-h-[44px] px-3 py-1.5 text-xs"
              onClick={() => setFilter('ALL')}
            >
              All Payments
            </Button>
          </div>
        </div>

        {isLoading ? (
          <Skeleton className="h-72" />
        ) : rows.length === 0 ? (
          <EmptyState
            icon={<Receipt className="h-7 w-7" />}
            title="No verified receipts yet"
            description="Once a mess owner approves your UPI/Cash payment or Razorpay verifies your order, your official digital receipt will appear here."
            action={
              <Link to="/explore">
                <Button className="min-h-[48px]">Explore Messes</Button>
              </Link>
            }
          />
        ) : (
          <div className="space-y-3">
            {rows.map((p) => {
              const verified = p.status === 'VERIFIED' || p.status === 'APPROVED';
              return (
                <Card key={p.id} className="flex flex-col justify-between gap-4 p-5 sm:flex-row sm:items-center">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs font-bold text-[#0F3D2E]">
                        {p.receipt_number || p.messora_txn_ref || p.id.slice(0, 8)}
                      </span>
                      <Badge tone={statusBadgeTone(p.status)}>{p.status}</Badge>
                      <Badge tone="slate">{p.target_type.replace('_', ' ')}</Badge>
                    </div>
                    <p className="text-base font-extrabold text-slate-900">{p.mess_name}</p>
                    <p className="text-xs text-slate-600">
                      Method: {p.method.replace('_', ' ')} •{' '}
                      {p.utr_number ? `UTR: ${p.utr_number} • ` : ''}
                      {new Date(p.verified_at || p.created_at).toLocaleString('en-IN', {
                        dateStyle: 'medium',
                        timeStyle: 'short',
                      })}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2 sm:justify-end">
                    <span className="mr-2 text-xl font-extrabold text-[#0F3D2E] tabular-nums">
                      ₹{p.amount_inr.toFixed(2)}
                    </span>
                    {verified ? (
                      <>
                        <Button className="min-h-[48px] px-3 text-xs" onClick={() => setActiveReceipt(p)}>
                          <FileText className="h-4 w-4" />
                          <span>View Receipt</span>
                        </Button>
                        <Button
                          variant="outline"
                          className="min-h-[48px] px-3 text-xs"
                          onClick={() =>
                            downloadAuthenticatedFile(
                              `/payments/${p.id}/receipt?format=html`,
                              `${p.receipt_number || 'receipt'}.html`
                            ).catch(() => showToast('Download failed', 'error'))
                          }
                        >
                          <Download className="h-4 w-4" />
                        </Button>
                      </>
                    ) : (
                      <Link to={p.target_type === 'SUBSCRIPTION' ? '/subscriptions' : '/orders'}>
                        <Button variant="outline" className="min-h-[48px] px-3 text-xs">
                          View Status
                        </Button>
                      </Link>
                    )}
                  </div>
                </Card>
              );
            })}
          </div>
        )}
      </div>

      <DigitalReceiptModal payment={activeReceipt} onClose={() => setActiveReceipt(null)} />
    </PublicLayout>
  );
}
