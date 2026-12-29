import { useQuery } from '@tanstack/react-query';
import { ShieldCheck } from 'lucide-react';
import { AdminLayout } from '../../components/layout/Layouts';
import { Badge, Card, Skeleton } from '../../components/ui/Primitives';
import { apiRequest } from '../../lib/api';
import { AuditLog } from '../../types';

export function AdminAuditLogsPage() {
  const { data: logs, isLoading } = useQuery({
    queryKey: ['admin-audit-logs'],
    queryFn: () => apiRequest<AuditLog[]>('/admin/audit-logs?limit=100'),
  });

  return (
    <AdminLayout>
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-extrabold text-[#0F3D2E]">Platform Audit Logs</h1>
          <p className="text-sm text-gray-500">
            Immutable operational history across mess approvals, hybrid profile edits, policies, and orders.
          </p>
        </div>

        {isLoading ? (
          <Skeleton className="h-64" />
        ) : (
          <Card className="divide-y divide-gray-100 p-5">
            {(logs || []).map((l) => (
              <div key={l.id} className="flex flex-wrap items-start justify-between gap-2 py-3 text-sm">
                <div>
                  <div className="flex items-center gap-2">
                    <Badge tone="emerald">{l.action}</Badge>
                    <span className="text-xs font-semibold text-gray-500">{l.entity_type}</span>
                  </div>
                  <p className="mt-1 font-semibold text-gray-900">{l.summary}</p>
                  <p className="text-xs text-gray-500">
                    Actor: {l.actor_name} ({l.actor_role})
                  </p>
                </div>
                <span className="text-xs text-gray-400 tabular-nums">{new Date(l.created_at).toLocaleString()}</span>
              </div>
            ))}
          </Card>
        )}
      </div>
    </AdminLayout>
  );
}

export function AdminSettingsPage() {
  return (
    <AdminLayout>
      <Card className="space-y-3 p-6">
        <div className="flex items-center gap-2 text-lg font-extrabold text-[#0F3D2E]">
          <ShieldCheck className="h-5 w-5 text-[#16A34A]" />
          <span>Messora Governance &amp; Integrity Rules</span>
        </div>
        <ul className="space-y-2 text-sm text-gray-700">
          <li>• Rating Integrity: Neither Mess Owners nor Super Admins can manually edit verified ratings.</li>
          <li>• Complaint Boundary: Student complaints route strictly Student → Mess Owner (no admin escalation).</li>
          <li>• Non-Retroactive Policies: Checkout snapshots freeze policy versions permanently.</li>
        </ul>
      </Card>
    </AdminLayout>
  );
}
