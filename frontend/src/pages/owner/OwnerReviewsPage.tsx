import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Lock, MessageSquareReply, Star } from 'lucide-react';
import { OwnerLayout } from '../../components/layout/Layouts';
import { Badge, Button, Card, EmptyState, Skeleton, Textarea } from '../../components/ui/Primitives';
import { useToast } from '../../context/ToastContext';
import { ApiError, apiRequest } from '../../lib/api';
import { ReviewAggregates, ReviewItem } from '../../types';

export function OwnerReviewsPage() {
  const { showToast } = useToast();
  const queryClient = useQueryClient();
  const [replyDrafts, setReplyDrafts] = useState<Record<string, string>>({});

  const { data, isLoading } = useQuery({
    queryKey: ['owner-reviews'],
    queryFn: () => apiRequest<{ aggregates: ReviewAggregates; reviews: ReviewItem[] }>('/owner/reviews'),
  });

  const submitReply = async (reviewId: string) => {
    const text = (replyDrafts[reviewId] || '').trim();
    if (!text) return;
    try {
      await apiRequest(`/owner/reviews/${reviewId}/reply`, {
        method: 'POST',
        body: JSON.stringify({ owner_reply: text }),
      });
      showToast('Public reply posted!', 'success');
      setReplyDrafts((p) => ({ ...p, [reviewId]: '' }));
      queryClient.invalidateQueries({ queryKey: ['owner-reviews'] });
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Failed to post reply', 'error');
    }
  };

  return (
    <OwnerLayout>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-extrabold text-[#0F3D2E]">Verified Diner Reviews</h1>
            <p className="text-sm text-gray-500">
              Scores are computed strictly from students with SERVED meal passes and cannot be edited manually.
            </p>
          </div>
          <Badge tone="emerald">
            <Lock className="h-3 w-3" /> Tamper-Proof Ratings
          </Badge>
        </div>

        {isLoading || !data ? (
          <Skeleton className="h-64" />
        ) : (
          <>
            <div className="grid gap-3 sm:grid-cols-5">
              {[
                ['Overall', data.aggregates.overall],
                ['Food Quality', data.aggregates.food_quality],
                ['Cleanliness', data.aggregates.cleanliness],
                ['Service', data.aggregates.service],
                ['Value', data.aggregates.value_for_money],
              ].map(([label, val]) => (
                <Card key={String(label)} className="p-4 text-center">
                  <p className="text-xs font-bold uppercase text-gray-500">{label}</p>
                  <p className="mt-1 flex items-center justify-center gap-1 text-2xl font-extrabold text-[#0F3D2E] tabular-nums">
                    <Star className="h-4 w-4 fill-amber-400 text-amber-400" />
                    {Number(val).toFixed(1)}
                  </p>
                </Card>
              ))}
            </div>

            {data.reviews.length === 0 ? (
              <EmptyState
                icon={<Star className="h-6 w-6" />}
                title="No verified reviews yet"
                description="Reviews appear automatically once diners with SERVED passes submit feedback."
              />
            ) : (
              <div className="space-y-4">
                {data.reviews.map((r) => (
                  <Card key={r.id} className="space-y-3 p-5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="font-bold text-gray-900">{r.student_name}</span>
                          <Badge tone="emerald">Verified Diner</Badge>
                          {r.is_edited && <Badge tone="amber">Edited</Badge>}
                        </div>
                        <p className="text-xs text-gray-500 tabular-nums">
                          Food {r.food_quality}★ • Clean {r.cleanliness}★ • Service {r.service}★ • Value{' '}
                          {r.value_for_money}★
                        </p>
                      </div>
                      <span className="text-xl font-extrabold text-[#0F3D2E] tabular-nums">{r.overall_rating} ★</span>
                    </div>

                    <p className="text-sm text-gray-700">{r.comment}</p>

                    {r.owner_reply ? (
                      <div className="rounded-xl border border-emerald-200 bg-emerald-50/50 p-3 text-xs text-gray-800">
                        <strong>Your Public Reply:</strong> {r.owner_reply}
                      </div>
                    ) : (
                      <div className="space-y-2 border-t border-gray-100 pt-3">
                        <Textarea
                          rows={2}
                          placeholder="Write a polite public reply..."
                          value={replyDrafts[r.id] || ''}
                          onChange={(e) => setReplyDrafts((p) => ({ ...p, [r.id]: e.target.value }))}
                        />
                        <Button
                          variant="secondary"
                          className="min-h-[38px] text-xs"
                          onClick={() => submitReply(r.id)}
                        >
                          <MessageSquareReply className="h-3.5 w-3.5" />
                          <span>Reply Publicly</span>
                        </Button>
                      </div>
                    )}
                  </Card>
                ))}
              </div>
            )}
          </>
        )}
      </div>
    </OwnerLayout>
  );
}
