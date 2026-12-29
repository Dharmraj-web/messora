import React, { useState } from 'react';
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router-dom';
import { ArrowRight, Lock, ShieldCheck } from 'lucide-react';
import { PublicLayout } from '../../components/layout/Layouts';
import { EmailOtpVerification } from '../../components/ui/EmailOtpVerification';
import { Button, Card, Input, MessoraLogo, Modal, Tabs, useOnlineStatus } from '../../components/ui/Primitives';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { ApiError, apiRequest } from '../../lib/api';
import { AuthResponse } from '../../types';

export function LoginPage({ initialMode = 'LOGIN' }: { initialMode?: 'LOGIN' | 'STUDENT_SIGNUP' }) {
  const [mode, setMode] = useState<'LOGIN' | 'STUDENT_SIGNUP' | 'SUPER_ADMIN'>(initialMode);
  const [identifier, setIdentifier] = useState('');
  const [password, setPassword] = useState('');
  const [signup, setSignup] = useState({
    full_name: '',
    mobile_number: '',
    email: '',
    password: '',
    city: 'Shirpur',
    college_name: '',
  });
  const [emailToken, setEmailToken] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  // Forgot Password (Non-Admin Roles Only)
  const [forgotOpen, setForgotOpen] = useState(false);
  const [resetEmail, setResetEmail] = useState('');
  const [resetToken, setResetToken] = useState<string | null>(null);
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [resetBusy, setResetBusy] = useState(false);

  const { user, loading, setSession } = useAuth();
  const { showToast } = useToast();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const rawNext = searchParams.get('next');
  const nextPath = rawNext && rawNext.startsWith('/') && !rawNext.startsWith('//') ? rawNext : '';
  const online = useOnlineStatus();

  const homePathForRole = (role: string) => {
    if (role === 'SUPER_ADMIN') return '/admin/dashboard';
    if (role === 'MESS_OWNER') return '/owner/dashboard';
    if (role === 'MESS_EMPLOYEE') return '/employee/dashboard';
    return nextPath || '/explore';
  };

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#FAFBF9]">
        <div className="flex flex-col items-center gap-3">
          <div className="h-9 w-9 animate-spin rounded-full border-3 border-emerald-200 border-t-[#15803D]" />
          <p className="text-sm font-semibold text-[#0F3D2E]">Restoring Messora session...</p>
        </div>
      </div>
    );
  }

  if (user) {
    return <Navigate to={homePathForRole(user.role)} replace />;
  }

  const routeByRole = (authRes: AuthResponse) => {
    setSession(authRes);
    navigate(homePathForRole(authRes.user.role), { replace: true });
  };

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    try {
      const authRes = await apiRequest<AuthResponse>('/auth/login', {
        method: 'POST',
        skipAuth: true,
        body: JSON.stringify({ identifier, password }),
      });
      showToast(`Signed in as ${authRes.user.full_name}`, 'success');
      routeByRole(authRes);
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Login failed', 'error');
    } finally {
      setSubmitting(false);
    }
  };

  const handleStudentSignup = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!emailToken) {
      showToast('Please verify your email address with OTP before creating your account.', 'error');
      return;
    }
    setSubmitting(true);
    try {
      const authRes = await apiRequest<AuthResponse>('/auth/register', {
        method: 'POST',
        skipAuth: true,
        body: JSON.stringify({
          full_name: signup.full_name,
          mobile_number: signup.mobile_number,
          email: signup.email,
          email_verification_token: emailToken,
          password: signup.password,
          city: signup.city,
          college_name: signup.college_name || undefined,
        }),
      });
      showToast('Student account created! Welcome to Messora.', 'success');
      routeByRole(authRes);
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Signup failed', 'error');
    } finally {
      setSubmitting(false);
    }
  };

  const handleResetConfirm = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!resetToken) {
      showToast('Please verify your registered email with the 6-digit OTP first.', 'error');
      return;
    }
    if (newPassword.length < 6) {
      showToast('New password must be at least 6 characters.', 'error');
      return;
    }
    if (newPassword !== confirmPassword) {
      showToast('Passwords do not match.', 'error');
      return;
    }
    setResetBusy(true);
    try {
      await apiRequest<{ message: string }>('/auth/password-reset/confirm', {
        method: 'POST',
        skipAuth: true,
        body: JSON.stringify({
          email: resetEmail,
          email_verification_token: resetToken,
          new_password: newPassword,
        }),
      });
      showToast('Password updated! Sign in with your new password.', 'success');
      setForgotOpen(false);
      setResetEmail('');
      setResetToken(null);
      setNewPassword('');
      setConfirmPassword('');
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Could not reset password', 'error');
    } finally {
      setResetBusy(false);
    }
  };

  return (
    <PublicLayout>
      <div className="mx-auto grid max-w-5xl gap-8 px-4 py-10 sm:px-6 lg:grid-cols-12">
        <div className="space-y-5 lg:col-span-5">
          <MessoraLogo variant="full" surface="light" size="md" />
          <h1 className="text-3xl font-extrabold tracking-tight text-[#0F3D2E]">
            Sign in to Messora
          </h1>
          <p className="text-sm leading-relaxed text-gray-600">
            Stay signed in seamlessly across reloads until you log out. Students, Mess Owners, and Mess Staff sign in
            with Name + Password; Super Admin uses a dedicated restricted portal.
          </p>

          <Card className="flex items-center justify-between gap-3 p-4">
            <div>
              <p className="text-sm font-bold text-gray-900">Own a Mess in Shirpur?</p>
              <p className="text-xs text-gray-500">Complete the 4-step registration wizard.</p>
            </div>
            <Link to="/register-mess">
              <Button variant="secondary" className="shrink-0">
                Register Mess
              </Button>
            </Link>
          </Card>

          <p className="text-center text-xs text-slate-500">
            By continuing, you agree to Messora&apos;s{' '}
            <Link to="/terms" className="font-semibold text-[#15803D] hover:underline">
              Terms
            </Link>
            ,{' '}
            <Link to="/privacy" className="font-semibold text-[#15803D] hover:underline">
              Privacy Policy
            </Link>
            , and{' '}
            <Link to="/refund-policy" className="font-semibold text-[#15803D] hover:underline">
              Refund Policy
            </Link>
            .
          </p>
        </div>

        <div className="lg:col-span-7">
          <Card className="p-6 sm:p-8">
            <div className="mb-6">
              <Tabs
                value={mode}
                onChange={(next) => {
                  setMode(next);
                  if (next === 'SUPER_ADMIN') setForgotOpen(false);
                }}
                tabs={[
                  { value: 'LOGIN', label: 'Sign In' },
                  { value: 'STUDENT_SIGNUP', label: 'Student Registration' },
                  { value: 'SUPER_ADMIN', label: 'Super Admin' },
                ]}
              />
            </div>

            {mode === 'LOGIN' && (
              <form onSubmit={handleLogin} className="space-y-4">
                <div className="space-y-1.5">
                  <Input
                    label="Name"
                    required
                    value={identifier}
                    onChange={(e) => setIdentifier(e.target.value)}
                    placeholder="e.g., Rahul Sharma or you@example.com"
                  />
                  <p className="text-xs text-gray-500">
                    Your full name, or email if another user shares your name (staff can also enter username).
                  </p>
                </div>
                <Input
                  label="Password"
                  type="password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Enter your password"
                />
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs font-medium text-gray-500">
                    Mess Employees: sign in with your name or username.
                  </span>
                  <button
                    type="button"
                    onClick={() => setForgotOpen(true)}
                    className="inline-flex min-h-[48px] items-center px-1 text-xs font-bold text-[#15803D] underline hover:text-[#0F3D2E] sm:min-h-[36px]"
                  >
                    Forgot Password?
                  </button>
                </div>
                <Button type="submit" className="w-full min-h-[48px]" disabled={submitting || !online}>
                  <span>{submitting ? 'Signing In...' : 'Sign In'}</span>
                  <ArrowRight className="h-4 w-4" />
                </Button>
              </form>
            )}

            {mode === 'SUPER_ADMIN' && (
              <form onSubmit={handleLogin} className="space-y-4">
                <div className="flex items-center gap-2 rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs font-semibold text-amber-900">
                  <Lock className="h-4 w-4 shrink-0 text-amber-700" />
                  <span>
                    Restricted Super Admin portal. Full-name login and Email-OTP password reset are disabled for this role.
                  </span>
                </div>
                <Input
                  label="Admin Email or Username"
                  required
                  value={identifier}
                  onChange={(e) => setIdentifier(e.target.value)}
                  placeholder="admin@yourdomain.com"
                />
                <Input
                  label="Password"
                  type="password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Enter Super Admin password"
                />
                <Button type="submit" variant="secondary" className="w-full min-h-[48px]" disabled={submitting || !online}>
                  <span>{submitting ? 'Signing In...' : 'Super Admin Sign In'}</span>
                  <ArrowRight className="h-4 w-4" />
                </Button>
              </form>
            )}

            {mode === 'STUDENT_SIGNUP' && (
              <form onSubmit={handleStudentSignup} className="space-y-4">
                <div className="grid gap-4 sm:grid-cols-2">
                  <Input
                    label="Full Name"
                    required
                    value={signup.full_name}
                    onChange={(e) => setSignup({ ...signup, full_name: e.target.value })}
                    placeholder="e.g., Rahul Sharma"
                  />
                  <Input
                    label="Mobile Number"
                    required
                    value={signup.mobile_number}
                    onChange={(e) => setSignup({ ...signup, mobile_number: e.target.value })}
                    placeholder="10-digit mobile"
                  />
                </div>

                <EmailOtpVerification
                  email={signup.email}
                  onEmailChange={(val) => setSignup({ ...signup, email: val })}
                  purpose="STUDENT_SIGNUP"
                  verificationToken={emailToken}
                  onVerified={(tok, verifiedEmail) => {
                    setEmailToken(tok);
                    setSignup((prev) => ({ ...prev, email: verifiedEmail }));
                  }}
                  onReset={() => setEmailToken(null)}
                  placeholder="student@college.edu"
                />

                <div className="grid gap-4 sm:grid-cols-2">
                  <Input
                    label="City"
                    required
                    value={signup.city}
                    onChange={(e) => setSignup({ ...signup, city: e.target.value })}
                  />
                  <Input
                    label="College / Hostel (Optional)"
                    value={signup.college_name}
                    onChange={(e) => setSignup({ ...signup, college_name: e.target.value })}
                    placeholder="e.g., SVKM NMIMS Shirpur"
                  />
                </div>
                <Input
                  label="Create Password"
                  type="password"
                  required
                  value={signup.password}
                  onChange={(e) => setSignup({ ...signup, password: e.target.value })}
                  placeholder="Minimum 6 characters"
                />
                <div className="flex items-center gap-2 rounded-xl bg-emerald-50 px-3 py-2 text-xs font-medium text-[#0F3D2E]">
                  <ShieldCheck className="h-4 w-4 shrink-0 text-[#16A34A]" />
                  <span>Verified email or OTP mobile automatically links to your mess&apos;s pre-added record!</span>
                </div>
                <Button type="submit" className="w-full min-h-[48px]" disabled={submitting || !online || !emailToken}>
                  {submitting ? 'Creating Account...' : 'Create Student Account'}
                </Button>
              </form>
            )}
          </Card>
        </div>
      </div>

      {/* Forgot Password Modal (Non-Admin Roles Only) */}
      <Modal
        open={forgotOpen && mode !== 'SUPER_ADMIN'}
        onClose={() => setForgotOpen(false)}
        title="Reset Password via Registered Email OTP"
      >
        <form onSubmit={handleResetConfirm} className="space-y-4">
          <p className="text-xs text-gray-600">
            For Students, Mess Owners, and Mess Staff: verify your registered email with a 6-digit OTP (max 2 requests/hour, expires in 5 minutes).
          </p>

          <EmailOtpVerification
            label="Registered Email Address"
            email={resetEmail}
            onEmailChange={setResetEmail}
            purpose="PASSWORD_RESET"
            sendEndpoint="/auth/password-reset/request"
            verificationToken={resetToken}
            onVerified={(tok, verifiedEmail) => {
              setResetToken(tok);
              setResetEmail(verifiedEmail);
            }}
            onReset={() => setResetToken(null)}
            placeholder="you@example.com"
          />

          {resetToken && (
            <div className="space-y-3 border-t border-gray-100 pt-3">
              <Input
                label="New Password"
                type="password"
                required
                minLength={6}
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                placeholder="Minimum 6 characters"
              />
              <Input
                label="Confirm New Password"
                type="password"
                required
                minLength={6}
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                placeholder="Re-enter new password"
              />
            </div>
          )}

          <div className="flex gap-2.5">
            <Button
              type="button"
              variant="outline"
              className="min-h-[48px] flex-1"
              onClick={() => setForgotOpen(false)}
              disabled={resetBusy}
            >
              Cancel
            </Button>
            <Button
              type="submit"
              className="min-h-[48px] flex-1"
              disabled={resetBusy || !online || !resetToken}
            >
              {resetBusy ? 'Updating...' : 'Reset Password'}
            </Button>
          </div>
        </form>
      </Modal>
    </PublicLayout>
  );
}
