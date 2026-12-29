import { Download, Printer, Share2, ShieldCheck } from 'lucide-react';
import { Badge, Button, MessoraLogo, Modal } from '../ui/Primitives';
import { useToast } from '../../context/ToastContext';
import { downloadAuthenticatedFile } from '../../lib/api';
import { PaymentItem } from '../../types';

interface DigitalReceiptModalProps {
  payment: PaymentItem | null;
  onClose: () => void;
}

export function DigitalReceiptModal({ payment, onClose }: DigitalReceiptModalProps) {
  const { showToast } = useToast();

  if (!payment) return null;

  const meta = (payment.receipt_metadata || {}) as Record<string, unknown>;
  const itemName = String(meta.plan_name || meta.order_code || payment.target_type.replace('_', ' '));
  const txnRef = payment.messora_txn_ref || payment.razorpay_payment_id || payment.gateway_payment_id || payment.id;
  const displayDate = new Date(payment.verified_at || payment.created_at).toLocaleString('en-IN', {
    dateStyle: 'medium',
    timeStyle: 'short',
  });

  const handleDownloadHtml = async () => {
    try {
      await downloadAuthenticatedFile(
        `/payments/${payment.id}/receipt?format=html`,
        `${payment.receipt_number || 'messora-receipt'}.html`
      );
      showToast('Digital receipt downloaded', 'success');
    } catch {
      showToast('Could not download receipt right now', 'error');
    }
  };

  const handleShare = async () => {
    const shareText = `Messora Verified Receipt ${payment.receipt_number || ''}\nMess: ${payment.mess_name}\nAmount: ₹${payment.amount_inr.toFixed(2)}\nRef: ${txnRef}\nMethod: ${payment.method}`;
    try {
      if (navigator.share) {
        await navigator.share({
          title: `Messora Receipt ${payment.receipt_number || ''}`,
          text: shareText,
        });
      } else if (navigator.clipboard) {
        await navigator.clipboard.writeText(shareText);
        showToast('Receipt summary copied to clipboard', 'success');
      }
    } catch {
      // user cancelled share dialog
    }
  };

  return (
    <Modal
      open={Boolean(payment)}
      onClose={onClose}
      title={`Digital Receipt — ${payment.receipt_number || 'Verified'}`}
    >
      <div className="space-y-4 text-sm">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 pb-3">
          <MessoraLogo variant="horizontal" surface="light" size="sm" subtitle="Verified Digital Receipt" />
          <div className="text-right">
            <Badge tone="emerald">
              <ShieldCheck className="h-3.5 w-3.5" />
              <span>{payment.status}</span>
            </Badge>
            <p className="mt-1 font-mono text-xs font-bold text-[#0F3D2E]">{payment.receipt_number || '—'}</p>
          </div>
        </div>

        <div className="divide-y divide-slate-200/80 rounded-2xl border border-slate-200 bg-[#FAFBF9] px-4 py-1">
          <div className="flex items-center justify-between gap-3 py-2.5">
            <span className="text-slate-600">Mess Name</span>
            <strong className="text-right text-slate-900">{payment.mess_name}</strong>
          </div>
          <div className="flex items-center justify-between gap-3 py-2.5">
            <span className="text-slate-600">Student Name</span>
            <strong className="text-right text-slate-900">
              {payment.student_name || String(meta.student_name || 'Student')}
            </strong>
          </div>
          <div className="flex items-center justify-between gap-3 py-2.5">
            <span className="text-slate-600">Item / Plan</span>
            <strong className="text-right text-slate-900">{itemName}</strong>
          </div>
          <div className="flex items-center justify-between gap-3 py-2.5">
            <span className="text-slate-600">Amount Paid</span>
            <strong className="text-base font-extrabold text-[#0F3D2E] tabular-nums">
              ₹{payment.amount_inr.toFixed(2)}
            </strong>
          </div>
          <div className="flex items-center justify-between gap-3 py-2.5">
            <span className="text-slate-600">Payment Method</span>
            <strong className="text-slate-900">{payment.method.replace('_', ' ')}</strong>
          </div>
          <div className="flex items-center justify-between gap-3 py-2.5">
            <span className="text-slate-600">Txn / Order Ref</span>
            <strong className="break-all text-right font-mono text-xs text-slate-900">{txnRef}</strong>
          </div>
          {payment.utr_number && (
            <div className="flex items-center justify-between gap-3 py-2.5">
              <span className="text-slate-600">UTR / UPI Ref</span>
              <strong className="font-mono text-xs text-slate-900">{payment.utr_number}</strong>
            </div>
          )}
          <div className="flex items-center justify-between gap-3 py-2.5">
            <span className="text-slate-600">Verified On</span>
            <strong className="text-right text-xs text-slate-900">{displayDate}</strong>
          </div>
          {payment.student_note && (
            <div className="flex items-start justify-between gap-3 py-2.5">
              <span className="text-slate-600">Note</span>
              <span className="max-w-[260px] text-right text-xs font-medium text-slate-800">{payment.student_note}</span>
            </div>
          )}
        </div>

        <div className="rounded-xl border border-emerald-300 bg-emerald-50 p-3 text-xs font-semibold text-[#0F3D2E]">
          {String(meta.confirmation_label || 'Payment verified in Messora ledger')}
        </div>

        <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
          <Button variant="outline" className="min-h-[48px]" onClick={() => window.print()}>
            <Printer className="h-4 w-4" />
            <span>Print</span>
          </Button>
          <Button variant="outline" className="min-h-[48px]" onClick={handleDownloadHtml}>
            <Download className="h-4 w-4" />
            <span>Download</span>
          </Button>
          <Button variant="primary" className="min-h-[48px]" onClick={handleShare}>
            <Share2 className="h-4 w-4" />
            <span>Share</span>
          </Button>
        </div>
      </div>
    </Modal>
  );
}
