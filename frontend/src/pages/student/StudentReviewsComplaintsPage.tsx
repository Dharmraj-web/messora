import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertCircle, CheckCircle2, MessageSquareWarning, Star } from 'lucide-react';
import { PublicLayout } from '../../components/layout/Layouts';
import {
  Badge,
  Button,
  Card,
  EmptyState,
  Input,
  Modal,
  Select,
  Skeleton,
  statusBadgeTone,
  Tabs,
  Textarea,
} from '../../components/ui/Primitives';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { ApiError, apiRequest } from '../../lib/api';
import { ComplaintItem, MarketplaceMessCard, ReviewItem } from '../../types';

export function StudentReviewsComplaintsPage({ defaultTab = 'COMPLAINTS' }: { defaultTab?: 'REVIEWS' | 'COMPLAINTS' }) {
  const { user } = useAuth();
  const { showToast } = useToast();
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<'REVIEWS' | 'COMPLAINTS'>(defaultTab);

  const [compModalOpen, setCompModalOpen] = useState(false);
  const [compForm, setCompForm] = useState({ mess_id: '', subject: '', description: '' });

  const [editReview, setEditReview] = useState<ReviewItem | null>(null);
  const [revForm, setRevForm] = useState({
    overall_rating: 5,
    food_quality: 5,
    cleanliness: 5,
    service: 5,
    value_for_money: 5,
    comment: '',
    suggestions: '',
    update_explanation: '',
  });

  const { data: messes } = useQuery({
    queryKey: ['public-messes-select'],
    queryFn: () => apiRequest<MarketplaceMessCard[]>('/marketplace/messes', { skipAuth: true }),
  });

  const { data: reviews, isLoading: revLoading } = useQuery({
    queryKey: ['student-reviews'],
    queryFn: () => apiRequest<ReviewItem[]>('/student/reviews'),
    enabled: user?.role === 'STUDENT',
  });

  const { data: complaints, isLoading: compLoading } = useQuery({
    queryKey: ['student-complaints'],
    queryFn: () => apiRequest<ComplaintItem[]>('/student/complaints'),
    enabled: user?.role === 'STUDENT',
  });

  const submitComplaint = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await apiRequest('/student/complaints', {
        method: 'POST',
        body: JSON.stringify(compForm),
      });
      showToast('Complaint submitted directly to the Mess Owner.', 'success');
      setCompModalOpen(false);
      setCompForm({ mess_id: '', subject: '', description: '' });
      queryClient.invalidateQueries({ queryKey: ['student-complaints'] });
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Submission failed', 'error');
    }
  };

  const closeComplaint = async (id: string) => {
    try {
      await apiRequest(`/student/complaints/${id}/close`, { method: 'PATCH' });
      showToast('Complaint marked CLOSED.', 'success');
      queryClient.invalidateQueries({ queryKey: ['student-complaints'] });
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Failed to close complaint', 'error');
    }
  };

  const openEditReview = (r: ReviewItem) => {
    setEditReview(r);
    setRevForm({
      overall_rating: r.overall_rating,
      food_quality: r.food_quality,
      cleanliness: r.cleanliness,
      service: r.service,
      value_for_money: r.value_for_money,
      comment: r.comment,
      suggestions: r.suggestions || '',
      update_explanation: '',
    });
  };

  const submitReviewUpdate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editReview) return;
    try {
      await apiRequest(`/student/messes/${editReview.mess_id}/reviews`, {
        method: 'PUT',
        body: JSON.stringify(revForm),
      });
      showToast('Verified review updated & rating history recorded!', 'success');
      setEditReview(null);
      queryClient.invalidateQueries({ queryKey: ['student-reviews'] });
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Update failed', 'error');
    }
  };

  return (
    <PublicLayout>
      <div className="mx-auto max-w-5xl px-4 py-6 sm:px-6 sm:py-8">
        <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-extrabold text-[#0F3D2E]">Verified Reviews &amp; Direct Support</h1>
            <p className="text-sm text-gray-500">
              Manage your verified dining reviews and two-party complaints directly with mess owners.
            </p>
          </div>
          {user?.role === 'STUDENT' && (
            <Button onClick={() => setCompModalOpen(true)}>
              <MessageSquareWarning className="h-4 w-4" />
              <span>Raise Complaint</span>
            </Button>
          )}
        </div>

        <Tabs
          value={tab}
          onChange={setTab}
          tabs={[
            { value: 'COMPLAINTS', label: 'My Complaints', count: complaints?.length || 0 },
            { value: 'REVIEWS', label: 'My Verified Reviews', count: reviews?.length || 0 },
          ]}
        />

        <div className="mt-6">
          {!user ? (
            <EmptyState
              title="Sign in to manage reviews & complaints"
              description="Only logged-in students can view complaints or write verified reviews."
              action={
                <Link to="/login">
                  <Button>Sign In</Button>
                </Link>
              }
            />
          ) : tab === 'COMPLAINTS' ? (
            compLoading ? (
              <Skeleton className="h-48" />
            ) : !complaints || complaints.length === 0 ? (
              <EmptyState
                icon={<CheckCircle2 className="h-6 w-6" />}
                title="No complaints submitted"
                description="Need help with meal quality or timing? Raise a two-party complaint directly to the mess owner."
                action={<Button onClick={() => setCompModalOpen(true)}>Submit a Complaint</Button>}
              />
            ) : (
              <div className="space-y-4">
                {complaints.map((c) => (
                  <Card key={c.id} className="space-y-3 p-5">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div>
                        <Badge tone={statusBadgeTone(c.status)}>{c.status}</Badge>
                        <h3 className="mt-1.5 text-lg font-bold text-gray-900">{c.subject}</h3>
                        <p className="text-xs text-gray-500">
                          {c.mess_name} • {new Date(c.created_at).toLocaleString()}
                        </p>
                      </div>
                      {c.status === 'RESOLVED' && (
                        <Button
                          variant="outline"
                          className="min-h-[38px] text-xs"
                          onClick={() => closeComplaint(c.id)}
                        >
                          Mark Closed
                        </Button>
                      )}
                    </div>
                    <p className="text-sm text-gray-700">{c.description}</p>
                    {c.owner_response && (
                      <div className="rounded-xl border border-emerald-200 bg-emerald-50/50 p-3.5 text-sm">
                        <p className="text-xs font-bold uppercase text-[#0F3D2E]">Mess Owner Response</p>
                        <p className="mt-1 text-gray-800">{c.owner_response}</p>
                      </div>
                    )}
                  </Card>
                ))}
              </div>
            )
          ) : revLoading ? (
            <Skeleton className="h-48" />
          ) : !reviews || reviews.length === 0 ? (
            <EmptyState
              icon={<Star className="h-6 w-6" />}
              title="No verified reviews yet"
              description="Once you have at least one SERVED meal pass at a mess, you can rate it from the Mess Profile page."
              action={
                <Link to="/passes">
                  <Button>View Meal History</Button>
                </Link>
              }
            />
          ) : (
            <div className="space-y-4">
              {reviews.map((r) => (
                <Card key={r.id} className="space-y-3 p-5">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <div className="flex items-center gap-2">
                        <Badge tone="emerald">Verified Diner</Badge>
                        {r.is_edited && <Badge tone="amber">Edited ({r.rating_history.length})</Badge>}
                      </div>
                      <h3 className="mt-1.5 text-lg font-extrabold text-gray-900">
                        {r.mess_name} • {r.overall_rating} ★
                      </h3>
                    </div>
                    <Button variant="outline" className="min-h-[38px] text-xs" onClick={() => openEditReview(r)}>
                      Update Rating
                    </Button>
                  </div>
                  <p className="text-sm text-gray-700">{r.comment}</p>
                  {r.owner_reply && (
                    <div className="rounded-xl border border-gray-200 bg-[#FAFBF9] p-3 text-xs text-gray-700">
                      <strong>Owner Reply:</strong> {r.owner_reply}
                    </div>
                  )}
                </Card>
              ))}
            </div>
          )}
        </div>
      </div>

      <Modal open={compModalOpen} onClose={() => setCompModalOpen(false)} title="Submit Two-Party Complaint">
        <form onSubmit={submitComplaint} className="space-y-4">
          <div className="flex items-start gap-2 rounded-xl bg-amber-50 p-3 text-xs text-amber-900">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>Complaints go directly to the Mess Owner and authorized complaint staff.</span>
          </div>
          <Select
            label="Select Mess"
            required
            value={compForm.mess_id}
            onChange={(e) => setCompForm({ ...compForm, mess_id: e.target.value })}
          >
            <option value="">Choose a mess...</option>
            {(messes || []).map((m) => (
              <option key={m.id} value={m.id}>
                {m.name} ({m.area})
              </option>
            ))}
          </Select>
          <Input
            label="Subject"
            required
            value={compForm.subject}
            onChange={(e) => setCompForm({ ...compForm, subject: e.target.value })}
            placeholder="e.g., Delay in Lunch service"
          />
          <Textarea
            label="Description"
            required
            rows={3}
            value={compForm.description}
            onChange={(e) => setCompForm({ ...compForm, description: e.target.value })}
            placeholder="Explain what happened clearly (min 10 characters)..."
          />
          <Button type="submit" className="w-full">
            Send Complaint to Mess Owner
          </Button>
        </form>
      </Modal>

      <Modal open={Boolean(editReview)} onClose={() => setEditReview(null)} title={`Update Rating — ${editReview?.mess_name || ''}`}>
        <form onSubmit={submitReviewUpdate} className="space-y-3.5">
          <div className="grid grid-cols-2 gap-3">
            {(
              [
                ['overall_rating', 'Overall (1-5)'],
                ['food_quality', 'Food Quality (1-5)'],
                ['cleanliness', 'Cleanliness (1-5)'],
                ['service', 'Service (1-5)'],
                ['value_for_money', 'Value for Money (1-5)'],
              ] as const
            ).map(([key, label]) => (
              <Input
                key={key}
                label={label}
                type="number"
                min={1}
                max={5}
                step={key === 'overall_rating' ? '0.1' : '1'}
                required
                value={revForm[key]}
                onChange={(e) => setRevForm({ ...revForm, [key]: Number(e.target.value) })}
              />
            ))}
          </div>
          <Textarea
            label="Review Comment"
            required
            rows={2}
            value={revForm.comment}
            onChange={(e) => setRevForm({ ...revForm, comment: e.target.value })}
          />
          <Textarea
            label="Required Explanation for Rating Change (min 15 chars)"
            required
            rows={2}
            value={revForm.update_explanation}
            onChange={(e) => setRevForm({ ...revForm, update_explanation: e.target.value })}
            placeholder="Why did your rating change? Preserved transparently in rating history."
          />
          <Button type="submit" className="w-full">
            Save Rating Update
          </Button>
        </form>
      </Modal>
    </PublicLayout>
  );
}
