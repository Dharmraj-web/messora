import { useEffect, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import {
  Banknote,
  CheckCircle2,
  Maximize2,
  QrCode,
  RefreshCw,
  Smartphone,
  X,
  XCircle,
} from 'lucide-react';
import { useToast } from '../../context/ToastContext';
import { usePageVisible } from '../../hooks/usePageVisible';
import { ApiError, apiRequest, resolveAssetUrl } from '../../lib/api';
import { CARD_LIFT_SPRING, CopyPill, SHEET_SPRING, TACTILE_SPRING } from '../../lib/motion';
import { PaymentItem } from '../../types';
import { AlertBanner, Badge, Button, Card, Input, Modal, statusBadgeTone, Textarea, useOnlineStatus } from '../ui/Primitives';

interface PaymentCheckoutModalProps {
  open: boolean;
  onClose: () => void;
  targetType: 'SUBSCRIPTION' | 'INDIVIDUAL_MEAL';
  targetId: string;
  title: string;
  amountInr: number;
  onSuccess: (mode: 'ONLINE' | 'CASH' | 'UPI_DIRECT' | 'RAZORPAY_UPI') => void;
}

interface InitiateUpiOrCashResponse {
  payment_id: string;
  messora_txn_ref: string;
  payment_method: 'CASH' | 'UPI_DIRECT';
  amount_paise: number;
  amount: number;
  amount_inr: number;
  mess_id: string;
  mess_name: string;
  upi_qr_url?: string | null;
  upi_id?: string | null;
  mess_upi_id?: string | null;
  status: PaymentItem['status'];
  message?: string;
  payment: PaymentItem;
}

export function PaymentCheckoutModal({
  open,
  onClose,
  targetType,
  targetId,
  title,
  amountInr,
  onSuccess,
}: PaymentCheckoutModalProps) {
  const { showToast } = useToast();
  const online = useOnlineStatus();
  const visible = usePageVisible();

  const [selectedMethod, setSelectedMethod] = useState<'UPI_DIRECT' | 'CASH'>('UPI_DIRECT');
  const [step, setStep] = useState<'CHOOSE' | 'UPI_QR_STEP' | 'PENDING_APPROVAL'>('CHOOSE');
  const [initData, setInitData] = useState<InitiateUpiOrCashResponse | null>(null);
  const [livePayment, setLivePayment] = useState<PaymentItem | null>(null);
  const [transactionId, setTransactionId] = useState('');
  const [studentNote, setStudentNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [qrFullscreen, setQrFullscreen] = useState(false);
  const [submitBurst, setSubmitBurst] = useState(false);

  const resetState = () => {
    setSelectedMethod('UPI_DIRECT');
    setStep('CHOOSE');
    setInitData(null);
    setLivePayment(null);
    setTransactionId('');
    setStudentNote('');
    setBusy(false);
    setRefreshing(false);
    setErrorMsg(null);
    setQrFullscreen(false);
    setSubmitBurst(false);
  };

  const handleClose = () => {
    resetState();
    onClose();
  };

  const refreshStatus = async (silent = false) => {
    const pid = livePayment?.id || initData?.payment_id;
    if (!pid || !online) return;
    if (!silent) setRefreshing(true);
    try {
      const updated = await apiRequest<PaymentItem>(`/payments/${pid}`);
      setLivePayment(updated);
      if (updated.status === 'APPROVED' || updated.status === 'VERIFIED') {
        if (!silent) {
          showToast('Payment approved! Your Messora pass is now active.', 'success');
        }
        onSuccess(updated.method);
      }
    } catch {
      // Ignore transient polling failures
    } finally {
      if (!silent) setRefreshing(false);
    }
  };

  useEffect(() => {
    if (!open || step !== 'PENDING_APPROVAL' || !online || !visible) return;
    const pid = livePayment?.id || initData?.payment_id;
    if (!pid) return;
    if (livePayment?.status === 'APPROVED' || livePayment?.status === 'VERIFIED') return;
    const timer = window.setInterval(() => {
      void refreshStatus(true);
    }, 45_000);
    return () => window.clearInterval(timer);
  }, [open, step, online, visible, livePayment?.id, livePayment?.status, initData?.payment_id]);

  const initiatePayment = async (method: 'UPI_DIRECT' | 'CASH') => {
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await apiRequest<InitiateUpiOrCashResponse>('/payments/initiate', {
        method: 'POST',
        body: JSON.stringify({
          target_type: targetType,
          target_id: targetId,
          payment_method: method,
        }),
      });
      setInitData(res);
      setLivePayment(res.payment);
      if (method === 'CASH') {
        setStep('PENDING_APPROVAL');
        onSuccess('CASH');
        showToast(res.message || 'Cash payment request sent to mess counter.', 'success');
      } else {
        setStep('UPI_QR_STEP');
      }
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : 'Could not initiate payment';
      setErrorMsg(msg);
      showToast(msg, 'error');
    } finally {
      setBusy(false);
    }
  };

  const submitTransaction = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!initData) return;

    const cleanedTxn = transactionId.replace(/\s+/g, '').toUpperCase();
    if (!cleanedTxn || cleanedTxn.length < 6) {
      setErrorMsg('Please enter the Transaction ID before clicking Done.');
      return;
    }

    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await apiRequest<{
        submitted: boolean;
        payment_id: string;
        utr_number: string;
        student_note?: string | null;
        owner_message: string;
        status: PaymentItem['status'];
        message: string;
        payment: PaymentItem;
      }>(`/payments/${initData.payment_id}/submit-utr`, {
        method: 'POST',
        body: JSON.stringify({
          utr_number: cleanedTxn,
          note: studentNote.trim() || null,
        }),
      });
      setLivePayment(res.payment);
      setSubmitBurst(true);
      window.setTimeout(() => setSubmitBurst(false), 1800);
      setStep('PENDING_APPROVAL');
      onSuccess('UPI_DIRECT');
      showToast(res.message, 'success');
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : 'Could not submit payment reference';
      setErrorMsg(msg);
      showToast(msg, 'error');
    } finally {
      setBusy(false);
    }
  };

  const upiId = initData?.upi_id || initData?.mess_upi_id || '';
  const qrSrc = resolveAssetUrl(initData?.upi_qr_url);
  const currentStatus = livePayment?.status || initData?.status || 'PENDING_OWNER_APPROVAL';
  const isApproved = currentStatus === 'APPROVED' || currentStatus === 'VERIFIED';
  const isRejected = currentStatus === 'REJECTED';
  const cleanedTxnPreview = transactionId.replace(/\s+/g, '');

  return (
    <Modal open={open} onClose={handleClose} title="Complete Mess Payment" maxWidth="max-w-xl">
      <div className="mb-4 rounded-2xl border border-[#1B523F]/15 bg-[#FAFBF9] p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <p className="text-xs font-bold uppercase tracking-wide text-gray-500">Locked Payable Summary</p>
            <p className="mt-0.5 font-extrabold text-[#0F3D2E]">{title}</p>
          </div>
          <div className="text-right">
            <p className="text-xs font-semibold text-gray-500">Amount Payable</p>
            <p className="text-2xl font-extrabold text-[#0F3D2E] tabular-nums">
              ₹{(initData?.amount_inr ?? amountInr).toFixed(2)}
            </p>
          </div>
        </div>
      </div>

      {errorMsg && (
        <AlertBanner tone="error" onDismiss={() => setErrorMsg(null)} className="mb-4">
          {errorMsg}
        </AlertBanner>
      )}

      <AnimatePresence mode="wait">
      {step === 'CHOOSE' && (
        <motion.div
          key="choose-step"
          initial={{ opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -8 }}
          transition={TACTILE_SPRING}
          className="space-y-4"
        >
          <div className="grid gap-3">
            <motion.button
              type="button"
              whileTap={{ scale: 0.985 }}
              transition={TACTILE_SPRING}
              onClick={() => {
                setSelectedMethod('UPI_DIRECT');
                setErrorMsg(null);
              }}
              className={`flex min-h-[76px] w-full items-center gap-3.5 rounded-2xl border-2 p-4 text-left transition ${
                selectedMethod === 'UPI_DIRECT'
                  ? 'border-[#16A34A] bg-emerald-50/70'
                  : 'border-gray-200 bg-white hover:border-gray-300'
              }`}
            >
              <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-[#0F3D2E] text-white">
                <QrCode className="h-5 w-5" />
              </div>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <p className="font-extrabold text-gray-900">UPI</p>
                  <Badge tone="emerald">Scan Mess QR</Badge>
                </div>
                <p className="text-xs text-gray-600">
                  Scan the mess owner&apos;s UPI QR code, pay ₹{amountInr.toFixed(0)}, and submit your Transaction ID.
                </p>
              </div>
            </motion.button>

            <motion.button
              type="button"
              whileTap={{ scale: 0.985 }}
              transition={TACTILE_SPRING}
              onClick={() => {
                setSelectedMethod('CASH');
                setErrorMsg(null);
              }}
              className={`flex min-h-[76px] w-full items-center gap-3.5 rounded-2xl border-2 p-4 text-left transition ${
                selectedMethod === 'CASH'
                  ? 'border-[#16A34A] bg-emerald-50/70'
                  : 'border-gray-200 bg-white hover:border-gray-300'
              }`}
            >
              <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-amber-100 text-amber-800">
                <Banknote className="h-5 w-5" />
              </div>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <p className="font-extrabold text-gray-900">Cash (Pay at Mess Counter)</p>
                  <Badge tone="amber">1-Tap Owner Approval</Badge>
                </div>
                <p className="text-xs text-gray-600">
                  Pay cash at the counter. Your pass activates as soon as the mess owner approves it.
                </p>
              </div>
            </motion.button>
          </div>

          <Button
            className="w-full min-h-[48px]"
            disabled={busy || !online}
            onClick={() => initiatePayment(selectedMethod)}
          >
            {busy
              ? 'Preparing Checkout...'
              : selectedMethod === 'UPI_DIRECT'
                ? `Pay ₹${amountInr.toFixed(0)} via UPI`
                : `Confirm Cash Request (₹${amountInr.toFixed(0)})`}
          </Button>
        </motion.div>
      )}

      {step === 'UPI_QR_STEP' && initData && (
        <motion.div
          key="upi-qr-step"
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -8 }}
          transition={TACTILE_SPRING}
          className="space-y-4"
        >
          {/* Step 1: Scan Mess Owner's Uploaded QR Code */}
          <Card className="space-y-4 border-slate-200 bg-white p-4 sm:p-5">
            <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 pb-3">
              <div className="space-y-1.5">
                <p className="text-xs font-semibold uppercase tracking-wide text-[#0F3D2E]">
                  Step 1 — Scan {initData.mess_name}&apos;s QR Code
                </p>
                {upiId && (
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <span className="font-mono font-semibold text-slate-900">{upiId}</span>
                    <CopyPill text={upiId} onCopied={() => showToast('UPI ID copied!', 'info')} />
                  </div>
                )}
              </div>
              <div className="text-right">
                <p className="text-xs font-medium text-slate-600">Pay Exact Amount</p>
                <p className="text-2xl font-bold text-[#0F3D2E] tabular-nums">₹{initData.amount_inr.toFixed(2)}</p>
                <span className="mt-1 inline-block rounded-md bg-slate-100 px-2.5 py-1 font-mono text-xs text-slate-700">
                  Ref: {initData.messora_txn_ref}
                </span>
              </div>
            </div>

            {qrSrc ? (
              <motion.div
                initial={{ scale: 0.94, opacity: 0 }}
                animate={{ scale: 1, opacity: 1 }}
                transition={CARD_LIFT_SPRING}
                className="flex flex-col items-center rounded-2xl border border-emerald-900/15 bg-white p-4 text-center"
              >
                <div className="relative rounded-xl bg-white p-3">
                  {/* Pulsing scanner focus brackets kept strictly outside QR pixels */}
                  {(['tl', 'tr', 'bl', 'br'] as const).map((corner) => (
                    <motion.span
                      key={corner}
                      aria-hidden="true"
                      animate={visible ? { opacity: [0.45, 1, 0.45], scale: [1, 1.05, 1] } : undefined}
                      transition={{ duration: 2.2, repeat: Infinity, ease: 'easeInOut' }}
                      className={`pointer-events-none absolute h-4 w-4 border-[#15803D] ${
                        corner === 'tl'
                          ? 'left-0 top-0 rounded-tl-md border-l-2 border-t-2'
                          : corner === 'tr'
                            ? 'right-0 top-0 rounded-tr-md border-r-2 border-t-2'
                            : corner === 'bl'
                              ? 'bottom-0 left-0 rounded-bl-md border-b-2 border-l-2'
                              : 'bottom-0 right-0 rounded-br-md border-b-2 border-r-2'
                      }`}
                    />
                  ))}
                  <img
                    src={qrSrc}
                    alt={`${initData.mess_name} UPI QR Code`}
                    className="h-64 w-64 sm:h-72 sm:w-72 object-contain"
                    style={{ imageRendering: 'crisp-edges' }}
                  />
                </div>
                <p className="mt-2 text-xs font-semibold text-[#0F3D2E]">
                  Scan with GPay, PhonePe, Paytm or any UPI app to pay {initData.mess_name}
                </p>
                <Button
                  type="button"
                  variant="outline"
                  className="mt-3 min-h-[48px] w-full sm:w-auto"
                  onClick={() => setQrFullscreen(true)}
                >
                  <Maximize2 className="h-4 w-4 text-[#15803D]" />
                  <span>Fullscreen QR</span>
                </Button>
              </motion.div>
            ) : (
              <div className="rounded-xl border border-amber-300/60 bg-amber-50 p-3 text-xs font-semibold text-amber-950">
                {initData.mess_name} has not uploaded a QR code image yet.{' '}
                {upiId
                  ? `You can pay to their UPI ID (${upiId}) or switch to Cash.`
                  : 'Please ask the mess owner to upload their QR or pay via Cash.'}
              </div>
            )}
          </Card>

          {/* Step 2: Mandatory Transaction ID & Optional Note */}
          <form onSubmit={submitTransaction} className="space-y-3 rounded-2xl border border-emerald-200 bg-emerald-50/50 p-4">
            <p className="text-xs font-bold uppercase tracking-wide text-[#0F3D2E]">
              Step 2 — Enter Transaction ID &amp; Optional Note
            </p>
            <Input
              label="Transaction ID (Mandatory)"
              required
              maxLength={64}
              value={transactionId}
              onChange={(e) => {
                setTransactionId(e.target.value.toUpperCase());
                if (errorMsg) setErrorMsg(null);
              }}
              placeholder="e.g., 436192837465 or T241229..."
              className="font-mono uppercase tracking-wider"
            />
            <Textarea
              label="Note (Optional)"
              rows={2}
              maxLength={300}
              value={studentNote}
              onChange={(e) => setStudentNote(e.target.value)}
              placeholder="Add an optional note (e.g., room number or message)"
            />
            <div className="flex flex-wrap gap-2.5 pt-1">
              <Button
                type="button"
                variant="outline"
                className="min-h-[48px]"
                onClick={() => setStep('CHOOSE')}
                disabled={busy}
              >
                Change Method
              </Button>
              <Button
                type="submit"
                className="min-h-[48px] flex-1"
                disabled={busy || !online || !cleanedTxnPreview}
              >
                {busy ? (
                  <RefreshCw className="h-4 w-4 animate-spin" />
                ) : (
                  <CheckCircle2 className="h-4 w-4" />
                )}
                <span>{busy ? 'Submitting...' : 'Done'}</span>
              </Button>
            </div>
          </form>
        </motion.div>
      )}

      {step === 'PENDING_APPROVAL' && (
        <motion.div
          key="pending-approval"
          initial={{ opacity: 0, scale: 0.96, y: 10 }}
          animate={{ opacity: 1, scale: 1, y: 0 }}
          exit={{ opacity: 0, y: -8 }}
          transition={CARD_LIFT_SPRING}
          className="space-y-4 text-center"
        >
          <div className="relative mx-auto flex h-14 w-14 items-center justify-center">
            {submitBurst && (
              <div aria-hidden="true" className="pointer-events-none absolute inset-0">
                {[0, 45, 90, 135, 180, 225, 270, 315].map((deg, idx) => {
                  const rad = (deg * Math.PI) / 180;
                  return (
                    <motion.span
                      key={deg}
                      initial={{ x: 0, y: 0, scale: 0.3, opacity: 1 }}
                      animate={{
                        x: Math.cos(rad) * 34,
                        y: Math.sin(rad) * 34,
                        scale: [0.4, 1.15, 0.2],
                        opacity: [1, 1, 0],
                      }}
                      transition={{ duration: 0.85, ease: 'easeOut', delay: idx * 0.02 }}
                      className={`absolute left-1/2 top-1/2 h-2 w-2 -translate-x-1/2 -translate-y-1/2 rounded-full ${
                        idx % 2 === 0 ? 'bg-[#15803D]' : 'bg-[#F59E0B]'
                      }`}
                    />
                  );
                })}
              </div>
            )}
            <div
              className={`flex h-12 w-12 items-center justify-center rounded-2xl ${
                isApproved
                  ? 'bg-emerald-100 text-[#15803D]'
                  : isRejected
                    ? 'bg-red-100 text-[#DC2626]'
                    : submitBurst
                      ? 'bg-emerald-100 text-[#15803D]'
                      : 'bg-amber-100 text-amber-700'
              }`}
            >
              {isApproved || submitBurst ? (
                <svg viewBox="0 0 24 24" className="h-6 w-6 fill-none stroke-current" strokeWidth="2.75" strokeLinecap="round" strokeLinejoin="round">
                  <motion.path
                    d="M5 13l4 4L19 7"
                    initial={{ pathLength: 0 }}
                    animate={{ pathLength: 1 }}
                    transition={{ duration: 0.45, ease: 'easeOut' }}
                  />
                </svg>
              ) : isRejected ? (
                <XCircle className="h-6 w-6" />
              ) : livePayment?.method === 'UPI_DIRECT' || initData?.payment_method === 'UPI_DIRECT' ? (
                <Smartphone className="h-6 w-6" />
              ) : (
                <Banknote className="h-6 w-6" />
              )}
            </div>
          </div>

          <div className="flex justify-center">
            <Badge tone={statusBadgeTone(currentStatus)}>{currentStatus.replace(/_/g, ' ')}</Badge>
          </div>

          {isApproved ? (
            <>
              <h3 className="text-lg font-extrabold text-[#0F3D2E]">Payment Approved &amp; Pass Active!</h3>
              <p className="text-sm text-gray-600">
                {initData?.mess_name} confirmed your payment{' '}
                {livePayment?.receipt_number && (
                  <>
                    (Receipt <strong className="tabular-nums">{livePayment.receipt_number}</strong>)
                  </>
                )}
                .
              </p>
            </>
          ) : isRejected ? (
            <>
              <h3 className="text-lg font-extrabold text-red-700">Payment Verification Declined</h3>
              <p className="text-sm text-gray-600">
                {livePayment?.rejection_reason ||
                  'The mess could not verify this payment. Please re-check your Transaction ID or pay cash.'}
              </p>
              <Button variant="outline" className="min-h-[48px] w-full" onClick={() => setStep('CHOOSE')}>
                Try Again / Choose Method
              </Button>
            </>
          ) : (
            <>
              <h3 className="text-lg font-extrabold text-gray-900">
                {livePayment?.method === 'UPI_DIRECT' || initData?.payment_method === 'UPI_DIRECT'
                  ? `Waiting for ${initData?.mess_name || 'Mess'} to Verify Payment`
                  : `Waiting for ${initData?.mess_name || 'Mess'} to Approve Your ₹${(
                      initData?.amount_inr ?? amountInr
                    ).toFixed(0)} Cash Payment`}
              </h3>
              <p className="text-sm text-gray-600">
                {livePayment?.method === 'UPI_DIRECT' || initData?.payment_method === 'UPI_DIRECT'
                  ? 'Your Transaction ID has been sent to the mess owner. Your subscription or Meal Pass activates once approved.'
                  : 'Pay cash at the mess counter. Your subscription or Digital Meal Pass activates immediately upon owner approval.'}
              </p>
              <div className="space-y-1.5 rounded-xl border border-slate-300 bg-slate-50 p-3.5 text-xs text-slate-900">
                {initData?.messora_txn_ref && (
                  <p>
                    Reference: <strong className="font-mono text-[#0F3D2E]">{initData.messora_txn_ref}</strong>
                  </p>
                )}
                {(livePayment?.utr_number || transactionId) && (
                  <p>
                    Transaction ID:{' '}
                    <strong className="font-mono text-[#0F3D2E]">
                      {livePayment?.utr_number || transactionId}
                    </strong>
                  </p>
                )}
                {(livePayment?.student_note || studentNote.trim()) && (
                  <p>
                    Note: <span className="font-medium text-slate-800">{livePayment?.student_note || studentNote.trim()}</span>
                  </p>
                )}
              </div>
              <Button
                variant="outline"
                className="min-h-[48px] w-full"
                onClick={() => void refreshStatus(false)}
                disabled={refreshing || !online}
              >
                <RefreshCw className={`h-4 w-4 ${refreshing ? 'animate-spin' : ''}`} />
                <span>{refreshing ? 'Checking Status...' : 'Refresh Payment Status'}</span>
              </Button>
            </>
          )}

          <Button className="min-h-[48px] w-full" onClick={handleClose}>
            Done
          </Button>
        </motion.div>
      )}
      </AnimatePresence>

      <AnimatePresence>
        {qrFullscreen && qrSrc && initData && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 z-[70] flex flex-col items-center justify-center bg-[#0F3D2E] p-6 text-white"
          >
            <motion.div
              initial={{ scale: 0.92, opacity: 0, y: 12 }}
              animate={{ scale: 1, opacity: 1, y: 0 }}
              exit={{ scale: 0.92, opacity: 0, y: 12 }}
              transition={SHEET_SPRING}
              className="flex flex-col items-center"
            >
              <div className="mb-5 text-center">
                <p className="text-xs font-bold uppercase tracking-wider text-emerald-300">{initData.mess_name}</p>
                <p className="mt-1 text-3xl font-extrabold tabular-nums">₹{initData.amount_inr.toFixed(2)}</p>
                {upiId && <p className="mt-1 font-mono text-xs text-emerald-100">{upiId}</p>}
              </div>
              <div className="rounded-3xl bg-white p-5 sm:p-6 shadow-2xl">
                <img
                  src={qrSrc}
                  alt={`${initData.mess_name} Fullscreen UPI QR Code`}
                  className="h-72 w-72 sm:h-96 sm:w-96 object-contain"
                  style={{ imageRendering: 'crisp-edges' }}
                />
              </div>
              <p className="mt-4 text-center text-xs text-emerald-100">
                Scan with any UPI app, then close this view and enter your Transaction ID below.
              </p>
              <Button
                type="button"
                variant="outline"
                className="mt-5 min-h-[48px] min-w-[180px] border-white bg-white text-[#0F3D2E] hover:bg-emerald-50"
                onClick={() => setQrFullscreen(false)}
              >
                <X className="h-4 w-4" />
                <span>Close</span>
              </Button>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </Modal>
  );
}
