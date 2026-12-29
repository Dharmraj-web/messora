import React, { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { KeyRound, ShieldAlert, UserPlus } from 'lucide-react';
import { OwnerLayout } from '../../components/layout/Layouts';
import {
  Badge,
  Button,
  Card,
  Input,
  Modal,
  Skeleton,
  Toggle,
  useOnlineStatus,
} from '../../components/ui/Primitives';
import { useToast } from '../../context/ToastContext';
import { ApiError, apiRequest } from '../../lib/api';
import { AuditLog, EmployeePermissionKey, MessEmployeeOut } from '../../types';

const PERMISSIONS: { key: EmployeePermissionKey; label: string }[] = [
  { key: 'MANAGE_MEAL_PASSES', label: 'Meal Passes & QR Scan (scan_qr / manage_attendance)' },
  { key: 'MANAGE_STUDENTS', label: 'Students Directory (view_students)' },
  { key: 'MANAGE_MENU', label: 'Dynamic Daily Menus (manage_menus)' },
  { key: 'MANAGE_PAYMENTS', label: 'Payments & Cash/UPI' },
  { key: 'VIEW_REPORTS', label: 'Reports & Bookings (view_bookings)' },
  { key: 'MANAGE_COMPLAINTS', label: 'Complaints' },
];

export function OwnerEmployeesPage() {
  const { showToast } = useToast();
  const online = useOnlineStatus();
  const queryClient = useQueryClient();

  const { data: employees, isLoading } = useQuery({
    queryKey: ['owner-employees'],
    queryFn: () => apiRequest<MessEmployeeOut[]>('/owner/employees'),
  });

  const { data: auditLogs } = useQuery({
    queryKey: ['owner-employee-audit'],
    queryFn: () => apiRequest<AuditLog[]>('/owner/employees/audit-logs'),
  });

  const [createOpen, setCreateOpen] = useState(false);
  const [form, setForm] = useState({
    full_name: '',
    mobile_number: '',
    email: '',
    username: '',
    password: '',
    permissions: ['MANAGE_MENU', 'MANAGE_MEAL_PASSES'] as EmployeePermissionKey[],
  });

  const [resetTarget, setResetTarget] = useState<MessEmployeeOut | null>(null);
  const [newPassword, setNewPassword] = useState('');

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['owner-employees'] });
    queryClient.invalidateQueries({ queryKey: ['owner-employee-audit'] });
  };

  const createEmployee = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await apiRequest('/owner/employees', {
        method: 'POST',
        body: JSON.stringify({
          ...form,
          email: form.email || undefined,
        }),
      });
      showToast('Employee account created!', 'success');
      setCreateOpen(false);
      setForm({
        full_name: '',
        mobile_number: '',
        email: '',
        username: '',
        password: '',
        permissions: ['MANAGE_MENU'],
      });
      invalidate();
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Failed to create employee', 'error');
    }
  };

  const togglePerm = async (emp: MessEmployeeOut, perm: EmployeePermissionKey) => {
    const has = emp.permissions.includes(perm);
    const next = has ? emp.permissions.filter((p) => p !== perm) : [...emp.permissions, perm];
    try {
      await apiRequest(`/owner/employees/${emp.id}/permissions`, {
        method: 'PATCH',
        body: JSON.stringify({ permissions: next }),
      });
      showToast(`Permissions updated for ${emp.full_name} (enforced immediately).`, 'success');
      invalidate();
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Failed to update permission', 'error');
    }
  };

  const toggleActive = async (emp: MessEmployeeOut) => {
    try {
      await apiRequest(`/owner/employees/${emp.id}/status`, {
        method: 'PATCH',
        body: JSON.stringify({ is_active: !emp.is_active }),
      });
      showToast(
        !emp.is_active
          ? `${emp.full_name} reactivated.`
          : `${emp.full_name} deactivated & sessions immediately revoked.`,
        'success'
      );
      invalidate();
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Status update failed', 'error');
    }
  };

  const submitResetPassword = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!resetTarget) return;
    try {
      await apiRequest(`/owner/employees/${resetTarget.id}/reset-password`, {
        method: 'POST',
        body: JSON.stringify({ new_password: newPassword }),
      });
      showToast(`Password reset & all active sessions revoked for ${resetTarget.full_name}.`, 'success');
      setResetTarget(null);
      setNewPassword('');
      invalidate();
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Password reset failed', 'error');
    }
  };

  return (
    <OwnerLayout>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-extrabold text-[#0F3D2E]">Employee Accounts &amp; RBAC</h1>
            <p className="text-sm text-gray-500">
              Staff accounts are optional. Permission changes and deactivations take effect on the very next API request.
            </p>
          </div>
          <Button onClick={() => setCreateOpen(true)} disabled={!online}>
            <UserPlus className="h-4 w-4" />
            <span>Add Employee</span>
          </Button>
        </div>

        {isLoading ? (
          <Skeleton className="h-56" />
        ) : (
          <div className="space-y-4">
            {(employees || []).map((emp) => (
              <Card key={emp.id} className="space-y-4 p-5">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <h3 className="text-lg font-bold text-gray-900">{emp.full_name}</h3>
                      <Badge tone={emp.is_active ? 'emerald' : 'crimson'}>
                        {emp.is_active ? 'Active' : 'Deactivated'}
                      </Badge>
                    </div>
                    <p className="text-xs font-medium text-gray-500">
                      Username: <span className="font-bold text-gray-800">@{emp.username}</span> • Mobile:{' '}
                      <span className="tabular-nums">{emp.mobile_number}</span>
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <Button
                      variant="outline"
                      className="min-h-[38px] px-3 py-1.5 text-xs"
                      onClick={() => setResetTarget(emp)}
                    >
                      <KeyRound className="h-3.5 w-3.5" />
                      <span>Reset Password</span>
                    </Button>
                    <Toggle checked={emp.is_active} onChange={() => toggleActive(emp)} label="Account Active" />
                  </div>
                </div>

                <div className="grid gap-2 rounded-2xl border border-gray-200 bg-[#FAFBF9] p-3.5 sm:grid-cols-2 lg:grid-cols-3">
                  {PERMISSIONS.map((perm) => (
                    <div
                      key={perm.key}
                      className="flex items-center justify-between rounded-xl bg-white px-3 py-2 shadow-2xs"
                    >
                      <span className="text-xs font-bold text-gray-800">{perm.label}</span>
                      <Toggle
                        checked={emp.permissions.includes(perm.key)}
                        onChange={() => togglePerm(emp, perm.key)}
                        disabled={!online}
                      />
                    </div>
                  ))}
                </div>
              </Card>
            ))}
          </div>
        )}

        {/* Staff Activity Audit Log */}
        <Card className="p-5">
          <h2 className="mb-3 flex items-center gap-2 text-base font-extrabold text-gray-900">
            <ShieldAlert className="h-4.5 w-4.5 text-[#16A34A]" />
            <span>Mess Audit Log</span>
          </h2>
          <div className="divide-y divide-gray-100 text-sm">
            {(auditLogs || []).slice(0, 12).map((l) => (
              <div key={l.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                <div>
                  <p className="font-semibold text-gray-900">{l.summary}</p>
                  <p className="text-xs text-gray-500">
                    {l.actor_name} ({l.actor_role}) • {l.action}
                  </p>
                </div>
                <span className="text-xs text-gray-400 tabular-nums">{new Date(l.created_at).toLocaleString()}</span>
              </div>
            ))}
          </div>
        </Card>
      </div>

      {/* Add Employee Modal */}
      <Modal open={createOpen} onClose={() => setCreateOpen(false)} title="Create Staff Account">
        <form onSubmit={createEmployee} className="space-y-3.5">
          <Input
            label="Full Name"
            required
            value={form.full_name}
            onChange={(e) => setForm({ ...form, full_name: e.target.value })}
          />
          <div className="grid grid-cols-2 gap-3">
            <Input
              label="Mobile Number"
              required
              value={form.mobile_number}
              onChange={(e) => setForm({ ...form, mobile_number: e.target.value })}
            />
            <Input
              label="Username"
              required
              value={form.username}
              onChange={(e) => setForm({ ...form, username: e.target.value })}
              placeholder="e.g., cash_counter"
            />
          </div>
          <Input
            label="Password"
            type="password"
            required
            value={form.password}
            onChange={(e) => setForm({ ...form, password: e.target.value })}
          />
          <div>
            <span className="mb-1.5 block text-xs font-bold uppercase text-gray-600">Permissions</span>
            <div className="grid grid-cols-2 gap-2">
              {PERMISSIONS.map((p) => (
                <label key={p.key} className="flex items-center gap-2 text-xs font-semibold text-gray-700">
                  <input
                    type="checkbox"
                    checked={form.permissions.includes(p.key)}
                    onChange={() =>
                      setForm((prev) => ({
                        ...prev,
                        permissions: prev.permissions.includes(p.key)
                          ? prev.permissions.filter((x) => x !== p.key)
                          : [...prev.permissions, p.key],
                      }))
                    }
                    className="h-4 w-4 accent-[#16A34A]"
                  />
                  <span>{p.label}</span>
                </label>
              ))}
            </div>
          </div>
          <Button type="submit" className="w-full">
            Create Employee
          </Button>
        </form>
      </Modal>

      {/* Reset Password Modal */}
      <Modal
        open={Boolean(resetTarget)}
        onClose={() => setResetTarget(null)}
        title={`Reset Password — ${resetTarget?.full_name || ''}`}
      >
        <form onSubmit={submitResetPassword} className="space-y-4">
          <p className="text-xs text-gray-600">
            Resetting the password increments <code>token_version</code> and immediately invalidates all active tokens
            and refresh cookies.
          </p>
          <Input
            label="New Password"
            type="password"
            required
            value={newPassword}
            onChange={(e) => setNewPassword(e.target.value)}
            placeholder="Minimum 6 characters"
          />
          <Button type="submit" className="w-full">
            Reset Password &amp; Revoke Sessions
          </Button>
        </form>
      </Modal>
    </OwnerLayout>
  );
}
