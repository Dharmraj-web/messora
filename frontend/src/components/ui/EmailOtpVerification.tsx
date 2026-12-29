import { useEffect, useState } from 'react';
import { CheckCircle2, Mail, RefreshCw, ShieldCheck } from 'lucide-react';
import { ApiError, apiRequest } from '../../lib/api';
import { Badge, Button, Input, useOnlineStatus } from './Primitives';

interface EmailOtpVerificationProps {
  email: string;
  onEmailChange: (next: string) => void;
  purpose: 'STUDENT_SIGNUP' | 'OWNER_REGISTER' | 'EMAIL_VERIFY' | 'PASSWORD_RESET';
  verificationToken: string | null;
  onVerified: (token: string, verifiedEmail: string) => void;
  onReset: () => void;
  sendEndpoint?: string;
  label?: string;
  placeholder?: string;
}

export function EmailOtpVerification({
  email,
  onEmailChange,
  purpose,
  verificationToken,
  onVerified,
  onReset,
  sendEndpoint = '/auth/email-otp/send',
  label = 'Email Address',
  placeholder = 'you@example.com',
}: EmailOtpVerificationProps) {
  const online = useOnlineStatus();
  const [otpSent, setOtpSent] = useState(false);
  const [otp, setOtp] = useState('');
  const [sending, setSending] = useState(false);
  const [verifying, setVerifying] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [expirySec, setExpirySec] = useState(0);
  const [cooldownSec, setCooldownSec] = useState(0);
  const [remainingThisHour, setRemainingThisHour] = useState<number | null>(null);

  const isVerified = Boolean(verificationToken);

  useEffect(() => {
    if (expirySec <= 0 && cooldownSec <= 0) return;
    const timer = window.setInterval(() => {
      setExpirySec((s) => (s > 0 ? s - 1 : 0));
      setCooldownSec((s) => (s > 0 ? s - 1 : 0));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [expirySec, cooldownSec]);

  const sendOtp = async () => {
    const cleanEmail = email.trim().toLowerCase();
    if (!cleanEmail || !cleanEmail.includes('@')) {
      setErrorMsg('Please enter a valid email address first.');
      return;
    }
    setSending(true);
    setErrorMsg(null);
    try {
      const payloadBody =
        sendEndpoint === '/auth/password-reset/request'
          ? { email: cleanEmail }
          : { email: cleanEmail, purpose };
      const res = await apiRequest<{
        sent: boolean;
        expires_in_seconds: number;
        cooldown_seconds: number;
        remaining_this_hour: number;
      }>(sendEndpoint, {
        method: 'POST',
        skipAuth: true,
        body: JSON.stringify(payloadBody),
      });
      onEmailChange(cleanEmail);
      setOtpSent(true);
      setOtp('');
      setExpirySec(res.expires_in_seconds || 300);
      setCooldownSec(res.cooldown_seconds || 60);
      setRemainingThisHour(res.remaining_this_hour);
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Failed to send verification OTP.');
    } finally {
      setSending(false);
    }
  };

  const verifyOtp = async () => {
    const cleanEmail = email.trim().toLowerCase();
    const cleanOtp = otp.trim();
    if (!/^\d{6}$/.test(cleanOtp)) {
      setErrorMsg('Enter the 6-digit numeric OTP sent to your email.');
      return;
    }
    setVerifying(true);
    setErrorMsg(null);
    try {
      const res = await apiRequest<{
        verified: boolean;
        email: string;
        purpose: string;
        email_verification_token: string;
      }>('/auth/email-otp/verify', {
        method: 'POST',
        skipAuth: purpose !== 'EMAIL_VERIFY',
        body: JSON.stringify({ email: cleanEmail, otp: cleanOtp, purpose }),
      });
      onVerified(res.email_verification_token, res.email);
      setOtpSent(false);
      setErrorMsg(null);
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Could not verify OTP.');
    } finally {
      setVerifying(false);
    }
  };

  const handleReset = () => {
    setOtpSent(false);
    setOtp('');
    setExpirySec(0);
    setCooldownSec(0);
    setErrorMsg(null);
    onReset();
  };

  const mm = String(Math.floor(expirySec / 60)).padStart(2, '0');
  const ss = String(expirySec % 60).padStart(2, '0');

  return (
    <div className="space-y-2.5">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
        <div className="flex-1">
          <Input
            label={label}
            type="email"
            required
            readOnly={isVerified}
            className={isVerified ? 'border-emerald-300 bg-emerald-50/50 text-[#0F3D2E] font-semibold' : ''}
            value={email}
            onChange={(e) => {
              onEmailChange(e.target.value);
              if (errorMsg) setErrorMsg(null);
            }}
            placeholder={placeholder}
          />
        </div>
        {isVerified ? (
          <div className="flex items-center gap-2 pb-1">
            <Badge tone="emerald" className="min-h-[40px] px-3 py-1.5 text-xs">
              <CheckCircle2 className="h-4 w-4" />
              <span>Email Verified</span>
            </Badge>
            <button
              type="button"
              onClick={handleReset}
              className="text-xs font-semibold text-gray-500 underline hover:text-gray-800"
            >
              Change email
            </button>
          </div>
        ) : (
          <Button
            type="button"
            variant="outline"
            onClick={sendOtp}
            disabled={sending || !online || !email.trim() || (otpSent && cooldownSec > 0)}
            className="shrink-0 sm:min-w-[140px]"
          >
            <Mail className="h-4 w-4 text-[#15803D]" />
            <span>
              {sending
                ? 'Sending...'
                : otpSent && cooldownSec > 0
                  ? `Resend (${cooldownSec}s)`
                  : otpSent
                    ? 'Resend OTP'
                    : 'Verify Email'}
            </span>
          </Button>
        )}
      </div>

      {otpSent && !isVerified && (
        <div className="space-y-2.5 rounded-xl border border-emerald-200 bg-[#FAFBF9] p-3.5">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="flex items-center gap-1.5 font-semibold text-[#0F3D2E]">
              <ShieldCheck className="h-4 w-4 text-[#16A34A]" />
              Enter 6-digit OTP sent to {email.trim().toLowerCase()}
            </span>
            <span className="font-bold text-amber-700 tabular-nums">
              {expirySec > 0 ? `Expires in ${mm}:${ss}` : 'OTP expired'}
            </span>
          </div>

          <div className="flex flex-col gap-2 sm:flex-row">
            <input
              type="text"
              inputMode="numeric"
              maxLength={6}
              autoComplete="one-time-code"
              value={otp}
              onChange={(e) => setOtp(e.target.value.replace(/\D/g, '').slice(0, 6))}
              placeholder="6-digit code"
              className="min-h-[46px] flex-1 rounded-xl border border-gray-300 bg-white px-3.5 py-2 text-base font-bold tracking-[0.3em] text-[#0F3D2E] tabular-nums focus:border-[#16A34A] focus:outline-none focus:ring-2 focus:ring-[#16A34A]/20"
            />
            <Button
              type="button"
              onClick={verifyOtp}
              disabled={verifying || !online || otp.length !== 6 || expirySec === 0}
              className="shrink-0 sm:min-w-[120px]"
            >
              {verifying ? 'Verifying...' : 'Verify'}
            </Button>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-medium text-gray-500">
            <span>Max 2 OTPs per hour{remainingThisHour !== null ? ` • ${remainingThisHour} left this hour` : ''}</span>
            <button
              type="button"
              onClick={sendOtp}
              disabled={sending || cooldownSec > 0 || !online}
              className="inline-flex items-center gap-1 font-bold text-[#15803D] disabled:text-gray-400"
            >
              <RefreshCw className="h-3 w-3" />
              <span>{cooldownSec > 0 ? `Resend in ${cooldownSec}s` : 'Resend OTP'}</span>
            </button>
          </div>
        </div>
      )}

      {errorMsg && (
        <p className="rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-xs font-semibold text-[#DC2626]">
          {errorMsg}
        </p>
      )}
    </div>
  );
}
