import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Building2, CheckCircle2, ClipboardCheck, Search, Users } from 'lucide-react';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { AdminLayout } from '../../components/layout/Layouts';
import { RoleNotificationsSection } from '../../components/notifications/NotificationCards';
import { Badge, Button, Card, Skeleton, StatCard, statusBadgeTone } from '../../components/ui/Primitives';
import { useToast } from '../../context/ToastContext';
import { ApiError, apiRequest } from '../../lib/api';
import { MessAdminOut } from '../../types';

interface AdminOverviewResponse {
  kpis: {
    total_messes: number;
    total_students: number;
    active_messes: number;
    pending_approvals: number;
    pending_change_requests: number;
  };
  recent_registrations: MessAdminOut[];
  growth_series: { label: string; messes: number; students: number }[];
}

export function AdminDashboardPage() {
  const [search, setSearch] = useState('');
  const { showToast } = useToast();
  const queryClient = useQueryClient();

  const { data, isLoading } = useQuery({
    queryKey: ['admin-overview'],
    queryFn: () => apiRequest<AdminOverviewResponse>('/admin/overview'),
  });

  const quickApprove = async (mess: MessAdminOut) => {
    try {
      await apiRequest(`/admin/messes/${mess.id}/approve`, {
        method: 'POST',
        body: JSON.stringify({ note: 'Approved from dashboard quick queue' }),
      });
      showToast(`${mess.name} approved & listed on marketplace!`, 'success');
      queryClient.invalidateQueries({ queryKey: ['admin-overview'] });
      queryClient.invalidateQueries({ queryKey: ['admin-overview-badge'] });
      queryClient.invalidateQueries({ queryKey: ['admin-messes'] });
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Approval failed', 'error');
    }
  };

  const filteredRecent = (data?.recent_registrations || []).filter((m) =>
    search.trim()
      ? `${m.name} ${m.area} ${m.city}`.toLowerCase().includes(search.trim().toLowerCase())
      : true
  );

  return (
    <AdminLayout>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl font-extrabold text-[#0F3D2E] sm:text-3xl">Super Admin Console</h1>
            <p className="text-sm text-gray-500">Platform approvals, change requests &amp; compliance monitoring.</p>
          </div>

          <div className="flex w-full items-center gap-2 rounded-xl border border-gray-200 bg-white px-3.5 sm:w-80">
            <Search className="h-4 w-4 text-gray-400" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search recent messes..."
              className="min-h-[44px] w-full bg-transparent text-sm focus:outline-none"
            />
          </div>
        </div>

        {isLoading || !data ? (
          <Skeleton className="h-64" />
        ) : (
          <>
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <StatCard
                label="Total Messes"
                value={data.kpis.total_messes}
                icon={<Building2 className="h-5 w-5" />}
              />
              <StatCard
                label="Total Students"
                value={data.kpis.total_students}
                icon={<Users className="h-5 w-5" />}
                accent="indigo"
              />
              <StatCard
                label="Active Messes"
                value={data.kpis.active_messes}
                subtext="Approved & currently open"
                icon={<CheckCircle2 className="h-5 w-5" />}
              />
              <StatCard
                label="Pending Approvals"
                value={data.kpis.pending_approvals}
                subtext={`${data.kpis.pending_change_requests} change requests`}
                icon={<ClipboardCheck className="h-5 w-5" />}
                accent="amber"
              />
            </div>

            <div className="grid gap-6 lg:grid-cols-12">
              {/* Recent Registrations Queue */}
              <Card className="p-5 lg:col-span-7">
                <div className="mb-4 flex items-center justify-between">
                  <h2 className="text-base font-extrabold text-gray-900">Recent Registrations</h2>
                  <Link to="/admin/approvals" className="text-xs font-bold text-[#15803D] hover:underline">
                    Open Queue →
                  </Link>
                </div>
                <div className="divide-y divide-gray-100">
                  {filteredRecent.map((m) => (
                    <div key={m.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="font-bold text-gray-900">{m.name}</span>
                          <Badge tone={statusBadgeTone(m.status)}>{m.status}</Badge>
                        </div>
                        <p className="text-xs text-gray-500">
                          {m.area}, {m.city} • Owner: {m.owner_name}
                        </p>
                      </div>
                      <div className="flex items-center gap-2">
                        <Link to={`/admin/approvals?mess=${m.id}`}>
                          <Button variant="outline" className="min-h-[36px] px-3 py-1 text-xs">
                            View
                          </Button>
                        </Link>
                        {m.status === 'PENDING' && (
                          <Button
                            className="min-h-[36px] px-3 py-1 text-xs"
                            onClick={() => quickApprove(m)}
                          >
                            Approve
                          </Button>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              </Card>

              {/* Platform Growth Chart */}
              <Card className="p-5 lg:col-span-5">
                <h2 className="mb-4 text-base font-extrabold text-gray-900">Platform Growth</h2>
                <div className="h-64 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={data.growth_series}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#E5E7EB" />
                      <XAxis dataKey="label" tick={{ fontSize: 12 }} />
                      <YAxis allowDecimals={false} tick={{ fontSize: 12 }} />
                      <Tooltip />
                      <Bar dataKey="messes" name="Messes" fill="#16A34A" radius={[6, 6, 0, 0]} />
                      <Bar dataKey="students" name="Students" fill="#0F3D2E" radius={[6, 6, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </Card>
            </div>

            <RoleNotificationsSection />
          </>
        )}
      </div>
    </AdminLayout>
  );
}
