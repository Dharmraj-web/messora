import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { CalendarCheck2, CheckCircle2, Download, QrCode, Search, Utensils } from 'lucide-react';
import { OwnerLayout } from '../../components/layout/Layouts';
import {
  Badge,
  Button,
  Card,
  EmptyState,
  Input,
  Select,
  Skeleton,
  StatCard,
  statusBadgeTone,
} from '../../components/ui/Primitives';
import { useAuth } from '../../context/AuthContext';
import { apiRequest, downloadAuthenticatedFile } from '../../lib/api';
import { MealPassItem } from '../../types';

interface AttendanceSummaryResponse {
  date: string;
  present_count: number;
  absent_count: number;
  morning: number;
  afternoon: number;
  evening: number;
  unused_paid_bookings_count: number;
}

interface AttendanceResponse {
  items: MealPassItem[];
  total_matching: number;
  summary: {
    total: number;
    served: number;
    verified_only: number;
    by_slot: Record<string, number>;
  };
}

export function OwnerAttendancePage() {
  const { user } = useAuth();
  const basePrefix = user?.role === 'MESS_EMPLOYEE' ? '/employee' : '/owner';
  const todayStr = new Date().toISOString().slice(0, 10);

  const [mealDate, setMealDate] = useState(todayStr);
  const [slot, setSlot] = useState('ALL');
  const [statusFilter, setStatusFilter] = useState('ALL');
  const [q, setQ] = useState('');

  const qs = new URLSearchParams({
    ...(mealDate ? { meal_date: mealDate } : {}),
    ...(slot !== 'ALL' ? { slot } : {}),
    ...(statusFilter !== 'ALL' ? { status: statusFilter } : {}),
    ...(q.trim() ? { q: q.trim() } : {}),
    limit: '50',
  }).toString();

  const { data, isLoading } = useQuery({
    queryKey: ['owner-attendance', qs],
    queryFn: () => apiRequest<AttendanceResponse>(`/owner/attendance?${qs}`),
  });

  const { data: attSummary } = useQuery({
    queryKey: ['owner-attendance-summary', mealDate],
    queryFn: () => apiRequest<AttendanceSummaryResponse>(`/owner/attendance/summary?meal_date=${mealDate}`),
    enabled: Boolean(mealDate),
  });

  const exportCsv = () => {
    if (!data?.items?.length) return;
    const headers = ['Date', 'Slot', 'Student', 'Mobile', 'Entitlement', 'Plan/Order', 'Status', 'Served At'];
    const lines = data.items.map((item) => [
      item.meal_date,
      item.meal_slot,
      `"${item.student_name.replace(/"/g, '""')}"`,
      item.student_mobile_masked,
      item.entitlement_type,
      `"${item.plan_or_order_label.replace(/"/g, '""')}"`,
      item.status,
      item.served_at || '',
    ]);
    const csv = [headers.join(','), ...lines.map((l) => l.join(','))].join('\n');
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `attendance-${mealDate || 'log'}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <OwnerLayout>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <Badge tone="emerald">Anti-Fraud Digital Attendance</Badge>
            <h1 className="mt-2 text-2xl font-extrabold text-[#0F3D2E] sm:text-3xl">Meal Attendance Log</h1>
            <p className="text-sm text-slate-600">
              Audit verified and served passes by date, slot, and student. Meal serving is strictly locked against duplicate claims.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <Link to={`${basePrefix}/passes`}>
              <Button className="min-h-[48px]">
                <QrCode className="h-4 w-4" />
                <span>Scan / Verify Pass</span>
              </Button>
            </Link>
            <Button variant="outline" className="min-h-[48px]" onClick={exportCsv} disabled={!data?.items?.length}>
              <Download className="h-4 w-4" />
              <span>Attendance CSV</span>
            </Button>
            <Button
              variant="outline"
              className="min-h-[48px]"
              onClick={() => void downloadAuthenticatedFile('/owner/export/monthly-report', 'monthly-menu-report.csv')}
            >
              <Download className="h-4 w-4 text-[#15803D]" />
              <span>Monthly Menu CSV</span>
            </Button>
          </div>
        </div>

        {/* Summary KPIs */}
        {data && (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
            <StatCard
              label="Present Today"
              value={attSummary?.present_count ?? data.summary.served}
              subtext={`Absent / Pending: ${attSummary?.absent_count ?? 0}`}
              icon={<CheckCircle2 className="h-5 w-5" />}
            />
            <StatCard
              label="Morning / Breakfast"
              value={attSummary?.morning ?? (data.summary.by_slot.BREAKFAST || 0)}
              icon={<Utensils className="h-5 w-5" />}
            />
            <StatCard
              label="Afternoon / Lunch"
              value={attSummary?.afternoon ?? (data.summary.by_slot.LUNCH || 0)}
              icon={<Utensils className="h-5 w-5" />}
            />
            <StatCard
              label="Evening / Dinner"
              value={attSummary?.evening ?? (data.summary.by_slot.DINNER || 0)}
              icon={<Utensils className="h-5 w-5" />}
            />
            <StatCard
              label="Unused Paid Bookings"
              value={attSummary?.unused_paid_bookings_count ?? 0}
              subtext="Paid single meals awaiting scan"
              icon={<CalendarCheck2 className="h-5 w-5" />}
              accent="amber"
            />
          </div>
        )}

        {/* Filters */}
        <Card className="grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-4">
          <Input label="Date" type="date" value={mealDate} onChange={(e) => setMealDate(e.target.value)} />
          <Select label="Meal Slot" value={slot} onChange={(e) => setSlot(e.target.value)}>
            <option value="ALL">All Slots</option>
            <option value="BREAKFAST">Breakfast</option>
            <option value="LUNCH">Lunch</option>
            <option value="DINNER">Dinner</option>
          </Select>
          <Select label="Status" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
            <option value="ALL">All Statuses</option>
            <option value="SERVED">Served</option>
            <option value="VERIFIED">Verified (Not Yet Served)</option>
            <option value="RESERVED">Reserved</option>
            <option value="EXPIRED">Expired</option>
          </Select>
          <label className="block space-y-1.5">
            <span className="flex items-center gap-1 text-sm font-semibold text-slate-700">
              <Search className="h-3.5 w-3.5" /> Student / Code
            </span>
            <input
              type="text"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="Name, phone, code..."
              className="min-h-[48px] w-full rounded-xl border border-slate-300 px-3.5 py-2 text-base focus:border-[#15803D] focus:outline-none"
            />
          </label>
        </Card>

        {isLoading ? (
          <Skeleton className="h-64" />
        ) : !data || data.items.length === 0 ? (
          <EmptyState
            icon={<CalendarCheck2 className="h-7 w-7" />}
            title="No attendance records for these filters"
            description="Verified and served digital meal passes will show up automatically here."
          />
        ) : (
          <div className="overflow-x-auto rounded-2xl border border-slate-200 bg-white">
            <table className="w-full min-w-[680px] text-left text-sm">
              <thead className="border-b border-slate-200 bg-[#FAFBF9] text-xs font-extrabold uppercase tracking-wider text-slate-600">
                <tr>
                  <th className="p-4">Student</th>
                  <th className="p-4">Slot</th>
                  <th className="p-4">Entitlement</th>
                  <th className="p-4">Fallback Code</th>
                  <th className="p-4">Status</th>
                  <th className="p-4">Served At</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {data.items.map((row) => (
                  <tr key={row.id} className="hover:bg-slate-50/70">
                    <td className="p-4">
                      <p className="font-bold text-slate-900">{row.student_name}</p>
                      <p className="text-xs text-slate-500">{row.student_mobile_masked}</p>
                    </td>
                    <td className="p-4 font-semibold text-slate-800">{row.meal_slot}</td>
                    <td className="p-4">
                      <Badge tone={row.entitlement_type === 'SUBSCRIPTION' ? 'indigo' : 'saffron'}>
                        {row.entitlement_type === 'SUBSCRIPTION' ? 'Subscription' : 'Single Meal'}
                      </Badge>
                      <p className="mt-1 text-xs text-slate-500">{row.plan_or_order_label}</p>
                    </td>
                    <td className="p-4 font-mono text-xs font-bold text-[#0F3D2E]">{row.fallback_code}</td>
                    <td className="p-4">
                      <Badge tone={statusBadgeTone(row.status)}>{row.status}</Badge>
                    </td>
                    <td className="p-4 text-xs text-slate-600">
                      {row.served_at
                        ? new Date(row.served_at).toLocaleTimeString('en-IN', { timeStyle: 'short' })
                        : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </OwnerLayout>
  );
}
