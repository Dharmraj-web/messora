import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { BellRing, FileText, Ticket, User, Wallet } from 'lucide-react';
import { PublicLayout } from '../../components/layout/Layouts';
import { RoleNotificationsSection } from '../../components/notifications/NotificationCards';
import { Badge, Button, Card, Skeleton, Toggle } from '../../components/ui/Primitives';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { ApiError, apiRequest } from '../../lib/api';
import { NotificationPreferences } from '../../types';

export function StudentProfilePage() {
  const { user, logout } = useAuth();
  const { showToast } = useToast();
  const queryClient = useQueryClient();

  const { data: prefs, isLoading } = useQuery({
    queryKey: ['notification-preferences'],
    queryFn: () => apiRequest<NotificationPreferences>('/notifications/preferences'),
  });

  const [form, setForm] = useState<NotificationPreferences>({
    in_app_enabled: true,
    push_enabled: true,
    email_enabled: true,
    expiry_reminders_enabled: true,
  });
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (prefs) setForm(prefs);
  }, [prefs]);

  const savePrefs = async (next: NotificationPreferences) => {
    setForm(next);
    setSaving(true);
    try {
      await apiRequest('/notifications/preferences', {
        method: 'PUT',
        body: JSON.stringify(next),
      });
      queryClient.invalidateQueries({ queryKey: ['notification-preferences'] });
      showToast('Notification preferences updated', 'success');
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Could not update preferences', 'error');
    } finally {
      setSaving(false);
    }
  };

  return (
    <PublicLayout>
      <div className="mx-auto max-w-5xl space-y-6 px-4 py-8 sm:px-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <Badge tone="emerald">Student Account</Badge>
            <h1 className="mt-2 text-2xl font-extrabold text-[#0F3D2E] sm:text-3xl">
              {user?.full_name || 'Student Profile'}
            </h1>
            <p className="text-sm text-slate-600">
              Manage your Messora alert channels, expiry reminders, and quick student shortcuts.
            </p>
          </div>
          <Button variant="outline" className="min-h-[48px]" onClick={() => void logout()}>
            Log Out
          </Button>
        </div>

        {/* Account Summary + Quick Links */}
        <div className="grid gap-6 md:grid-cols-2">
          <Card className="space-y-3 p-5 sm:p-6">
            <h2 className="flex items-center gap-2 text-base font-extrabold text-[#0F3D2E]">
              <User className="h-4.5 w-4.5 text-[#15803D]" />
              <span>Account Identity</span>
            </h2>
            <div className="divide-y divide-slate-200 text-sm">
              <div className="flex justify-between py-2">
                <span className="text-slate-600">Full Name</span>
                <strong className="text-slate-900">{user?.full_name}</strong>
              </div>
              <div className="flex justify-between py-2">
                <span className="text-slate-600">Email</span>
                <strong className="text-slate-900">{user?.email || 'Not provided'}</strong>
              </div>
              <div className="flex justify-between py-2">
                <span className="text-slate-600">Mobile</span>
                <strong className="text-slate-900">{user?.mobile_number || 'Not provided'}</strong>
              </div>
              <div className="flex justify-between py-2">
                <span className="text-slate-600">City / Campus</span>
                <strong className="text-slate-900">
                  {user?.city || 'Shirpur'}{user?.college_name ? ` • ${user.college_name}` : ''}
                </strong>
              </div>
            </div>
            <div className="grid grid-cols-3 gap-2 pt-2">
              <Link to="/passes">
                <Button variant="outline" className="min-h-[48px] w-full px-3 text-xs">
                  <Ticket className="h-4 w-4" />
                  <span>Passes</span>
                </Button>
              </Link>
              <Link to="/budget">
                <Button variant="outline" className="min-h-[48px] w-full px-3 text-xs">
                  <Wallet className="h-4 w-4" />
                  <span>Budget</span>
                </Button>
              </Link>
              <Link to="/receipts">
                <Button variant="outline" className="min-h-[48px] w-full px-3 text-xs">
                  <FileText className="h-4 w-4" />
                  <span>Receipts</span>
                </Button>
              </Link>
            </div>
          </Card>

          <Card className="space-y-4 p-5 sm:p-6">
            <h2 className="flex items-center gap-2 text-base font-extrabold text-[#0F3D2E]">
              <BellRing className="h-4.5 w-4.5 text-[#15803D]" />
              <span>Expiry Reminders (7d, 3d, 1d, Expiry Day)</span>
            </h2>
            {isLoading ? (
              <Skeleton className="h-40" />
            ) : (
              <div className="space-y-4">
                <Toggle
                  label="Subscription Expiry Reminders (7d, 3d, 1d, 0d)"
                  checked={form.expiry_reminders_enabled}
                  disabled={saving}
                  onChange={(v) => void savePrefs({ ...form, expiry_reminders_enabled: v })}
                />
                <Toggle
                  label="In-App Notification Bell"
                  checked={form.in_app_enabled}
                  disabled={saving}
                  onChange={(v) => void savePrefs({ ...form, in_app_enabled: v })}
                />
                <Toggle
                  label="Email Reminder Delivery"
                  checked={form.email_enabled}
                  disabled={saving}
                  onChange={(v) => void savePrefs({ ...form, email_enabled: v })}
                />
                <Toggle
                  label="Browser / PWA Push Notifications"
                  checked={form.push_enabled}
                  disabled={saving}
                  onChange={(v) => void savePrefs({ ...form, push_enabled: v })}
                />
              </div>
            )}
          </Card>
        </div>

        <RoleNotificationsSection title="Your Messora Notifications" />
      </div>
    </PublicLayout>
  );
}
