import React, { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { MessageSquareWarning } from 'lucide-react';
import { OwnerLayout } from '../../components/layout/Layouts';
import {
  Badge,
  Button,
  Card,
  Drawer,
  EmptyState,
  Select,
  Skeleton,
  statusBadgeTone,
  Tabs,
  Textarea,
  useOnlineStatus,
} from '../../components/ui/Primitives';
import { useToast } from '../../context/ToastContext';
import { ApiError, apiRequest } from '../../lib/api';
import { ComplaintItem } from '../../types';

export function OwnerComplaintsPage() {
  const { showToast } = useToast();
  const online = useOnlineStatus();
  const queryClient = useQueryClient();

  const [filter, setFilter] = useState<'ALL' | 'SUBMITTED' | 'UNDER_REVIEW' | 'RESOLVED' | 'CLOSED'>('ALL');
  const [active, setActive] = useState<ComplaintItem | null>(null);
  const [respStatus, setRespStatus] = useState<'UNDER_REVIEW' | 'RESOLVED' | 'CLOSED'>('RESOLVED');
  const [respText, setRespText] = useState('');

  const { data: complaints, isLoading } = useQuery({
    queryKey: ['owner-complaints', filter],
    queryFn: () => apiRequest<ComplaintItem[]>(`/owner/complaints?status_filter=${filter}`),
  });

  const openRespond = (c: ComplaintItem) => {
    setActive(c);
    setRespStatus(c.status === 'SUBMITTED' ? 'RESOLVED' : (c.status as 'UNDER_REVIEW' | 'RESOLVED' | 'CLOSED'));
    setRespText(c.owner_response || '');
  };

  const submitResponse = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!active) return;
    try {
      await apiRequest(`/owner/complaints/${active.id}/respond`, {
        method: 'PATCH',
        body: JSON.stringify({ status: respStatus, owner_response: respText }),
      });
      showToast('Response sent & student notified.', 'success');
      setActive(null);
      queryClient.invalidateQueries({ queryKey: ['owner-complaints'] });
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Failed to respond', 'error');
    }
  };

  return (
    <OwnerLayout>
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-extrabold text-[#0F3D2E]">Student Complaints Inbox</h1>
          <p className="text-sm text-gray-500">
            Two-party resolution between your students and your mess team. Complaints cannot be silently deleted.
          </p>
        </div>

        <Tabs
          value={filter}
          onChange={setFilter}
          tabs={[
            { value: 'ALL', label: 'All' },
            { value: 'SUBMITTED', label: 'Submitted' },
            { value: 'UNDER_REVIEW', label: 'Under Review' },
            { value: 'RESOLVED', label: 'Resolved' },
            { value: 'CLOSED', label: 'Closed' },
          ]}
        />

        {isLoading ? (
          <Skeleton className="h-56" />
        ) : !complaints || complaints.length === 0 ? (
          <EmptyState
            icon={<MessageSquareWarning className="h-6 w-6" />}
            title="No complaints in this view"
            description="Student feedback and complaints submitted to your mess appear here."
          />
        ) : (
          <div className="space-y-3">
            {complaints.map((c) => (
              <Card key={c.id} className="flex flex-wrap items-start justify-between gap-4 p-5">
                <div className="space-y-1">
                  <div className="flex items-center gap-2">
                    <Badge tone={statusBadgeTone(c.status)}>{c.status.replace('_', ' ')}</Badge>
                    <span className="text-xs font-semibold text-gray-500">{c.student_name}</span>
                  </div>
                  <h3 className="text-base font-extrabold text-gray-900">{c.subject}</h3>
                  <p className="text-sm text-gray-600">{c.description}</p>
                  {c.owner_response && (
                    <p className="mt-1 text-xs font-medium text-[#15803D]">Response: {c.owner_response}</p>
                  )}
                </div>
                <Button variant="outline" onClick={() => openRespond(c)} disabled={!online}>
                  Respond
                </Button>
              </Card>
            ))}
          </div>
        )}
      </div>

      <Drawer open={Boolean(active)} onClose={() => setActive(null)} title={active?.subject || 'Respond to Complaint'}>
        {active && (
          <form onSubmit={submitResponse} className="space-y-4">
            <div className="rounded-xl bg-[#FAFBF9] p-4 text-sm">
              <p className="font-bold text-gray-900">From: {active.student_name}</p>
              <p className="mt-1 text-gray-700">{active.description}</p>
            </div>

            <Select
              label="Update Status"
              value={respStatus}
              onChange={(e) => setRespStatus(e.target.value as 'UNDER_REVIEW' | 'RESOLVED' | 'CLOSED')}
            >
              <option value="UNDER_REVIEW">Under Review</option>
              <option value="RESOLVED">Resolved</option>
              <option value="CLOSED">Closed</option>
            </Select>

            <Textarea
              label="Your Response"
              required
              rows={4}
              value={respText}
              onChange={(e) => setRespText(e.target.value)}
              placeholder="Explain the action taken to resolve this issue..."
            />

            <Button type="submit" className="w-full" disabled={!online}>
              Send Response &amp; Notify Student
            </Button>
          </form>
        )}
      </Drawer>
    </OwnerLayout>
  );
}
