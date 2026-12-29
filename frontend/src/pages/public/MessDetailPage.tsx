import React, { useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { AnimatePresence, motion } from 'framer-motion';
import {
  ArrowLeft,
  Bell,
  BellRing,
  CalendarClock,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  ExternalLink,
  GitCompare,
  History,
  MapPin,
  Phone,
  ShieldCheck,
  Star,
  Sun,
  Moon,
  Sunrise,
  Utensils,
  X,
} from 'lucide-react';
import { PublicLayout } from '../../components/layout/Layouts';
import {
  Badge,
  Button,
  Card,
  FoodFallbackImage,
  Input,
  Modal,
  Skeleton,
  Tabs,
  Textarea,
  useOnlineStatus,
} from '../../components/ui/Primitives';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { ApiError, apiRequest, resolveAssetUrl } from '../../lib/api';
import { getCompareIds, toggleCompareId } from '../../lib/compare';
import { CARD_LIFT_SPRING, SHEET_SPRING, TACTILE_SPRING } from '../../lib/motion';
import { MarketplaceMessDetail, MessTrustProfile, ReviewAggregates, ReviewItem, SubscriptionPlan } from '../../types';

function formatMenuTime(hhmm?: string | null): string {
  if (!hhmm || !hhmm.includes(':')) return '';
  const [hStr, mStr] = hhmm.split(':');
  const h = Number(hStr);
  const m = Number(mStr);
  if (Number.isNaN(h) || Number.isNaN(m)) return hhmm;
  const suffix = h >= 12 ? 'PM' : 'AM';
  const h12 = h % 12 === 0 ? 12 : h % 12;
  return `${h12}:${String(m).padStart(2, '0')} ${suffix}`;
}

export function MessDetailPage() {
  const { slug } = useParams<{ slug: string }>();
  const navigate = useNavigate();
  const { user } = useAuth();
  const { showToast } = useToast();
  const online = useOnlineStatus();
  const queryClient = useQueryClient();

  const [activeTab, setActiveTab] = useState<'INDIVIDUAL' | 'SUBSCRIPTION'>('INDIVIDUAL');
  const [subPlanTarget, setSubPlanTarget] = useState<SubscriptionPlan | null>(null);
  const [subPolicyAccepted, setSubPolicyAccepted] = useState(false);
  const [preferredStart, setPreferredStart] = useState(() => new Date().toISOString().slice(0, 10));
  const [submittingSub, setSubmittingSub] = useState(false);

  const [expandedHistory, setExpandedHistory] = useState<Record<string, boolean>>({});
  const [writeReviewOpen, setWriteReviewOpen] = useState(false);
  const [menuPhotoModal, setMenuPhotoModal] = useState<{ url: string; label: string } | null>(null);
  const [trustModalOpen, setTrustModalOpen] = useState(false);
  const [compareIds, setCompareIds] = useState<string[]>(() => getCompareIds());

  const [reviewForm, setReviewForm] = useState({
    overall_rating: 5,
    food_quality: 5,
    cleanliness: 5,
    service: 5,
    value_for_money: 5,
    comment: '',
    suggestions: '',
  });

  const { data: mess, isLoading, error } = useQuery({
    queryKey: ['public-mess-detail', slug],
    queryFn: () => apiRequest<MarketplaceMessDetail>(`/marketplace/messes/${slug}`, { skipAuth: true }),
    enabled: Boolean(slug),
  });

  const { data: todayMenuMeta } = useQuery({
    queryKey: ['public-mess-today-meta', mess?.id],
    queryFn: () =>
      apiRequest<{ last_published_date?: string | null; empty_state_title?: string; empty_state_subtitle?: string }>(
        `/messes/${mess!.id}/menu/today`,
        { skipAuth: true }
      ),
    enabled: Boolean(mess?.id),
  });

  const { data: notifyStatus } = useQuery({
    queryKey: ['mess-notify-me', mess?.id],
    queryFn: () => apiRequest<{ subscribed: boolean }>(`/messes/${mess!.id}/notify-me`),
    enabled: Boolean(mess?.id && user?.role === 'STUDENT'),
  });

  const [notifyBusy, setNotifyBusy] = useState(false);
  const toggleNotifyMe = async () => {
    if (!mess) return;
    if (!user) {
      navigate('/login');
      return;
    }
    if (user.role !== 'STUDENT') {
      showToast('Sign in as a Student to opt in for menu drop alerts.', 'info');
      return;
    }
    setNotifyBusy(true);
    try {
      const subscribed = Boolean(notifyStatus?.subscribed);
      await apiRequest(`/messes/${mess.id}/notify-me`, { method: subscribed ? 'DELETE' : 'POST' });
      showToast(
        subscribed ? 'Menu alert muted.' : "Subscribed! We'll alert you as soon as today's menu is live!",
        'success'
      );
      queryClient.invalidateQueries({ queryKey: ['mess-notify-me', mess.id] });
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Could not update alert preference', 'error');
    } finally {
      setNotifyBusy(false);
    }
  };

  const { data: trustProfile } = useQuery({
    queryKey: ['mess-trust', mess?.id],
    queryFn: () => apiRequest<MessTrustProfile>(`/messes/${mess!.id}/trust`, { skipAuth: true }),
    enabled: Boolean(mess?.id && trustModalOpen),
  });

  const { data: reviewsData } = useQuery({
    queryKey: ['public-mess-reviews', mess?.id],
    queryFn: () =>
      apiRequest<{ aggregates: ReviewAggregates; reviews: ReviewItem[] }>(
        `/marketplace/messes/${mess!.id}/reviews`,
        { skipAuth: true }
      ),
    enabled: Boolean(mess?.id),
  });

  const submitSubscriptionRequest = async () => {
    if (!mess || !subPlanTarget) return;
    if (!user) {
      navigate('/login');
      return;
    }
    if (user.role !== 'STUDENT') {
      showToast('Please sign in with a Student account to request a subscription.', 'error');
      return;
    }
    if (!subPolicyAccepted) {
      showToast('Please accept the subscription cancellation & refund policy.', 'error');
      return;
    }

    setSubmittingSub(true);
    try {
      await apiRequest('/student/subscriptions/request', {
        method: 'POST',
        body: JSON.stringify({
          mess_id: mess.id,
          plan_id: subPlanTarget.id,
          preferred_start_date: preferredStart,
          policy_accepted: true,
        }),
      });
      showToast('Subscription request sent! Awaiting Mess Owner approval.', 'success');
      setSubPlanTarget(null);
      setSubPolicyAccepted(false);
      navigate('/subscriptions');
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Subscription request failed', 'error');
    } finally {
      setSubmittingSub(false);
    }
  };

  const submitNewReview = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!mess) return;
    try {
      await apiRequest(`/student/messes/${mess.id}/reviews`, {
        method: 'POST',
        body: JSON.stringify({
          ...reviewForm,
          suggestions: reviewForm.suggestions || undefined,
        }),
      });
      showToast('Verified review published!', 'success');
      setWriteReviewOpen(false);
      queryClient.invalidateQueries({ queryKey: ['public-mess-reviews', mess.id] });
      queryClient.invalidateQueries({ queryKey: ['public-mess-detail', slug] });
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Unable to submit review', 'error');
    }
  };

  return (
    <PublicLayout>
      <div className="mx-auto max-w-6xl px-4 py-6 sm:px-6">
        <Link to="/explore" className="mb-4 inline-flex items-center gap-1.5 text-sm font-semibold text-[#15803D]">
          <ArrowLeft className="h-4 w-4" />
          <span>Back to Explore</span>
        </Link>

        {isLoading ? (
          <div className="space-y-4">
            <Skeleton className="h-64" />
            <Skeleton className="h-48" />
          </div>
        ) : error || !mess ? (
          <Card className="p-8 text-center">
            <h2 className="text-xl font-bold text-gray-900">Mess not found</h2>
            <p className="mt-1 text-sm text-gray-500">This mess may be pending approval or unlisted.</p>
            <Button className="mt-4" onClick={() => navigate('/explore')}>
              Browse Approved Messes
            </Button>
          </Card>
        ) : (
          <div className="space-y-6">
            {/* Header & Photo */}
            <Card className="overflow-hidden">
              <div className="grid lg:grid-cols-12">
                <div className="lg:col-span-5">
                  <FoodFallbackImage
                    src={mess.photos.find((p) => p.is_cover)?.photo_url || mess.photos[0]?.photo_url}
                    alt={mess.name}
                    className="h-64 w-full object-cover lg:h-full"
                  />
                </div>
                <div className="space-y-4 p-5 sm:p-7 lg:col-span-7">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge
                      tone={
                        mess.live_kitchen_status === 'SOLD_OUT'
                          ? 'crimson'
                          : mess.live_kitchen_status === 'LIMITED_PLATES'
                            ? 'amber'
                            : mess.live_kitchen_status === 'CLOSED' || mess.live_kitchen_status === 'HOLIDAY' || !mess.is_open
                              ? 'slate'
                              : 'emerald'
                      }
                    >
                      {mess.live_kitchen_label || (mess.is_open ? 'Open for Meals' : 'Currently Closed')}
                    </Badge>
                    <Badge tone="slate">{(mess.diet_summary || mess.category).replace('_', ' ')}</Badge>
                    {mess.rating_count > 0 ? (
                      <Badge tone="amber" className="tabular-nums">
                        <Star className="h-3.5 w-3.5 fill-amber-500 text-amber-500" />
                        {Number(mess.rating_avg).toFixed(1)} ({mess.rating_count} verified)
                      </Badge>
                    ) : (
                      <Badge tone="emerald">New on Messora</Badge>
                    )}
                    <button
                      type="button"
                      onClick={() => setTrustModalOpen(true)}
                      className="inline-flex min-h-[36px] items-center gap-1.5 rounded-full border border-emerald-300 bg-emerald-50 px-3 py-1 text-xs font-extrabold text-[#0F3D2E] hover:bg-emerald-100"
                    >
                      <ShieldCheck className="h-3.5 w-3.5 text-[#15803D]" />
                      <span>
                        {mess.trust_score != null
                          ? `Messora Trust: ${Number(mess.trust_score).toFixed(0)}/100`
                          : 'Trust Score: Not enough data'}
                      </span>
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        const res = toggleCompareId(mess.id);
                        if (res.limitReached) {
                          showToast('Compare limit reached (max 3 messes)', 'warning');
                        } else {
                          setCompareIds(res.ids);
                          showToast(res.added ? 'Added to comparison' : 'Removed from comparison', 'info');
                        }
                      }}
                      className={`inline-flex min-h-[36px] items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-bold ${
                        compareIds.includes(mess.id)
                          ? 'border-[#15803D] bg-[#0F3D2E] text-white'
                          : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'
                      }`}
                    >
                      <GitCompare className="h-3.5 w-3.5" />
                      <span>{compareIds.includes(mess.id) ? 'In Compare' : 'Compare'}</span>
                    </button>
                  </div>

                  <div>
                    <h1 className="text-2xl font-extrabold text-[#0F3D2E] sm:text-3xl">{mess.name}</h1>
                    <p className="mt-1.5 flex items-start gap-1.5 text-sm text-gray-600">
                      <MapPin className="mt-0.5 h-4 w-4 shrink-0 text-[#16A34A]" />
                      <span>
                        {mess.registered_address} • {mess.area}, {mess.city} - {mess.pincode}
                      </span>
                    </p>
                    <div className="mt-1 flex flex-wrap items-center gap-4">
                      <p className="flex items-center gap-1.5 text-sm font-medium text-gray-700 tabular-nums">
                        <Phone className="h-4 w-4 text-[#16A34A]" />
                        <span>{mess.contact_phone}</span>
                      </p>
                      {mess.latitude != null && mess.longitude != null && (
                        <a
                          href={`https://www.google.com/maps/search/?api=1&query=${mess.latitude},${mess.longitude}`}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 text-xs font-bold text-[#15803D] hover:underline"
                        >
                          <ExternalLink className="h-3.5 w-3.5" />
                          <span>Open in Google Maps</span>
                        </a>
                      )}
                    </div>
                  </div>

                  {mess.description && <p className="text-sm leading-relaxed text-gray-600">{mess.description}</p>}

                  {/* Meal Timings Bar */}
                  <div className="grid gap-2.5 sm:grid-cols-3">
                    {mess.schedules
                      .filter((s) => s.is_served)
                      .map((s) => (
                        <div key={s.slot} className="rounded-xl border border-gray-200 bg-[#FAFBF9] px-3 py-2.5">
                          <p className="text-xs font-bold uppercase tracking-wide text-[#0F3D2E]">{s.slot}</p>
                          <p className="mt-0.5 flex items-center gap-1 text-xs font-semibold text-gray-600 tabular-nums">
                            <Clock className="h-3.5 w-3.5 text-[#16A34A]" />
                            {s.start_time} – {s.end_time}
                          </p>
                        </div>
                      ))}
                  </div>
                </div>
              </div>
            </Card>

            {/* Today's Menu */}
            <Card className="p-5 sm:p-6">
              <div className="mb-4 flex items-center justify-between">
                <h2 className="flex items-center gap-2 text-lg font-extrabold text-gray-900">
                  <Utensils className="h-5 w-5 text-[#16A34A]" />
                  <span>Today&apos;s Live Menu</span>
                </h2>
                <span className="text-xs font-semibold text-gray-500">Published by {mess.name}</span>
              </div>
              {mess.today_menus.length > 0 ? (
                <div className="grid gap-4 md:grid-cols-3">
                  {[...mess.today_menus]
                    .sort((a, b) => {
                      const rank = (s?: string | null, slot?: string) =>
                        s === 'MORNING' || slot === 'BREAKFAST'
                          ? 0
                          : s === 'AFTERNOON' || slot === 'LUNCH'
                            ? 1
                            : 2;
                      return rank(a.session_type, a.slot) - rank(b.session_type, b.slot);
                    })
                    .map((dm) => {
                      const isMorning = dm.session_type === 'MORNING' || (!dm.session_type && dm.slot === 'BREAKFAST');
                      const isAfternoon = dm.session_type === 'AFTERNOON' || (!dm.session_type && dm.slot === 'LUNCH');
                      const isEvening = dm.session_type === 'EVENING' || (!dm.session_type && dm.slot === 'DINNER');
                      const sessionLabel = isMorning
                        ? 'Morning / Breakfast'
                        : isAfternoon
                          ? 'Afternoon / Lunch'
                          : isEvening
                            ? 'Evening / Dinner'
                            : dm.slot;
                      const resolvedPhoto = resolveAssetUrl(dm.photo_url);

                      return (
                        <motion.div
                          key={dm.id}
                          initial={{ opacity: 0, y: 12 }}
                          animate={{ opacity: 1, y: 0 }}
                          transition={CARD_LIFT_SPRING}
                          className="flex flex-col justify-between gap-3 rounded-2xl border border-emerald-200 bg-[#FAFBF9] p-4"
                        >
                          <div className="space-y-2.5">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <Badge tone="emerald">
                                {isMorning ? (
                                  <Sunrise className="h-3.5 w-3.5" />
                                ) : isAfternoon ? (
                                  <Sun className="h-3.5 w-3.5" />
                                ) : (
                                  <Moon className="h-3.5 w-3.5" />
                                )}
                                <span>{sessionLabel}</span>
                              </Badge>
                              {dm.opening_time && dm.closing_time && (
                                <span className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-white px-2.5 py-0.5 text-xs font-bold text-[#0F3D2E] tabular-nums">
                                  <Clock className="h-3.5 w-3.5 text-[#15803D]" />
                                  {formatMenuTime(dm.opening_time)} – {formatMenuTime(dm.closing_time)}
                                </span>
                              )}
                            </div>

                            {dm.title && <h3 className="text-sm font-extrabold text-[#0F3D2E]">{dm.title}</h3>}

                            <p className="text-sm font-semibold leading-relaxed text-slate-900">
                              {dm.dishes_text || dm.items_summary}
                            </p>

                            <div className="flex flex-wrap items-center gap-2 text-xs">
                              {dm.meal_price != null && (
                                <Badge tone="saffron">₹{Number(dm.meal_price).toFixed(0)} / plate</Badge>
                              )}
                              {dm.remaining_plates != null && (
                                <Badge tone={dm.remaining_plates <= 0 ? 'crimson' : dm.remaining_plates <= 5 ? 'amber' : 'emerald'}>
                                  {dm.remaining_plates <= 0 ? 'Sold Out' : `${dm.remaining_plates} plates left`}
                                </Badge>
                              )}
                            </div>
                            {dm.instructions && (
                              <p className="rounded-lg bg-white px-2.5 py-1.5 text-xs text-slate-600">{dm.instructions}</p>
                            )}
                          </div>

                          {resolvedPhoto && (
                            <motion.button
                              type="button"
                              whileTap={{ scale: 0.97 }}
                              transition={TACTILE_SPRING}
                              onClick={() => setMenuPhotoModal({ url: resolvedPhoto, label: `${mess.name} — ${sessionLabel}` })}
                              className="group relative block overflow-hidden rounded-xl border border-slate-200 bg-white text-left"
                            >
                              <img
                                src={resolvedPhoto}
                                alt={`${sessionLabel} meal`}
                                loading="lazy"
                                className="h-44 w-full object-cover transition duration-200 group-hover:scale-[1.02]"
                              />
                              <span className="absolute bottom-2 right-2 rounded-lg bg-[#0F3D2E]/85 px-2.5 py-1 text-[11px] font-bold text-white">
                                Tap to enlarge
                              </span>
                            </motion.button>
                          )}
                        </motion.div>
                      );
                    })}
                </div>
              ) : (
                <div className="rounded-2xl border border-dashed border-emerald-300 bg-[#FAFBF9] p-6 text-center">
                  <p className="text-lg font-extrabold text-[#0F3D2E]">
                    🍳 What&apos;s Cooking Today? The kitchen is getting ready!
                  </p>
                  <p className="mt-1 text-sm text-slate-600">
                    Today&apos;s menu hasn&apos;t been published yet.
                    {todayMenuMeta?.last_published_date && (
                      <> Last published on <strong className="tabular-nums">{todayMenuMeta.last_published_date}</strong>.</>
                    )}
                  </p>
                  {mess.schedules.some((s) => s.is_served) && (
                    <p className="mt-2 text-xs font-semibold text-slate-500 tabular-nums">
                      Regular kitchen hours:{' '}
                      {mess.schedules
                        .filter((s) => s.is_served)
                        .map((s) => `${s.slot} (${s.start_time}–${s.end_time})`)
                        .join(' • ')}
                    </p>
                  )}
                  <div className="mt-4 flex justify-center">
                    <Button
                      type="button"
                      variant={notifyStatus?.subscribed ? 'outline' : 'primary'}
                      disabled={notifyBusy || !online}
                      onClick={() => void toggleNotifyMe()}
                      className="min-h-[48px]"
                    >
                      {notifyStatus?.subscribed ? (
                        <>
                          <BellRing className="h-4 w-4 text-[#15803D]" />
                          <span>Notify Me On (Tap to Mute)</span>
                        </>
                      ) : (
                        <>
                          <Bell className="h-4 w-4" />
                          <span>Notify Me When Today&apos;s Menu Is Live</span>
                        </>
                      )}
                    </Button>
                  </div>
                </div>
              )}
            </Card>

            {/* Crystal-Clear Purchase Tabs: Single Meal vs Monthly Plan */}
            <div className="space-y-4">
              <Tabs
                value={activeTab}
                onChange={setActiveTab}
                tabs={[
                  {
                    value: 'INDIVIDUAL',
                    label: 'Buy Individual Meal (No Subscription Required)',
                    count: mess.individual_meal_configs.filter((c) => c.is_enabled).length,
                  },
                  {
                    value: 'SUBSCRIPTION',
                    label: 'Monthly & Meal-Pack Subscriptions',
                    count: mess.subscription_plans.length,
                  },
                ]}
              />

              {activeTab === 'INDIVIDUAL' ? (
                <div className="grid gap-4 md:grid-cols-3">
                  {mess.individual_meal_configs.map((cfg) => {
                    const disabled = !cfg.is_enabled || !mess.is_open;
                    return (
                      <Card key={cfg.slot} className="flex flex-col justify-between p-5">
                        <div>
                          <div className="flex items-center justify-between">
                            <Badge tone="saffron">Single Meal • {cfg.slot}</Badge>
                            {cfg.is_enabled ? (
                              <Badge tone="emerald">Available</Badge>
                            ) : (
                              <Badge tone="slate">Not Sold Individually</Badge>
                            )}
                          </div>
                          <p className="mt-3 text-3xl font-extrabold text-gray-900 tabular-nums">
                            ₹{Number(cfg.price).toFixed(0)}
                            <span className="text-xs font-medium text-gray-500"> / meal</span>
                          </p>
                          <div className="mt-2 space-y-1 text-xs text-gray-600 tabular-nums">
                            {cfg.cutoff_time && <p>Today&apos;s order cutoff: {cfg.cutoff_time}</p>}
                            {cfg.daily_limit != null && (
                              <p>
                                Remaining today: {cfg.remaining_today ?? cfg.daily_limit} / {cfg.daily_limit}
                              </p>
                            )}
                          </div>
                        </div>

                        <Button
                          className="mt-5 w-full min-h-[48px]"
                          disabled={disabled}
                          onClick={() => navigate(`/checkout/meal/${mess.id}?slug=${mess.slug}&slot=${cfg.slot}`)}
                        >
                          {cfg.is_enabled ? 'Select Meal' : 'Unavailable'}
                        </Button>
                      </Card>
                    );
                  })}
                </div>
              ) : (
                <div className="space-y-4">
                  <div className="flex items-start gap-2.5 rounded-2xl border border-indigo-200 bg-indigo-50/80 p-4 text-sm text-indigo-950">
                    <CalendarClock className="mt-0.5 h-5 w-5 shrink-0 text-[#4338CA]" />
                    <div>
                      <p className="font-bold">Two-Step Activation: Owner Approval → Payment</p>
                      <p className="text-xs text-indigo-800">
                        Request a plan first. Once the Mess Owner approves, pay via UPI/Razorpay or Cash at the counter
                        to activate your Digital Meal Pass. You can subscribe to multiple messes simultaneously!
                      </p>
                    </div>
                  </div>

                  <div className="grid gap-4 md:grid-cols-2">
                    {mess.subscription_plans.map((plan) => (
                      <Card key={plan.id} className="flex flex-col justify-between p-5">
                        <div>
                          <div className="flex items-center justify-between gap-2">
                            <Badge tone="indigo">
                              {plan.plan_type === 'MEAL_COUNT' ? `${plan.total_meals}-Meal Flex Pack` : 'Monthly Plan'}
                            </Badge>
                            <span className="text-xs font-semibold text-gray-500 tabular-nums">
                              Valid {plan.duration_days} days
                            </span>
                          </div>
                          <h3 className="mt-2.5 text-lg font-extrabold text-gray-900">{plan.name}</h3>
                          {plan.description && <p className="mt-1 text-sm text-gray-600">{plan.description}</p>}
                          <div className="mt-3 flex flex-wrap gap-1.5">
                            {plan.included_slots.map((s) => (
                              <span
                                key={s}
                                className="inline-flex items-center gap-1 rounded-lg bg-emerald-50 px-2.5 py-1 text-xs font-semibold text-[#15803D]"
                              >
                                <CheckCircle2 className="h-3.5 w-3.5" />
                                {s}
                              </span>
                            ))}
                          </div>
                        </div>

                        <div className="mt-5 flex items-center justify-between border-t border-gray-100 pt-4">
                          <div>
                            <p className="text-xs text-gray-500">Plan Price</p>
                            <p className="text-2xl font-extrabold text-[#0F3D2E] tabular-nums">
                              ₹{Number(plan.price).toFixed(0)}
                            </p>
                          </div>
                          <Button
                            disabled={!online}
                            onClick={() => {
                              if (!user) {
                                navigate('/login');
                                return;
                              }
                              setSubPolicyAccepted(false);
                              setSubPlanTarget(plan);
                            }}
                          >
                            Request Subscription
                          </Button>
                        </div>
                      </Card>
                    ))}
                  </div>
                </div>
              )}
            </div>

            {/* Verified Reviews & Category Breakdown */}
            <Card id="reviews" className="space-y-5 p-5 sm:p-6">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h2 className="flex items-center gap-2 text-lg font-extrabold text-gray-900">
                    <Star className="h-5 w-5 fill-amber-400 text-amber-400" />
                    <span>Verified Diner Reviews</span>
                  </h2>
                  <p className="text-xs text-gray-500">
                    Only students with a SERVED meal pass can submit reviews. Ratings are tamper-proof.
                  </p>
                </div>
                {user?.role === 'STUDENT' && (
                  <Button variant="outline" onClick={() => setWriteReviewOpen(true)}>
                    Write Verified Review
                  </Button>
                )}
              </div>

              {reviewsData && reviewsData.aggregates.verified_review_count > 0 && (
                <div className="grid gap-4 rounded-2xl bg-[#FAFBF9] p-4 sm:grid-cols-12">
                  <div className="flex flex-col items-center justify-center border-b border-gray-200 pb-3 sm:col-span-4 sm:border-b-0 sm:border-r sm:pb-0">
                    <p className="text-4xl font-extrabold text-[#0F3D2E] tabular-nums">
                      {reviewsData.aggregates.overall.toFixed(1)}
                    </p>
                    <p className="text-xs font-bold text-gray-500 tabular-nums">
                      Based on {reviewsData.aggregates.verified_review_count} verified review(s)
                    </p>
                  </div>
                  <div className="grid gap-2 sm:col-span-8 sm:grid-cols-2">
                    {[
                      ['Food Quality', reviewsData.aggregates.food_quality],
                      ['Cleanliness', reviewsData.aggregates.cleanliness],
                      ['Service', reviewsData.aggregates.service],
                      ['Value for Money', reviewsData.aggregates.value_for_money],
                    ].map(([label, score]) => (
                      <div key={String(label)} className="space-y-1">
                        <div className="flex justify-between text-xs font-bold text-gray-700 tabular-nums">
                          <span>{label}</span>
                          <span>{Number(score).toFixed(1)} / 5</span>
                        </div>
                        <div className="h-2 overflow-hidden rounded-full bg-gray-200">
                          <div
                            className="h-full rounded-full bg-[#16A34A]"
                            style={{ width: `${(Number(score) / 5) * 100}%` }}
                          />
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {reviewsData && reviewsData.reviews.length > 0 ? (
                <div className="space-y-3">
                  {reviewsData.reviews.map((r) => (
                    <div key={r.id} className="space-y-2.5 rounded-2xl border border-gray-200 p-4">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span className="font-bold text-gray-900">{r.student_name}</span>
                          <Badge tone="emerald">Verified Diner</Badge>
                          {r.is_edited && <Badge tone="amber">Edited</Badge>}
                        </div>
                        <span className="text-base font-extrabold text-[#0F3D2E] tabular-nums">
                          {r.overall_rating} ★
                        </span>
                      </div>
                      <p className="text-sm text-gray-700">{r.comment}</p>
                      {r.suggestions && <p className="text-xs text-gray-500">Suggestion: {r.suggestions}</p>}

                      {r.is_edited && r.rating_history.length > 0 && (
                        <div>
                          <button
                            type="button"
                            onClick={() =>
                              setExpandedHistory((p) => ({ ...p, [r.id]: !p[r.id] }))
                            }
                            className="inline-flex items-center gap-1 text-xs font-bold text-amber-700 hover:underline"
                          >
                            <History className="h-3.5 w-3.5" />
                            <span>Edited — View Rating History ({r.rating_history.length})</span>
                            {expandedHistory[r.id] ? (
                              <ChevronUp className="h-3.5 w-3.5" />
                            ) : (
                              <ChevronDown className="h-3.5 w-3.5" />
                            )}
                          </button>
                          {expandedHistory[r.id] && (
                            <div className="mt-2 space-y-2 rounded-xl border border-amber-200 bg-amber-50/50 p-3 text-xs">
                              {r.rating_history.map((h) => (
                                <div key={h.id}>
                                  <p className="font-bold text-amber-900 tabular-nums">
                                    {h.previous_ratings.overall_rating}★ → {h.new_ratings.overall_rating}★ •{' '}
                                    {new Date(h.changed_at).toLocaleDateString()}
                                  </p>
                                  <p className="text-gray-700">{h.update_explanation}</p>
                                </div>
                              ))}
                            </div>
                          )}
                        </div>
                      )}

                      {r.owner_reply && (
                        <div className="ml-3 rounded-xl border-l-4 border-[#16A34A] bg-emerald-50/40 p-3 text-xs text-gray-800">
                          <p className="font-bold text-[#0F3D2E]">Mess Owner Reply</p>
                          <p className="mt-0.5">{r.owner_reply}</p>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-sm text-gray-500">No verified reviews yet — be the first diner to rate after eating!</p>
              )}
            </Card>

            {/* Policies Summary */}
            <Card className="p-5 sm:p-6">
              <h2 className="flex items-center gap-2 text-lg font-extrabold text-gray-900">
                <ShieldCheck className="h-5 w-5 text-[#16A34A]" />
                <span>Transparent Cancellation &amp; Refund Policies</span>
              </h2>
              <div className="mt-4 grid gap-4 md:grid-cols-2">
                {mess.individual_meal_policy && (
                  <div className="rounded-xl border border-orange-200 bg-orange-50/50 p-4 text-sm">
                    <p className="font-bold text-[#C2410C]">
                      Individual Meal Policy (v{mess.individual_meal_policy.version_number})
                    </p>
                    <p className="mt-1 text-xs text-gray-700">
                      Cancellation: {mess.individual_meal_policy.cancellation_allowed ? 'Allowed' : 'Not Allowed'} •
                      Deadline: {mess.individual_meal_policy.cancellation_deadline_hours}h before meal • Refund:{' '}
                      {mess.individual_meal_policy.refund_rule.replace('_', ' ')} (
                      {mess.individual_meal_policy.refund_percentage}%)
                    </p>
                    {mess.individual_meal_policy.custom_terms && (
                      <p className="mt-1.5 text-xs text-gray-600">{mess.individual_meal_policy.custom_terms}</p>
                    )}
                  </div>
                )}
                {mess.subscription_policy && (
                  <div className="rounded-xl border border-indigo-200 bg-indigo-50/50 p-4 text-sm">
                    <p className="font-bold text-[#4338CA]">
                      Subscription Policy (v{mess.subscription_policy.version_number})
                    </p>
                    <p className="mt-1 text-xs text-gray-700">
                      Pause: {mess.subscription_policy.pause_allowed ? 'Allowed' : 'No'} • Carry-Forward:{' '}
                      {mess.subscription_policy.carry_forward_allowed ? 'Yes' : 'No'} • Extension:{' '}
                      {mess.subscription_policy.extension_allowed ? 'Yes' : 'No'}
                    </p>
                    {mess.subscription_policy.custom_terms && (
                      <p className="mt-1.5 text-xs text-gray-600">{mess.subscription_policy.custom_terms}</p>
                    )}
                  </div>
                )}
              </div>
            </Card>
          </div>
        )}
      </div>

      {/* Trust Score Breakdown Modal */}
      <Modal
        open={trustModalOpen}
        onClose={() => setTrustModalOpen(false)}
        title={`Messora Trust Score — ${mess?.name || ''}`}
      >
        {!trustProfile ? (
          <Skeleton className="h-48" />
        ) : (
          <div className="space-y-4 text-sm">
            <div className="rounded-2xl border border-emerald-200 bg-emerald-50/70 p-4">
              <div className="flex items-center justify-between">
                <span className="text-xs font-bold uppercase tracking-wide text-[#0F3D2E]">Computed Score</span>
                <Badge tone="emerald">{trustProfile.tier.replace('_', ' ')}</Badge>
              </div>
              <p className="mt-1 text-2xl font-extrabold text-[#0F3D2E] tabular-nums">
                {trustProfile.score != null ? `${trustProfile.score}/100` : 'Not enough data'}
              </p>
              <p className="mt-1 text-xs text-slate-700">{trustProfile.label}</p>
            </div>

            {trustProfile.components.length > 0 ? (
              <div className="space-y-2.5">
                {trustProfile.components.map((c) => (
                  <div key={c.key} className="rounded-xl border border-slate-200 bg-[#FAFBF9] p-3">
                    <div className="flex items-center justify-between text-xs font-bold text-slate-900">
                      <span>{c.label}</span>
                      <span className="tabular-nums text-[#15803D]">
                        {c.score}/{c.max}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <p className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
                {trustProfile.requirements_note || 'Collecting verified meal passes & student reviews.'}
              </p>
            )}

            <p className="rounded-xl bg-slate-100 p-3 text-xs text-slate-700">{trustProfile.transparency_note}</p>
          </div>
        )}
      </Modal>

      {/* Subscription Request + Policy Acceptance Modal */}
      <Modal
        open={Boolean(subPlanTarget)}
        onClose={() => setSubPlanTarget(null)}
        title={`Request Subscription — ${subPlanTarget?.name || ''}`}
      >
        {subPlanTarget && mess && (
          <div className="space-y-4">
            <div className="rounded-2xl bg-[#FAFBF9] p-4 text-sm">
              <p className="font-extrabold text-[#0F3D2E]">{mess.name}</p>
              <p className="text-xs text-gray-600">
                {subPlanTarget.plan_type === 'MEAL_COUNT'
                  ? `${subPlanTarget.total_meals} Meals Pack`
                  : `${subPlanTarget.duration_days} Days Calendar Plan`}{' '}
                • Slots: {subPlanTarget.included_slots.join(', ')}
              </p>
              <p className="mt-2 text-2xl font-extrabold text-gray-900 tabular-nums">
                ₹{Number(subPlanTarget.price).toFixed(0)}
              </p>
            </div>

            <Input
              label="Preferred Start Date"
              type="date"
              min={new Date().toISOString().slice(0, 10)}
              value={preferredStart}
              onChange={(e) => setPreferredStart(e.target.value)}
            />

            {mess.subscription_policy && (
              <div className="space-y-3 rounded-2xl border border-indigo-200 bg-indigo-50/50 p-4 text-xs">
                <p className="font-bold text-[#4338CA]">
                  Subscription Policy Snapshot (v{mess.subscription_policy.version_number})
                </p>
                <p className="text-gray-700">
                  Cancellation: {mess.subscription_policy.cancellation_allowed ? 'Allowed' : 'Not Allowed'} • Refund:{' '}
                  {mess.subscription_policy.refund_rule.replace('_', ' ')} ({mess.subscription_policy.refund_percentage}
                  %)
                </p>
                {mess.subscription_policy.custom_terms && (
                  <p className="text-gray-600">{mess.subscription_policy.custom_terms}</p>
                )}

                <label className="flex cursor-pointer items-start gap-2.5 rounded-xl border border-indigo-200 bg-white p-3">
                  <input
                    type="checkbox"
                    checked={subPolicyAccepted}
                    onChange={(e) => setSubPolicyAccepted(e.target.checked)}
                    className="mt-0.5 h-5 w-5 accent-[#16A34A]"
                  />
                  <span className="text-xs font-semibold text-gray-800">
                    I accept {mess.name}&apos;s subscription cancellation &amp; refund policy.
                  </span>
                </label>
              </div>
            )}

            <Button
              className="w-full min-h-[48px]"
              disabled={submittingSub || !subPolicyAccepted || !online}
              onClick={submitSubscriptionRequest}
            >
              {submittingSub ? 'Submitting Request...' : 'Submit Subscription Request'}
            </Button>
          </div>
        )}
      </Modal>

      {/* Write Verified Review Modal */}
      <Modal open={writeReviewOpen} onClose={() => setWriteReviewOpen(false)} title={`Rate ${mess?.name || 'Mess'}`}>
        <form onSubmit={submitNewReview} className="space-y-3.5">
          <p className="text-xs text-gray-500">
            Requires at least one SERVED Digital Meal Pass at this mess.
          </p>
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
                value={reviewForm[key]}
                onChange={(e) => setReviewForm({ ...reviewForm, [key]: Number(e.target.value) })}
              />
            ))}
          </div>
          <Textarea
            label="Your Honest Review"
            required
            rows={3}
            value={reviewForm.comment}
            onChange={(e) => setReviewForm({ ...reviewForm, comment: e.target.value })}
            placeholder="Share food quality, hygiene, and serving experience..."
          />
          <Input
            label="Suggestions (Optional)"
            value={reviewForm.suggestions}
            onChange={(e) => setReviewForm({ ...reviewForm, suggestions: e.target.value })}
          />
          <Button type="submit" className="w-full">
            Submit Verified Review
          </Button>
        </form>
      </Modal>

      <AnimatePresence>
        {menuPhotoModal && (
          <motion.div
            role="dialog"
            aria-label={menuPhotoModal.label}
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={() => setMenuPhotoModal(null)}
            className="fixed inset-0 z-[70] flex flex-col items-center justify-center bg-black/85 p-4 backdrop-blur-sm"
          >
            <motion.div
              drag="y"
              dragConstraints={{ top: 0, bottom: 180 }}
              dragElastic={0.25}
              onDragEnd={(_, info) => {
                if (info.offset.y > 90 || info.velocity.y > 400) {
                  setMenuPhotoModal(null);
                }
              }}
              initial={{ scale: 0.9, opacity: 0, y: 18 }}
              animate={{ scale: 1, opacity: 1, y: 0 }}
              exit={{ scale: 0.92, opacity: 0, y: 24 }}
              transition={SHEET_SPRING}
              onClick={(e) => e.stopPropagation()}
              className="w-full max-w-2xl overflow-hidden rounded-2xl bg-white shadow-2xl"
            >
              <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
                <div>
                  <p className="text-sm font-extrabold text-[#0F3D2E]">{menuPhotoModal.label}</p>
                  <p className="text-[11px] font-medium text-slate-500">Drag down or tap × to close</p>
                </div>
                <button
                  type="button"
                  onClick={() => setMenuPhotoModal(null)}
                  aria-label="Close photo preview"
                  className="inline-flex h-10 w-10 items-center justify-center rounded-lg text-slate-600 hover:bg-slate-100"
                >
                  <X className="h-5 w-5" />
                </button>
              </div>
              <img
                src={menuPhotoModal.url}
                alt={menuPhotoModal.label}
                className="max-h-[75vh] w-full bg-slate-950 object-contain"
              />
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </PublicLayout>
  );
}
