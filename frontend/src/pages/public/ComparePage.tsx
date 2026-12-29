import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { motion } from 'framer-motion';
import { ArrowRight, GitCompare, MapPin, Plus, ShieldCheck, Star, Trash2 } from 'lucide-react';
import { PublicLayout } from '../../components/layout/Layouts';
import { Badge, Button, Card, EmptyState, Select, Skeleton } from '../../components/ui/Primitives';
import { apiRequest, resolveAssetUrl } from '../../lib/api';
import { getCompareIds, MAX_COMPARE_MESSES, setCompareIds, toggleCompareId } from '../../lib/compare';
import { AnimatedCounter, CARD_LIFT_SPRING, TACTILE_SPRING } from '../../lib/motion';
import { MarketplaceMessCard, MessCompareItem } from '../../types';

export function ComparePage() {
  const [selectedIds, setSelectedIds] = useState<string[]>(() => getCompareIds());
  const [addCandidate, setAddCandidate] = useState('');

  useEffect(() => {
    const onSync = () => setSelectedIds(getCompareIds());
    window.addEventListener('messora-compare-change', onSync);
    return () => window.removeEventListener('messora-compare-change', onSync);
  }, []);

  const { data: allMesses } = useQuery({
    queryKey: ['public-messes-compare-options'],
    queryFn: () => apiRequest<MarketplaceMessCard[]>('/marketplace/messes?limit=50'),
  });

  const { data: compared, isLoading } = useQuery({
    queryKey: ['mess-compare', selectedIds.join(',')],
    queryFn: () => apiRequest<MessCompareItem[]>(`/marketplace/compare?ids=${encodeURIComponent(selectedIds.join(','))}`),
    enabled: selectedIds.length > 0,
  });

  const handleAdd = () => {
    if (!addCandidate) return;
    if (selectedIds.length >= MAX_COMPARE_MESSES) return;
    const next = setCompareIds([...selectedIds, addCandidate]);
    setSelectedIds(next);
    setAddCandidate('');
  };

  const handleRemove = (id: string) => {
    const res = toggleCompareId(id);
    setSelectedIds(res.ids);
  };

  const availableToAdd = (allMesses || []).filter((m) => !selectedIds.includes(m.id));

  const formatTiming = (m: MessCompareItem, slot: 'BREAKFAST' | 'LUNCH' | 'DINNER') => {
    const row = m.schedules.find((s) => s.slot === slot && s.is_served);
    if (!row) return 'Not provided';
    return `${row.start_time} – ${row.end_time}`;
  };

  return (
    <PublicLayout>
      <div className="mx-auto max-w-7xl space-y-6 px-4 py-8 sm:px-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <Badge tone="amber">MESS COMPARISON — CHOOSE YOUR BATTLE</Badge>
            <h1 className="mt-2 text-2xl font-extrabold text-[#0F3D2E] sm:text-3xl">
              Compare Up to 3 Messes Side-by-Side
            </h1>
            <p className="text-sm text-slate-600">
              Honest real-time comparison of prices, meal timings, diet options, verified ratings, and policies. Missing items are labeled &ldquo;Not provided&rdquo;.
            </p>
          </div>
          <Link to="/explore">
            <Button variant="outline" className="min-h-[48px]">
              Explore All Messes
            </Button>
          </Link>
        </div>

        {/* Add Mess Picker */}
        <Card className="p-4 sm:p-5">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
            <div className="flex-1">
              <Select
                label={`Add Mess to Compare (${selectedIds.length}/${MAX_COMPARE_MESSES})`}
                value={addCandidate}
                onChange={(e) => setAddCandidate(e.target.value)}
                disabled={selectedIds.length >= MAX_COMPARE_MESSES}
              >
                <option value="">
                  {selectedIds.length >= MAX_COMPARE_MESSES
                    ? 'Maximum 3 messes selected — remove one first'
                    : 'Choose an approved mess...'}
                </option>
                {availableToAdd.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.name} ({m.area})
                  </option>
                ))}
              </Select>
            </div>
            <Button
              type="button"
              className="min-h-[48px]"
              disabled={!addCandidate || selectedIds.length >= MAX_COMPARE_MESSES}
              onClick={handleAdd}
            >
              <Plus className="h-4 w-4" />
              <span>Add to Compare</span>
            </Button>
            {selectedIds.length > 0 && (
              <Button
                type="button"
                variant="outline"
                className="min-h-[48px]"
                onClick={() => setSelectedIds(setCompareIds([]))}
              >
                Clear All
              </Button>
            )}
          </div>
        </Card>

        {selectedIds.length === 0 ? (
          <EmptyState
            icon={<GitCompare className="h-7 w-7" />}
            title="No messes selected yet"
            description="Pick up to 3 messes above or tap Compare on any mess card in Explore to compare plans, prices, and ratings."
            action={
              <Link to="/explore">
                <Button className="min-h-[48px]">Browse Messes</Button>
              </Link>
            }
          />
        ) : isLoading ? (
          <Skeleton className="h-96" />
        ) : !compared || compared.length === 0 ? (
          <EmptyState
            icon={<GitCompare className="h-7 w-7" />}
            title="Selected messes unavailable"
            description="One or more selected messes are not currently publicly listed."
          />
        ) : (
          <motion.div
            initial={{ opacity: 0, y: 14 }}
            animate={{ opacity: 1, y: 0 }}
            transition={CARD_LIFT_SPRING}
            className="overflow-x-auto rounded-2xl border border-slate-200 bg-white shadow-sm"
          >
            <table className="w-full min-w-[680px] border-collapse text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 bg-[#FAFBF9]">
                  <th className="w-48 p-4 text-xs font-extrabold uppercase tracking-wider text-slate-600">
                    Comparison Criteria
                  </th>
                  {compared.map((m) => (
                    <th key={m.id} className="min-w-[210px] border-l border-slate-200 p-4 align-top">
                      <div className="space-y-2.5">
                        {m.cover_photo_url ? (
                          <img
                            src={resolveAssetUrl(m.cover_photo_url)}
                            alt={m.name}
                            className="h-28 w-full rounded-xl object-cover"
                          />
                        ) : (
                          <div className="flex h-28 items-center justify-center rounded-xl bg-emerald-50 text-xs font-bold text-[#0F3D2E]">
                            Messora Approved
                          </div>
                        )}
                        <div className="flex items-start justify-between gap-2">
                          <div>
                            <p className="text-base font-extrabold text-[#0F3D2E]">{m.name}</p>
                            <p className="flex items-center gap-1 text-xs font-normal text-slate-600">
                              <MapPin className="h-3.5 w-3.5 text-[#15803D]" />
                              <span>{m.area}, {m.city}</span>
                            </p>
                          </div>
                          <motion.button
                            type="button"
                            whileTap={{ scale: 0.9 }}
                            transition={TACTILE_SPRING}
                            onClick={() => handleRemove(m.id)}
                            aria-label={`Remove ${m.name}`}
                            className="flex min-h-[40px] min-w-[40px] items-center justify-center rounded-lg text-slate-500 hover:bg-red-50 hover:text-red-700"
                          >
                            <Trash2 className="h-4 w-4" />
                          </motion.button>
                        </div>
                        <Link to={`/mess/${m.slug}`} className="block">
                          <Button className="min-h-[44px] w-full bg-[#15803D] px-3 py-1.5 text-xs text-white hover:bg-[#0F3D2E]">
                            <span>Subscribe &amp; Survive</span>
                            <ArrowRight className="h-3.5 w-3.5" />
                          </Button>
                        </Link>
                      </div>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                <tr>
                  <td className="p-4 font-bold text-slate-700">Live Status</td>
                  {compared.map((m) => (
                    <td key={m.id} className="border-l border-slate-200 p-4">
                      <Badge tone={m.is_open ? 'emerald' : 'slate'}>
                        {m.is_open ? 'Open Now' : 'Currently Closed'}
                      </Badge>
                    </td>
                  ))}
                </tr>
                <tr>
                  <td className="p-4 font-bold text-slate-700">Monthly Plan Starts</td>
                  {compared.map((m) => (
                    <td key={m.id} className="border-l border-slate-200 p-4 font-extrabold text-[#0F3D2E] tabular-nums">
                      {m.min_subscription_price != null ? (
                        <AnimatedCounter value={Math.round(m.min_subscription_price)} prefix="₹" suffix="/plan" />
                      ) : (
                        'Not provided'
                      )}
                    </td>
                  ))}
                </tr>
                <tr>
                  <td className="p-4 font-bold text-slate-700">Single Meal Starts</td>
                  {compared.map((m) => (
                    <td key={m.id} className="border-l border-slate-200 p-4 font-bold text-amber-800 tabular-nums">
                      {m.min_individual_price != null ? (
                        <AnimatedCounter value={Math.round(m.min_individual_price)} prefix="₹" suffix="/meal" />
                      ) : (
                        'Not provided'
                      )}
                    </td>
                  ))}
                </tr>
                <tr>
                  <td className="p-4 font-bold text-slate-700">Food / Diet Type</td>
                  {compared.map((m) => (
                    <td key={m.id} className="border-l border-slate-200 p-4 text-slate-800">
                      {m.diet_summary ? m.diet_summary.replace('_', ' / ') : 'Not provided'}
                    </td>
                  ))}
                </tr>
                <tr>
                  <td className="p-4 font-bold text-slate-700">Breakfast Timing</td>
                  {compared.map((m) => (
                    <td key={m.id} className="border-l border-slate-200 p-4 text-slate-700 tabular-nums">
                      {formatTiming(m, 'BREAKFAST')}
                    </td>
                  ))}
                </tr>
                <tr>
                  <td className="p-4 font-bold text-slate-700">Lunch Timing</td>
                  {compared.map((m) => (
                    <td key={m.id} className="border-l border-slate-200 p-4 text-slate-700 tabular-nums">
                      {formatTiming(m, 'LUNCH')}
                    </td>
                  ))}
                </tr>
                <tr>
                  <td className="p-4 font-bold text-slate-700">Dinner Timing</td>
                  {compared.map((m) => (
                    <td key={m.id} className="border-l border-slate-200 p-4 text-slate-700 tabular-nums">
                      {formatTiming(m, 'DINNER')}
                    </td>
                  ))}
                </tr>
                <tr>
                  <td className="p-4 font-bold text-slate-700">Verified Diner Rating</td>
                  {compared.map((m) => (
                    <td key={m.id} className="border-l border-slate-200 p-4">
                      {m.rating_count > 0 && m.rating_avg != null ? (
                        <span className="inline-flex items-center gap-1 font-bold text-slate-900 tabular-nums">
                          <Star className="h-4 w-4 fill-amber-400 text-amber-500" />
                          <span>{m.rating_avg.toFixed(1)}</span>
                          <span className="text-xs font-normal text-slate-500">({m.rating_count})</span>
                        </span>
                      ) : (
                        <span className="text-xs text-slate-500">No verified reviews yet</span>
                      )}
                    </td>
                  ))}
                </tr>
                <tr>
                  <td className="p-4 font-bold text-slate-700">Messora Trust Score</td>
                  {compared.map((m) => (
                    <td key={m.id} className="border-l border-slate-200 p-4">
                      {m.trust_score != null ? (
                        <div>
                          <span className="inline-flex items-center gap-1.5 font-extrabold text-[#15803D] tabular-nums">
                            <ShieldCheck className="h-4 w-4" />
                            <span>{m.trust_score.toFixed(0)}/100</span>
                          </span>
                          <p className="mt-0.5 text-[11px] font-semibold text-slate-500">
                            No Bribes Accepted • Tested by Hostellers
                          </p>
                        </div>
                      ) : (
                        <span className="text-xs font-medium text-slate-500">Not enough data</span>
                      )}
                    </td>
                  ))}
                </tr>
                <tr>
                  <td className="p-4 font-bold text-slate-700">Subscription Pause / Roti Policy</td>
                  {compared.map((m) => (
                    <td key={m.id} className="border-l border-slate-200 p-4 text-slate-700">
                      <p className="font-semibold">
                        {m.pause_allowed === true
                          ? 'Pause Allowed (No Ghosting Policy)'
                          : m.pause_allowed === false
                          ? 'Fixed Dates • Unlimited Roti Risk: High'
                          : 'Not provided'}
                      </p>
                    </td>
                  ))}
                </tr>
                <tr>
                  <td className="p-4 font-bold text-slate-700">Cancellation Rule</td>
                  {compared.map((m) => (
                    <td key={m.id} className="border-l border-slate-200 p-4 text-xs text-slate-700">
                      {m.cancellation_policy_summary || 'Not provided'}
                    </td>
                  ))}
                </tr>
              </tbody>
            </table>
          </motion.div>
        )}
      </div>
    </PublicLayout>
  );
}
