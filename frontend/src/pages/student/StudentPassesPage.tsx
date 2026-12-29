import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { AnimatePresence, motion } from 'framer-motion';
import { QRCodeSVG } from 'qrcode.react';
import {
  Maximize2,
  QrCode,
  RefreshCw,
  RotateCw,
  ShieldCheck,
  Star,
  Ticket,
  X,
  XCircle,
} from 'lucide-react';
import { PublicLayout } from '../../components/layout/Layouts';
import {
  Badge,
  Button,
  Card,
  EmptyState,
  MessoraLogo,
  Skeleton,
  statusBadgeTone,
  Tabs,
  useOnlineStatus,
} from '../../components/ui/Primitives';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { usePageVisible } from '../../hooks/usePageVisible';
import { ApiError, apiRequest } from '../../lib/api';
import { CARD_LIFT_SPRING, SHEET_SPRING, TACTILE_SPRING } from '../../lib/motion';
import { LivePassToken, MealPassItem } from '../../types';

function LivePassTicket({ pass }: { pass: MealPassItem }) {
  const online = useOnlineStatus();
  const visible = usePageVisible();
  const { showToast } = useToast();
  const queryClient = useQueryClient();
  const [countdown, setCountdown] = useState(45);
  const [flipped, setFlipped] = useState(true); // start on QR scan side or flip smoothly to foil collectible front
  const [zoomQr, setZoomQr] = useState(false);

  const { data: liveToken, refetch, isFetching } = useQuery({
    queryKey: ['live-pass-token', pass.id],
    queryFn: () => apiRequest<LivePassToken>(`/student/passes/${pass.id}/live-token`),
    enabled: online && visible && (pass.status === 'RESERVED' || pass.status === 'VERIFIED'),
    refetchInterval: online && visible ? 45_000 : false,
    refetchIntervalInBackground: false,
  });

  useEffect(() => {
    if (liveToken) {
      setCountdown(liveToken.expires_in_seconds);
    }
  }, [liveToken]);

  useEffect(() => {
    const id = setInterval(() => {
      setCountdown((prev) => {
        if (prev <= 1) {
          if (online) refetch();
          return 45;
        }
        return prev - 1;
      });
    }, 1000);
    return () => clearInterval(id);
  }, [online, refetch]);

  const cancelPass = async () => {
    try {
      await apiRequest(`/student/passes/${pass.id}/cancel`, { method: 'POST', body: JSON.stringify({}) });
      showToast('Meal pass cancelled.', 'info');
      queryClient.invalidateQueries({ queryKey: ['student-passes'] });
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Unable to cancel pass', 'error');
    }
  };

  const formattedCode = `${pass.fallback_code.slice(0, 3)} ${pass.fallback_code.slice(3)}`;
  const pct = Math.max(0, Math.min(100, (countdown / 45) * 100));
  const ringRadius = 22;
  const ringCirc = 2 * Math.PI * ringRadius;
  const ringDashOffset = ringCirc * (1 - pct / 100);

  return (
    <div className="mx-auto max-w-md space-y-4">
      <div className="flex justify-center">
        <motion.button
          type="button"
          whileTap={{ scale: 0.96 }}
          transition={TACTILE_SPRING}
          onClick={() => setFlipped((f) => !f)}
          className="inline-flex min-h-[48px] items-center gap-2 rounded-full border border-[#0F3D2E]/20 bg-white px-5 py-2 text-xs font-extrabold text-[#0F3D2E] shadow-sm hover:bg-emerald-50"
        >
          <RotateCw className="h-4 w-4 text-[#15803D]" />
          <span>{flipped ? 'Flip to Collectible Front Card' : 'Flip to Live Scan QR'}</span>
        </motion.button>
      </div>

      {/* Physical 3D Y-Axis Flip Container */}
      <div style={{ perspective: 1200 }}>
        <motion.div
          animate={{ rotateY: flipped ? 180 : 0 }}
          transition={CARD_LIFT_SPRING}
          style={{ transformStyle: 'preserve-3d' }}
          className="relative min-h-[540px]"
        >
          {/* FRONT FACE: Collectible Emerald Foil Pass */}
          <div
            style={{ backfaceVisibility: 'hidden', WebkitBackfaceVisibility: 'hidden' }}
            className="absolute inset-0 overflow-hidden rounded-3xl border border-emerald-400/40 bg-gradient-to-br from-[#0F3D2E] via-[#134E3A] to-[#15803D] p-6 text-white shadow-2xl"
          >
            {/* Holographic diagonal foil shimmer on front face ONLY (never over QR pixels) */}
            {visible && (
              <motion.div
                aria-hidden="true"
                animate={{ x: ['-120%', '220%'] }}
                transition={{ duration: 4.5, repeat: Infinity, repeatDelay: 2.5, ease: 'easeInOut' }}
                className="pointer-events-none absolute inset-y-0 w-1/3 -skew-x-12 bg-gradient-to-r from-transparent via-white/15 to-transparent"
              />
            )}

            <div className="relative z-10 flex h-full flex-col justify-between">
              <div className="flex items-center justify-between gap-2">
                <span className="inline-flex items-center gap-2 rounded-full bg-white/15 px-3 py-1 text-xs font-extrabold text-emerald-100">
                  <span className="relative flex h-2.5 w-2.5">
                    <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-300 opacity-75" />
                    <span className="relative inline-flex h-2.5 w-2.5 rounded-full bg-emerald-400" />
                  </span>
                  Active Now
                </span>
                <Badge tone={pass.entitlement_type === 'SUBSCRIPTION' ? 'indigo' : 'saffron'}>
                  {pass.entitlement_type === 'SUBSCRIPTION' ? 'Monthly Subscription' : 'Single Meal'}
                </Badge>
              </div>

              <div className="my-6 space-y-4 text-center">
                <div className="mx-auto flex h-16 w-16 items-center justify-center rounded-2xl bg-white/15 text-amber-300 backdrop-blur-xs">
                  <Ticket className="h-8 w-8" />
                </div>
                <div>
                  <p className="text-xs font-bold uppercase tracking-widest text-emerald-200">Official Messora Pass</p>
                  <h2 className="mt-1 text-2xl font-extrabold">{pass.mess_name}</h2>
                  <p className="mt-1 text-sm font-semibold text-emerald-100">{pass.mess_area}</p>
                </div>

                <div className="rounded-2xl border border-white/15 bg-white/10 p-4 text-left backdrop-blur-xs">
                  <div className="flex items-center justify-between text-xs text-emerald-100">
                    <span>Diner</span>
                    <strong className="text-sm text-white">{pass.student_name}</strong>
                  </div>
                  <div className="mt-2 flex items-center justify-between text-xs text-emerald-100">
                    <span>Slot &amp; Date</span>
                    <strong className="text-white">
                      {pass.meal_slot} • {pass.meal_date}
                    </strong>
                  </div>
                  <div className="mt-2 flex items-center justify-between text-xs text-emerald-100">
                    <span>Validity</span>
                    <strong className="text-amber-300">Valid till {pass.slot_end_time}</strong>
                  </div>
                </div>
              </div>

              <Button
                type="button"
                className="min-h-[48px] w-full bg-[#F59E0B] font-extrabold text-slate-950 hover:bg-amber-400"
                onClick={() => setFlipped(true)}
              >
                <QrCode className="h-4 w-4" />
                <span>Tap Card to Show Live QR</span>
              </Button>
            </div>
          </div>

          {/* BACK FACE: Dead-Sharp High-Contrast Dynamic QR Token (ZERO Blur / Tilt / Overlay) */}
          <div
            style={{
              transform: 'rotateY(180deg)',
              backfaceVisibility: 'hidden',
              WebkitBackfaceVisibility: 'hidden',
            }}
            className="w-full overflow-hidden rounded-3xl border border-emerald-200 bg-white shadow-xl"
          >
            <div className="flex items-center justify-between border-b border-slate-100 bg-[#FAFBF9] px-5 py-3">
              <Badge tone={pass.entitlement_type === 'SUBSCRIPTION' ? 'indigo' : 'saffron'}>
                {pass.entitlement_type === 'SUBSCRIPTION' ? 'Monthly Subscription' : 'Paid Single Meal'}
              </Badge>
              <Badge tone={statusBadgeTone(pass.status)}>{pass.status}</Badge>
            </div>

            <div className="space-y-4 p-6 text-center">
              <div className="flex items-center justify-center gap-2">
                <MessoraLogo variant="horizontal" surface="light" size="sm" />
              </div>

              <div>
                <h2 className="text-xl font-extrabold text-[#0F3D2E]">{pass.mess_name}</h2>
                <p className="text-xs font-semibold text-slate-600">
                  {pass.meal_slot} • {pass.meal_date} • Valid till {pass.slot_end_time}
                </p>
              </div>

              {/* Dead-sharp QR container (100% opacity, pure white background) */}
              <div className="mx-auto inline-flex flex-col items-center rounded-2xl border border-slate-200 bg-white p-4">
                {!online ? (
                  <div className="flex h-48 w-48 flex-col items-center justify-center rounded-xl bg-amber-50 p-4 text-xs font-semibold text-amber-900">
                    Offline — Reconnect to load live 45s QR token.
                  </div>
                ) : liveToken ? (
                  <QRCodeSVG value={liveToken.qr_payload} size={196} level="M" includeMargin={false} />
                ) : (
                  <div className="h-48 w-48 animate-pulse rounded-xl bg-slate-100" />
                )}

                {/* Countdown Ring + Progress */}
                <div className="mt-3 flex w-full items-center justify-between gap-3 pt-1">
                  <div className="flex items-center gap-2">
                    <svg className="h-8 w-8 -rotate-90" viewBox="0 0 52 52" aria-hidden="true">
                      <circle cx="26" cy="26" r={ringRadius} fill="none" stroke="#E2E8F0" strokeWidth="5" />
                      <circle
                        cx="26"
                        cy="26"
                        r={ringRadius}
                        fill="none"
                        stroke="#15803D"
                        strokeWidth="5"
                        strokeDasharray={ringCirc}
                        strokeDashoffset={ringDashOffset}
                        strokeLinecap="round"
                      />
                    </svg>
                    <span className="text-xs font-bold text-slate-700 tabular-nums">{countdown}s left</span>
                  </div>

                  <button
                    type="button"
                    onClick={() => refetch()}
                    className="inline-flex min-h-[36px] items-center gap-1 rounded-lg px-2 text-xs font-extrabold text-[#15803D] hover:bg-emerald-50"
                  >
                    <RefreshCw className={`h-3.5 w-3.5 ${isFetching ? 'animate-spin' : ''}`} />
                    <span>Refresh</span>
                  </button>
                </div>
              </div>

              <div className="flex flex-wrap justify-center gap-2">
                <Button
                  type="button"
                  variant="outline"
                  className="min-h-[48px] flex-1"
                  onClick={() => setZoomQr(true)}
                  disabled={!liveToken}
                >
                  <Maximize2 className="h-4 w-4 text-[#15803D]" />
                  <span>Fullscreen Scan</span>
                </Button>
                {pass.status === 'RESERVED' && (
                  <Button
                    type="button"
                    variant="ghost"
                    className="min-h-[48px] text-xs text-[#E11D48] hover:bg-red-50"
                    onClick={cancelPass}
                  >
                    <XCircle className="h-4 w-4" />
                    <span>Cancel</span>
                  </Button>
                )}
              </div>

              <div className="rounded-2xl border border-dashed border-emerald-300 bg-emerald-50/50 px-4 py-3">
                <p className="text-[11px] font-bold uppercase tracking-wider text-slate-600">6-Digit Fallback Code</p>
                <p className="mt-0.5 text-3xl font-extrabold tracking-widest text-[#0F3D2E] tabular-nums">{formattedCode}</p>
              </div>
            </div>

            <div className="flex items-center justify-center gap-2 bg-[#0F3D2E] px-4 py-3 text-xs font-bold text-emerald-100">
              <ShieldCheck className="h-4 w-4 text-emerald-400" />
              <span>Rotating live HMAC token (screenshots blocked)</span>
            </div>
          </div>
        </motion.div>
      </div>

      {/* Fullscreen High-Contrast QR Scan Overlay */}
      <AnimatePresence>
        {zoomQr && liveToken && (
          <motion.div
            initial={{ opacity: 0, scale: 0.94 }}
            animate={{ opacity: 1, scale: 1 }}
            exit={{ opacity: 0, scale: 0.95 }}
            transition={SHEET_SPRING}
            className="fixed inset-0 z-[80] flex flex-col items-center justify-center bg-[#0F3D2E] p-6 text-white"
          >
            <p className="text-xs font-bold uppercase tracking-wider text-emerald-300">{pass.mess_name}</p>
            <h3 className="mt-1 text-xl font-extrabold">
              {pass.meal_slot} Pass • {countdown}s
            </h3>
            <div className="mt-5 rounded-3xl bg-white p-6 shadow-2xl">
              <QRCodeSVG value={liveToken.qr_payload} size={260} level="M" includeMargin={false} />
            </div>
            <p className="mt-4 font-mono text-2xl font-extrabold tracking-widest text-amber-300">{formattedCode}</p>
            <Button
              type="button"
              variant="outline"
              className="mt-6 min-h-[48px] min-w-[180px] border-white bg-white text-[#0F3D2E]"
              onClick={() => setZoomQr(false)}
            >
              <X className="h-4 w-4" />
              <span>Close Scan View</span>
            </Button>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

export function StudentPassesPage() {
  const { id } = useParams<{ id?: string }>();
  const { user } = useAuth();
  const [tab, setTab] = useState<'ACTIVE' | 'HISTORY'>('ACTIVE');

  const { data: passes, isLoading } = useQuery({
    queryKey: ['student-passes'],
    queryFn: () => apiRequest<MealPassItem[]>('/student/passes'),
    enabled: user?.role === 'STUDENT',
  });

  const activePasses = (passes || []).filter((p) => p.status === 'RESERVED' || p.status === 'VERIFIED');
  const historyPasses = (passes || []).filter(
    (p) => p.status === 'SERVED' || p.status === 'EXPIRED' || p.status === 'CANCELLED'
  );

  const selectedPass = id ? (passes || []).find((p) => p.id === id) : activePasses[0];

  return (
    <PublicLayout>
      <div className="mx-auto max-w-5xl px-4 py-6 sm:px-6 sm:py-8">
        <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-extrabold text-[#0F3D2E]">Digital Meal Passes</h1>
            <p className="text-sm text-slate-600">
              3D flip pass with live rotating 45-second QR &amp; 6-digit counter fallback code.
            </p>
          </div>
          <Link to="/subscriptions">
            <Button variant="outline" className="min-h-[48px]">
              Claim from Subscriptions
            </Button>
          </Link>
        </div>

        {!user ? (
          <EmptyState
            icon={<Ticket className="h-6 w-6" />}
            title="Sign in to view your Digital Meal Passes"
            description="Your active rotating QR meal passes and dining history live here."
            action={
              <Link to="/login">
                <Button className="min-h-[48px]">Login</Button>
              </Link>
            }
          />
        ) : (
          <div className="space-y-6">
            <Tabs
              value={tab}
              onChange={setTab}
              tabs={[
                { value: 'ACTIVE', label: 'Active Passes', count: activePasses.length },
                { value: 'HISTORY', label: 'Meal History', count: historyPasses.length },
              ]}
            />

            {isLoading ? (
              <Skeleton className="h-96" />
            ) : tab === 'ACTIVE' ? (
              activePasses.length === 0 ? (
                <EmptyState
                  icon={<Ticket className="h-6 w-6" />}
                  title="No active meal passes right now"
                  description="Claim a meal pass from an active subscription or buy a single meal from the marketplace."
                  action={
                    <div className="flex gap-2">
                      <Link to="/subscriptions">
                        <Button className="min-h-[48px]">My Subscriptions</Button>
                      </Link>
                      <Link to="/explore">
                        <Button variant="outline" className="min-h-[48px]">
                          Explore Messes
                        </Button>
                      </Link>
                    </div>
                  }
                />
              ) : (
                <div className="space-y-6">
                  {selectedPass && <LivePassTicket pass={selectedPass} />}
                  {activePasses.length > 1 && (
                    <div className="grid gap-3 sm:grid-cols-2">
                      {activePasses.map((p) => (
                        <Link key={p.id} to={`/passes/${p.id}`}>
                          <Card className="p-4 hover:border-emerald-300">
                            <div className="flex items-center justify-between">
                              <Badge tone={p.entitlement_type === 'SUBSCRIPTION' ? 'indigo' : 'saffron'}>
                                {p.entitlement_type === 'SUBSCRIPTION' ? 'Subscription' : 'Single Meal'}
                              </Badge>
                              <Badge tone={statusBadgeTone(p.status)}>{p.status}</Badge>
                            </div>
                            <p className="mt-2 font-bold text-slate-900">
                              {p.mess_name} • {p.meal_slot}
                            </p>
                            <p className="text-xs text-slate-500 tabular-nums">
                              {p.meal_date} • Code {p.fallback_code}
                            </p>
                          </Card>
                        </Link>
                      ))}
                    </div>
                  )}
                </div>
              )
            ) : historyPasses.length === 0 ? (
              <EmptyState title="No meal history yet" description="Completed, expired, and cancelled passes will appear here." />
            ) : (
              <div className="space-y-3">
                {historyPasses.map((p) => (
                  <Card key={p.id} className="flex flex-wrap items-center justify-between gap-3 p-4">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge tone={p.entitlement_type === 'SUBSCRIPTION' ? 'indigo' : 'saffron'}>
                          {p.entitlement_type === 'SUBSCRIPTION' ? 'Subscription' : 'Single Meal'}
                        </Badge>
                        <Badge tone={statusBadgeTone(p.status)}>{p.status}</Badge>
                      </div>
                      <p className="mt-1.5 font-bold text-slate-900">
                        {p.mess_name} — {p.meal_slot}
                      </p>
                      <p className="text-xs text-slate-500 tabular-nums">
                        Date: {p.meal_date}
                        {p.served_at ? ` • Served at ${new Date(p.served_at).toLocaleTimeString()}` : ''}
                      </p>
                    </div>
                    {p.status === 'SERVED' && (
                      <Link to={`/mess/${p.mess_slug}#reviews`}>
                        <Button variant="outline" className="min-h-[44px] text-xs">
                          <Star className="h-3.5 w-3.5 fill-amber-400 text-amber-400" />
                          <span>Rate This Mess</span>
                        </Button>
                      </Link>
                    )}
                  </Card>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </PublicLayout>
  );
}
