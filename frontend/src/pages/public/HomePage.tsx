import React, { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { AnimatePresence, motion } from 'framer-motion';
import {
  ArrowRight,
  CalendarCheck2,
  CheckCircle2,
  Clock,
  Moon,
  Search,
  ShieldCheck,
  Sparkles,
  Star,
  Sun,
  Ticket,
  Utensils,
  Wallet,
  X,
} from 'lucide-react';
import { PublicLayout } from '../../components/layout/Layouts';
import { MessCard } from '../../components/marketplace/MessCard';
import { Badge, Button, Card, EmptyState, Skeleton, useOnlineStatus } from '../../components/ui/Primitives';
import { useAuth } from '../../context/AuthContext';
import { usePageVisible } from '../../hooks/usePageVisible';
import { apiRequest, resolveAssetUrl } from '../../lib/api';
import {
  AnimatedCounter,
  CARD_LIFT_SPRING,
  LiquidProgress,
  MagneticButton,
  SHEET_SPRING,
  SteamWisp,
  TACTILE_SPRING,
} from '../../lib/motion';
import { DailyMenu, MarketplaceMessCard, StudentBudgetSummary } from '../../types';

interface TodayMenuResponse {
  mess_id: string;
  mess_name: string;
  menu_date: string;
  morning: DailyMenu | null;
  evening: DailyMenu | null;
}

export function HomePage() {
  const { user } = useAuth();
  const visible = usePageVisible();
  const [city, setCity] = useState('Shirpur');
  const online = useOnlineStatus();
  const [searchText, setSearchText] = useState('');
  const [quickFilter, setQuickFilter] = useState<'ALL' | 'VEG' | 'UNDER_2500' | 'OPEN' | 'TOP_RATED'>('ALL');
  const [dalSession, setDalSession] = useState<'MORNING' | 'EVENING'>(() =>
    new Date().getHours() < 15 ? 'MORNING' : 'EVENING'
  );
  const [menuLightbox, setMenuLightbox] = useState<{ url: string; label: string } | null>(null);
  const navigate = useNavigate();

  const qs = new URLSearchParams({
    ...(city ? { city } : {}),
    ...(quickFilter === 'VEG' ? { diet_type: 'VEG' } : {}),
    ...(quickFilter === 'UNDER_2500' ? { purchase_type: 'SUBSCRIPTION', max_price: '2500' } : {}),
    ...(quickFilter === 'OPEN' ? { only_open: 'true' } : {}),
    ...(quickFilter === 'TOP_RATED' ? { min_rating: '4' } : {}),
  }).toString();

  const { data: messes, isLoading } = useQuery({
    queryKey: ['public-messes-home', qs],
    queryFn: () =>
      apiRequest<MarketplaceMessCard[]>(`/marketplace/messes${qs ? `?${qs}` : ''}`, { skipAuth: true }),
  });

  const featuredMess = (messes || []).find((m) => m.is_open) || (messes || [])[0];
  const { data: todayMenu } = useQuery({
    queryKey: ['home-featured-menu', featuredMess?.id],
    queryFn: () => apiRequest<TodayMenuResponse>(`/messes/${featuredMess!.id}/menu/today`, { skipAuth: true }),
    enabled: Boolean(featuredMess?.id),
  });

  const currentMonth = new Date().toISOString().slice(0, 7);
  const { data: budget } = useQuery({
    queryKey: ['home-student-budget', currentMonth],
    queryFn: () => apiRequest<StudentBudgetSummary>(`/student/budget?month=${currentMonth}`),
    enabled: user?.role === 'STUDENT',
  });

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    const params = new URLSearchParams();
    if (searchText.trim()) params.set('q', searchText.trim());
    if (city) params.set('city', city);
    navigate(`/explore?${params.toString()}`);
  };

  const activeSessionMenu = dalSession === 'MORNING' ? todayMenu?.morning : todayMenu?.evening;
  const dishChips = (activeSessionMenu?.dishes_text || activeSessionMenu?.items_summary || '')
    .split(',')
    .map((s) => s.trim())
    .filter(Boolean);

  const budgetPct = Math.min(100, Math.round(budget?.percent_used || 0));
  const walletCryingLabel =
    budgetPct > 90
      ? 'Maggi emergency! 😭'
      : budgetPct >= 70
      ? 'Careful bro 🫠'
      : 'Low 😎';

  return (
    <PublicLayout city={city || 'All Cities'} onCityChange={setCity}>
      {/* Living Hero Banner */}
      <section className="mx-auto max-w-7xl px-4 pt-5 sm:px-6 sm:pt-7">
        <div className="relative overflow-hidden rounded-3xl border border-[#0F3D2E]/10 bg-gradient-to-br from-[#0F3D2E] via-[#134E3A] to-[#15803D] p-6 text-white shadow-xl sm:p-10">
          {/* Ambient floating Shirpur food SVG motifs */}
          <div aria-hidden="true" className="pointer-events-none absolute inset-0 overflow-hidden opacity-25">
            <motion.svg
              viewBox="0 0 64 64"
              animate={visible ? { y: [-6, 8, -6], rotate: [-4, 5, -4] } : { y: 0 }}
              transition={{ duration: 5.5, repeat: visible ? Infinity : 0, ease: 'easeInOut' }}
              className="absolute right-8 top-4 hidden h-16 w-16 text-amber-200 sm:block"
              fill="currentColor"
            >
              <circle cx="32" cy="32" r="24" opacity="0.35" />
              <circle cx="24" cy="24" r="3" />
              <circle cx="38" cy="28" r="2.5" />
              <circle cx="30" cy="40" r="3" />
            </motion.svg>
            <motion.svg
              viewBox="0 0 48 48"
              animate={visible ? { y: [8, -7, 8], rotate: [5, -6, 5] } : { y: 0 }}
              transition={{ duration: 6.2, repeat: visible ? Infinity : 0, ease: 'easeInOut' }}
              className="absolute bottom-4 left-1/2 hidden h-12 w-12 text-emerald-200 md:block"
              fill="none"
              stroke="currentColor"
              strokeWidth="2.5"
            >
              <path d="M14 28c6-12 18-16 22-14-2 10-8 18-22 14Z" />
              <path d="M36 14c2-3 4-4 6-4" strokeLinecap="round" />
            </motion.svg>
          </div>

          <div className="relative z-10 grid items-center gap-8 lg:grid-cols-12">
            <div className="space-y-5 lg:col-span-7">
              <div className="inline-flex items-center gap-2 rounded-full bg-white/15 px-3.5 py-1.5 text-xs font-extrabold text-amber-300 backdrop-blur-xs">
                <Sparkles className="h-3.5 w-3.5" />
                <span>
                  {messes && messes.length > 0
                    ? `${messes.length} Approved Mess${messes.length > 1 ? 'es' : ''} in ${city || 'Shirpur'} • Zero Login Browse`
                    : 'Transparent Mess OS • Zero Login Browse'}
                </span>
              </div>

              <div className="flex items-end gap-3">
                <h1 className="text-3xl font-extrabold tracking-tight sm:text-5xl sm:leading-[1.1]">
                  Still eating hostel Maggi? <span className="text-amber-300">Let us fix that!</span>
                </h1>
                <SteamWisp className="mb-1 hidden shrink-0 sm:flex" />
              </div>

              <p className="max-w-2xl text-sm text-emerald-50/90 sm:text-base">
                Compare approved messes across {city || 'Shirpur'}, grab hot single meals without lock-in, or subscribe
                with transparent No Ghosting policies.
              </p>

              {/* Search Bar + Magnetic Button */}
              <form
                onSubmit={handleSearch}
                className="flex flex-col gap-2 rounded-2xl bg-white p-2 text-[#1E293B] shadow-md sm:flex-row sm:items-center"
              >
                <div className="flex flex-1 items-center gap-2.5 px-3">
                  <Search className="h-5 w-5 shrink-0 text-slate-400" />
                  <input
                    type="text"
                    value={searchText}
                    onChange={(e) => setSearchText(e.target.value)}
                    placeholder="Search mess name, SVKM Gate, Unlimited Roti..."
                    className="min-h-[44px] w-full bg-transparent text-base text-[#1E293B] placeholder:text-slate-400 focus:outline-none"
                  />
                </div>
                <MagneticButton>
                  <Button
                    type="submit"
                    className="min-h-[48px] w-full shrink-0 bg-[#15803D] px-6 text-white hover:bg-[#0F3D2E] sm:w-auto"
                  >
                    <span>Find Messes Near Me</span>
                    <ArrowRight className="h-4 w-4" />
                  </Button>
                </MagneticButton>
              </form>

              <div className="flex flex-wrap items-center gap-4 text-xs font-bold text-emerald-100 sm:text-sm">
                <span className="inline-flex items-center gap-1.5">
                  <CheckCircle2 className="h-4 w-4 text-amber-300" />
                  Verified Messes Only
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <ShieldCheck className="h-4 w-4 text-amber-300" />
                  No Bribes Trust Score
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <Star className="h-4 w-4 text-amber-300" />
                  Single Meal + Monthly
                </span>
              </div>
            </div>

            {/* Appetizing Thali Card */}
            <div className="lg:col-span-5">
              <motion.div
                initial={{ opacity: 0, scale: 0.96 }}
                animate={{ opacity: 1, scale: 1 }}
                transition={CARD_LIFT_SPRING}
                className="relative h-60 overflow-hidden rounded-2xl border border-white/20 shadow-xl sm:h-72"
              >
                <img
                  src="https://images.unsplash.com/photo-1546833999-b9f581a1996d?auto=format&fit=crop&w=1000&q=80"
                  alt="Homestyle Indian Thali in Shirpur"
                  className="h-full w-full object-cover"
                />
                <div className="absolute inset-0 bg-gradient-to-t from-[#0F3D2E]/90 via-transparent to-transparent" />
                <div className="absolute bottom-4 left-4 right-4">
                  <div className="flex items-center justify-between gap-2">
                    <span className="inline-block rounded-full bg-[#F59E0B] px-3 py-0.5 text-[11px] font-extrabold uppercase tracking-wide text-slate-950">
                      Mom-approved (almost) 👑
                    </span>
                    <SteamWisp />
                  </div>
                  <p className="mt-1.5 text-lg font-extrabold text-white">Real Dal, Sabzi &amp; Hot Rotis</p>
                  <p className="text-xs text-emerald-100">
                    Skip soggy canteen samosas — verify live menus before you walk in.
                  </p>
                </div>
              </motion.div>
            </div>
          </div>
        </div>
      </section>

      {/* Pill Filters with Shared-Element Gliding Pill */}
      <section className="mx-auto max-w-7xl px-4 pt-5 sm:px-6">
        <div className="flex flex-wrap items-center gap-2">
          {[
            { key: 'ALL', label: 'All Messes 🍛' },
            { key: 'VEG', label: 'Veg Only 🥦' },
            { key: 'UNDER_2500', label: 'Under ₹2,500' },
            { key: 'OPEN', label: 'Open Now ⏰' },
            { key: 'TOP_RATED', label: 'Top Rated ★' },
          ].map((pill) => {
            const active = quickFilter === pill.key;
            return (
              <motion.button
                key={pill.key}
                type="button"
                whileTap={{ scale: 0.95 }}
                onClick={() => setQuickFilter(pill.key as typeof quickFilter)}
                className={`relative min-h-[48px] rounded-full border px-4 py-1.5 text-xs font-extrabold transition-colors sm:min-h-[42px] sm:text-sm ${
                  active ? 'border-[#15803D] text-white' : 'border-[#0F3D2E]/15 bg-white text-[#1E293B] hover:border-[#15803D]'
                }`}
              >
                {active && (
                  <motion.span
                    layoutId="homeQuickPill"
                    transition={TACTILE_SPRING}
                    className="absolute inset-0 rounded-full bg-[#0F3D2E] shadow-sm"
                  />
                )}
                <span className="relative z-10">{pill.label}</span>
              </motion.button>
            );
          })}
        </div>
      </section>

      {/* Animated Today's Dal & Drama + Liquid Budget Gauge */}
      <section className="mx-auto max-w-7xl px-4 pt-6 sm:px-6">
        <div className="grid gap-5 lg:grid-cols-12">
          {/* Today's Dal & Drama Card with 3D Flip / Cross-Slide Session Switch */}
          <Card className="flex flex-col justify-between overflow-hidden rounded-2xl border border-[#0F3D2E]/10 bg-white p-5 shadow-sm lg:col-span-7">
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <Badge tone="amber">Today&apos;s Dal &amp; Drama</Badge>
                  <h2 className="mt-1.5 text-lg font-extrabold text-[#0F3D2E]">
                    {featuredMess ? `Live Kitchen: ${featuredMess.name}` : "Today's Live Kitchen Menu"}
                  </h2>
                </div>
                <div className="inline-flex rounded-xl border border-slate-200 bg-[#FAFBF9] p-1">
                  {[
                    { key: 'MORNING' as const, label: 'Morning / Lunch', icon: <Sun className="h-3.5 w-3.5" /> },
                    { key: 'EVENING' as const, label: 'Evening / Dinner', icon: <Moon className="h-3.5 w-3.5" /> },
                  ].map((s) => {
                    const active = dalSession === s.key;
                    return (
                      <button
                        key={s.key}
                        type="button"
                        onClick={() => setDalSession(s.key)}
                        className={`relative inline-flex min-h-[48px] items-center gap-1 rounded-lg px-3 text-xs font-extrabold sm:min-h-[40px] ${
                          active ? 'text-white' : 'text-slate-600'
                        }`}
                      >
                        {active && (
                          <motion.span
                            layoutId="homeDalToggle"
                            transition={TACTILE_SPRING}
                            className="absolute inset-0 rounded-lg bg-[#0F3D2E]"
                          />
                        )}
                        <span className="relative z-10">{s.icon}</span>
                        <span className="relative z-10">{s.label}</span>
                      </button>
                    );
                  })}
                </div>
              </div>

              <div style={{ perspective: 900 }}>
                <AnimatePresence mode="wait">
                  <motion.div
                    key={dalSession}
                    initial={{ opacity: 0, rotateX: -12, y: 8 }}
                    animate={{ opacity: 1, rotateX: 0, y: 0 }}
                    exit={{ opacity: 0, rotateX: 12, y: -8 }}
                    transition={CARD_LIFT_SPRING}
                  >
                    {activeSessionMenu ? (
                      <div className="flex flex-col gap-4 rounded-2xl border border-emerald-100 bg-[#FAFBF9] p-4 sm:flex-row sm:items-center">
                        {activeSessionMenu.photo_url && (
                          <motion.button
                            type="button"
                            layoutId={`menu-photo-${featuredMess?.id}-${dalSession}`}
                            whileTap={{ scale: 0.96 }}
                            onClick={() =>
                              setMenuLightbox({
                                url: resolveAssetUrl(activeSessionMenu.photo_url)!,
                                label: `${featuredMess?.name || 'Kitchen'} — ${dalSession}`,
                              })
                            }
                            className="shrink-0 overflow-hidden rounded-xl border border-slate-200"
                          >
                            <img
                              src={resolveAssetUrl(activeSessionMenu.photo_url)}
                              alt={`${dalSession} menu`}
                              className="h-24 w-full object-cover sm:w-28"
                            />
                          </motion.button>
                        )}
                        <div className="flex-1 space-y-2">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <span className="text-xs font-extrabold uppercase tracking-wide text-[#15803D]">
                              {dalSession === 'MORNING' ? 'Morning / Lunch Menu' : 'Evening / Dinner Menu'}
                            </span>
                            {activeSessionMenu.opening_time && activeSessionMenu.closing_time && (
                              <span className="inline-flex items-center gap-1 text-xs font-bold text-[#0F3D2E] tabular-nums">
                                <Clock className="h-3.5 w-3.5 text-[#15803D]" />
                                {activeSessionMenu.opening_time} – {activeSessionMenu.closing_time}
                              </span>
                            )}
                          </div>
                          <div className="flex flex-wrap gap-1.5">
                            {dishChips.map((dish, idx) => (
                              <motion.span
                                key={dish + idx}
                                initial={{ opacity: 0, y: 6 }}
                                animate={{ opacity: 1, y: 0 }}
                                transition={{ delay: idx * 0.04, ...TACTILE_SPRING }}
                                className="rounded-lg border border-emerald-200 bg-white px-2.5 py-1 text-xs font-bold text-[#0F3D2E]"
                              >
                                {dish}
                              </motion.span>
                            ))}
                          </div>
                        </div>
                      </div>
                    ) : (
                      <p className="rounded-xl bg-[#FAFBF9] p-4 text-sm text-slate-600">
                        {featuredMess
                          ? `No ${dalSession.toLowerCase()} broadcast posted yet — tap below to view ${featuredMess.name}'s full menu.`
                          : 'Browse approved messes below to check live kitchen broadcasts.'}
                      </p>
                    )}
                  </motion.div>
                </AnimatePresence>
              </div>
            </div>

            <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-3">
              <span className="text-xs font-semibold text-amber-800">
                Warning: May induce heavy post-lunch nap 😴
              </span>
              {featuredMess && (
                <Link
                  to={`/mess/${featuredMess.slug}`}
                  className="text-xs font-extrabold text-[#15803D] hover:underline"
                >
                  Open {featuredMess.name} →
                </Link>
              )}
            </div>
          </Card>

          {/* Fluid Student Food Budget Gauge */}
          <Card className="flex flex-col justify-between rounded-2xl border border-[#0F3D2E]/10 bg-white p-5 shadow-sm lg:col-span-5">
            {user?.role === 'STUDENT' && budget ? (
              <>
                <div className="space-y-3">
                  <div className="flex items-center justify-between gap-2">
                    <span className="inline-flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wide text-[#0F3D2E]">
                      <Wallet className="h-4 w-4 text-[#15803D]" />
                      <span>Monthly Food Budget</span>
                    </span>
                    <Badge tone={budgetPct > 90 ? 'crimson' : budgetPct >= 70 ? 'amber' : 'emerald'}>
                      Wallet Crying: {walletCryingLabel}
                    </Badge>
                  </div>

                  <div className="flex items-baseline justify-between">
                    <p className="text-2xl font-extrabold text-[#0F3D2E]">
                      <AnimatedCounter value={budget.total_spent} prefix="₹" />
                      <span className="ml-1 text-sm font-semibold text-slate-500">
                        {budget.has_budget
                          ? `/ ₹${budget.budget_amount.toFixed(0)}`
                          : 'spent this month'}
                      </span>
                    </p>
                    {budget.has_budget && (
                      <span className="text-xs font-extrabold text-[#15803D] tabular-nums">{budgetPct}% used</span>
                    )}
                  </div>

                  <LiquidProgress percent={budget.has_budget ? budgetPct : 25} />
                  <p className="text-xs text-slate-600">
                    Messora verified: <AnimatedCounter value={budget.subscription_spent + budget.individual_meal_spent} prefix="₹" /> • Manual chai/snacks:{' '}
                    <AnimatedCounter value={budget.manual_spent} prefix="₹" />
                  </p>
                </div>

                <Link to="/budget" className="mt-4 block">
                  <Button variant="outline" className="min-h-[48px] w-full">
                    <Wallet className="h-4 w-4 text-[#15803D]" />
                    <span>Open Food Budget Tracker</span>
                  </Button>
                </Link>
              </>
            ) : (
              <>
                <div className="space-y-2">
                  <Badge tone="emerald">Wallet Crying Level: Low 😎</Badge>
                  <h3 className="text-lg font-extrabold text-[#0F3D2E]">Track Mess + Chai Expenses</h3>
                  <p className="text-sm text-slate-600">
                    Log in as a student to combine your verified Messora subscriptions, single meals, and daily hostel
                    snacks inside one liquid budget gauge.
                  </p>
                </div>
                <div className="mt-4 flex flex-wrap gap-2">
                  <Link to={user?.role === 'STUDENT' ? '/budget' : '/login'} className="flex-1">
                    <Button className="min-h-[48px] w-full">
                      {user?.role === 'STUDENT' ? 'Open Budget' : 'Student Login'}
                    </Button>
                  </Link>
                  <Link to="/compare">
                    <Button variant="outline" className="min-h-[48px]">
                      Compare 3 Messes
                    </Button>
                  </Link>
                </div>
              </>
            )}
          </Card>
        </div>
      </section>

      {/* Quick Action Cards */}
      <section className="mx-auto max-w-7xl px-4 pt-6 sm:px-6">
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <Link
            to="/explore?purchase_type=SUBSCRIPTION"
            className="flex min-h-[68px] items-center gap-3 rounded-2xl border border-indigo-200 bg-indigo-50/70 p-3.5 transition hover:bg-indigo-100/70"
          >
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[#4338CA] text-white">
              <CalendarCheck2 className="h-5 w-5" />
            </div>
            <div>
              <p className="text-sm font-bold text-[#1E293B]">Subscriptions</p>
              <p className="text-xs text-slate-600">Monthly &amp; flex packs</p>
            </div>
          </Link>

          <Link
            to="/explore?purchase_type=INDIVIDUAL"
            className="flex min-h-[68px] items-center gap-3 rounded-2xl border border-orange-200 bg-orange-50/70 p-3.5 transition hover:bg-orange-100/70"
          >
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[#C2410C] text-white">
              <Utensils className="h-5 w-5" />
            </div>
            <div>
              <p className="text-sm font-bold text-[#1E293B]">Single Meal</p>
              <p className="text-xs text-slate-600">Zero commitment</p>
            </div>
          </Link>

          <Link
            to="/passes"
            className="flex min-h-[68px] items-center gap-3 rounded-2xl border border-emerald-200 bg-emerald-50/70 p-3.5 transition hover:bg-emerald-100/70"
          >
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[#15803D] text-white">
              <Ticket className="h-5 w-5" />
            </div>
            <div>
              <p className="text-sm font-bold text-[#1E293B]">Digital Pass</p>
              <p className="text-xs text-slate-600">3D Flip QR thali pass</p>
            </div>
          </Link>

          <Link
            to="/compare"
            className="flex min-h-[68px] items-center gap-3 rounded-2xl border border-amber-200 bg-amber-50/70 p-3.5 transition hover:bg-amber-100/70"
          >
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[#F59E0B] text-slate-950">
              <Star className="h-5 w-5" />
            </div>
            <div>
              <p className="text-sm font-bold text-[#1E293B]">Mess Battle</p>
              <p className="text-xs text-slate-600">Compare up to 3</p>
            </div>
          </Link>
        </div>
      </section>

      {/* Nearby Verified Messes */}
      <section className="mx-auto max-w-7xl px-4 py-8 sm:px-6 sm:py-10">
        <div className="mb-5 flex items-center justify-between gap-4">
          <div>
            <h2 className="text-xl font-extrabold text-[#0F3D2E] sm:text-2xl">
              Approved Messes Near You {city ? `in ${city}` : ''}
            </h2>
            <p className="text-sm text-slate-600">
              Clear monthly &amp; single-meal pricing with transparent Trust Scores.
            </p>
            {!online && (
              <Badge tone="amber" className="mt-2">
                Showing last saved menus
              </Badge>
            )}
          </div>
          <Link
            to="/explore"
            className="inline-flex min-h-[44px] items-center gap-1 text-sm font-extrabold text-[#15803D] hover:underline"
          >
            <span>Explore Map &amp; Filters</span>
            <ArrowRight className="h-4 w-4" />
          </Link>
        </div>

        {isLoading ? (
          <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            <Skeleton className="h-80" />
            <Skeleton className="h-80" />
            <Skeleton className="h-80" />
          </div>
        ) : !messes || messes.length === 0 ? (
          <EmptyState
            icon={<Utensils className="h-6 w-6" />}
            title={`No approved messes listed in ${city || 'this city'} yet`}
            description="Own a mess or tiffin kitchen here? Register your mess in 4 quick steps or switch cities above."
            action={
              <Link to="/register-mess">
                <Button className="min-h-[48px]">Register Your Mess</Button>
              </Link>
            }
          />
        ) : (
          <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {(messes || []).map((mess, idx) => (
              <MessCard key={mess.id} mess={mess} index={idx} />
            ))}
          </div>
        )}

        {/* Mess Owner CTA Banner */}
        <Card className="mt-10 flex flex-col items-start justify-between gap-4 rounded-2xl border-[#0F3D2E]/10 bg-[#0F3D2E] p-6 text-white sm:flex-row sm:items-center sm:p-8">
          <div>
            <h3 className="text-xl font-extrabold">Run a Mess or Tiffin Service in {city || 'Your City'}?</h3>
            <p className="mt-1 max-w-xl text-sm text-emerald-100/90">
              Broadcast today&apos;s menu, track The Chapati Calculator demand, automate UPI/Cash approvals, and eliminate
              paper registers.
            </p>
          </div>
          <Link to="/register-mess" className="shrink-0">
            <Button className="min-h-[48px] bg-[#15803D] px-6 text-white hover:bg-[#1E8E5A]">
              Register Your Mess
            </Button>
          </Link>
        </Card>
      </section>

      {/* Drag-down-to-dismiss Food Photo Lightbox */}
      <AnimatePresence>
        {menuLightbox && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={() => setMenuLightbox(null)}
            className="fixed inset-0 z-[80] flex items-center justify-center bg-black/80 p-4 backdrop-blur-sm"
          >
            <motion.div
              layoutId={`menu-photo-${featuredMess?.id}-${dalSession}`}
              drag="y"
              dragConstraints={{ top: -80, bottom: 200 }}
              dragElastic={0.35}
              onDragEnd={(_, info) => {
                if (Math.abs(info.offset.y) > 90) setMenuLightbox(null);
              }}
              transition={SHEET_SPRING}
              onClick={(e) => e.stopPropagation()}
              className="relative max-w-xl overflow-hidden rounded-3xl bg-white p-3 shadow-2xl"
            >
              <img src={menuLightbox.url} alt={menuLightbox.label} className="max-h-[75vh] w-full rounded-2xl object-contain" />
              <div className="mt-2 flex items-center justify-between px-2 py-1 text-xs font-bold text-[#0F3D2E]">
                <span>{menuLightbox.label} (drag down to close)</span>
                <button
                  type="button"
                  onClick={() => setMenuLightbox(null)}
                  className="inline-flex h-10 w-10 items-center justify-center rounded-xl bg-slate-100 text-slate-700"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </PublicLayout>
  );
}
