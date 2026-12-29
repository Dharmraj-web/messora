import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { motion } from 'framer-motion';
import { GitCompare, MapPin, ShieldCheck, Star, Utensils } from 'lucide-react';
import { useToast } from '../../context/ToastContext';
import { getCompareIds, toggleCompareId } from '../../lib/compare';
import { KineticCard, TACTILE_SPRING } from '../../lib/motion';
import { MarketplaceMessCard } from '../../types';
import { Badge, Card, FoodFallbackImage } from '../ui/Primitives';

export function MessCard({ mess, index = 0 }: { mess: MarketplaceMessCard; index?: number }) {
  const { showToast } = useToast();
  const [selectedIds, setSelectedIds] = useState<string[]>(() => getCompareIds());

  useEffect(() => {
    const onChange = () => setSelectedIds(getCompareIds());
    window.addEventListener('messora-compare-change', onChange);
    return () => window.removeEventListener('messora-compare-change', onChange);
  }, []);

  const isCompared = selectedIds.includes(mess.id);
  const isMomApproved = mess.rating_count > 0 && Number(mess.rating_avg) >= 4.2;

  const formatDistance = (km: number) => {
    if (km < 1) return `${Math.max(50, Math.round(km * 1000))}m away`;
    return `${km.toFixed(1)} km away`;
  };

  const handleToggleCompare = (e: React.MouseEvent) => {
    e.preventDefault();
    e.stopPropagation();
    const res = toggleCompareId(mess.id);
    if (res.limitReached) {
      showToast('Compare limit is 3 messes — pick your 3-way food battle wisely!', 'warning');
      return;
    }
    setSelectedIds(res.ids);
    showToast(res.added ? `${mess.name} added to battle` : `${mess.name} removed from compare`, 'info');
  };

  return (
    <Link to={`/mess/${mess.slug}`} className="group block h-full">
      <KineticCard index={index} className="h-full">
        <Card className="flex h-full flex-col overflow-hidden rounded-2xl border border-[#0F3D2E]/10 bg-white shadow-sm transition-shadow duration-200 group-hover:border-[#15803D]/40 group-hover:shadow-lg">
          <div className="relative aspect-[16/10] w-full overflow-hidden">
            <FoodFallbackImage
              src={mess.cover_photo_url}
              alt={mess.name}
              className="h-full w-full object-cover transition duration-300 group-hover:scale-105"
            />
            <div className="absolute left-3 top-3 flex flex-wrap items-center gap-1.5">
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
                {mess.live_kitchen_label || (mess.is_open ? 'Open Now' : 'Closed')}
              </Badge>
              {mess.is_pro && (
                <span className="inline-flex items-center gap-1 rounded-full bg-[#0F3D2E] px-2.5 py-0.5 text-[11px] font-extrabold text-white shadow-sm">
                  👑 Verified Pro
                </span>
              )}
              {isMomApproved && (
                <span className="inline-flex items-center rounded-full bg-[#F59E0B] px-2.5 py-0.5 text-[11px] font-extrabold text-slate-950 shadow-sm">
                  Mom-approved (almost) 👑
                </span>
              )}
            </div>
            <div className="absolute right-3 top-3">
              {mess.rating_count > 0 ? (
                <span className="inline-flex items-center gap-1 rounded-full bg-white/95 px-2.5 py-1 text-xs font-extrabold text-[#1E293B] shadow-sm backdrop-blur-xs tabular-nums">
                  <Star className="h-3.5 w-3.5 fill-[#F59E0B] text-[#F59E0B]" />
                  {Number(mess.rating_avg).toFixed(1)} ({mess.rating_count})
                </span>
              ) : (
                <span className="inline-flex items-center rounded-full bg-white/95 px-2.5 py-1 text-xs font-extrabold text-[#15803D] shadow-sm">
                  Fresh Kitchen ✨
                </span>
              )}
            </div>
          </div>

          <div className="flex flex-1 flex-col justify-between space-y-3 p-4">
            <div className="space-y-3">
              <div>
                <div className="flex items-start justify-between gap-2">
                  <h3 className="text-base font-extrabold text-[#0F3D2E] group-hover:text-[#15803D]">{mess.name}</h3>
                  {mess.distance_km != null && (
                    <span className="shrink-0 rounded-full bg-emerald-50 px-2.5 py-0.5 text-[11px] font-bold text-[#0F3D2E] tabular-nums">
                      {formatDistance(mess.distance_km)}
                    </span>
                  )}
                </div>
                <p className="mt-1 flex items-center gap-1 text-xs font-medium text-slate-600">
                  <MapPin className="h-3.5 w-3.5 shrink-0 text-[#15803D]" />
                  <span className="truncate">
                    {mess.area}, {mess.city}
                  </span>
                </p>
              </div>

              {mess.today_menu_preview.length > 0 && (
                <div className="rounded-xl border border-slate-100 bg-[#FAFBF9] px-3 py-2 text-xs text-slate-700">
                  <p className="mb-0.5 flex items-center gap-1 font-bold text-[#0F3D2E]">
                    <Utensils className="h-3 w-3 text-[#15803D]" />
                    Today&apos;s Menu
                  </p>
                  <p className="line-clamp-2">{mess.today_menu_preview.join(' • ')}</p>
                </div>
              )}

              <div className="rounded-xl bg-slate-50 px-3 py-2 text-xs font-bold text-[#1E293B] tabular-nums">
                {mess.has_subscriptions && mess.min_subscription_price != null
                  ? `Monthly Pass: ₹${Number(mess.min_subscription_price).toFixed(0)}`
                  : 'Flexible Plans'}
                {' • '}
                {mess.has_individual_meals && mess.min_individual_price != null
                  ? `Single Meal: ₹${Number(mess.min_individual_price).toFixed(0)}`
                  : 'Subscription Only'}
              </div>
            </div>

            <div className="space-y-2.5 pt-1">
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="rounded-md bg-emerald-50 px-2 py-0.5 text-[11px] font-bold text-[#0F3D2E]">
                  {(mess.diet_summary || mess.category).replace('_', ' ')}
                </span>
                <span className="inline-flex items-center gap-1 rounded-md bg-slate-100 px-2 py-0.5 text-[11px] font-bold text-slate-700">
                  <ShieldCheck className="h-3 w-3 text-[#15803D]" />
                  {mess.trust_score != null ? `Trust Score: ${Number(mess.trust_score).toFixed(0)}%` : 'Trust: New Mess'}
                </span>
                <span className="rounded-md bg-amber-50 px-2 py-0.5 text-[11px] font-bold text-amber-900">
                  No Ghosting Policy
                </span>
              </div>

              <div className="flex items-center gap-2 border-t border-slate-100 pt-2.5">
                <span className="inline-flex min-h-[44px] flex-1 items-center justify-center rounded-xl bg-[#15803D] px-3 text-xs font-extrabold text-white transition group-hover:bg-[#0F3D2E]">
                  View Menu &amp; Subscribe
                </span>
                <motion.button
                  type="button"
                  whileTap={{ scale: 0.93 }}
                  transition={TACTILE_SPRING}
                  aria-pressed={isCompared}
                  onClick={handleToggleCompare}
                  className={`inline-flex min-h-[44px] items-center gap-1 rounded-xl border px-3 py-1 text-xs font-bold transition ${
                    isCompared
                      ? 'border-[#15803D] bg-[#0F3D2E] text-white'
                      : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'
                  }`}
                >
                  <GitCompare className="h-3.5 w-3.5" />
                  <span>{isCompared ? 'Picked' : 'Compare'}</span>
                </motion.button>
              </div>
            </div>
          </div>
        </Card>
      </KineticCard>
    </Link>
  );
}
