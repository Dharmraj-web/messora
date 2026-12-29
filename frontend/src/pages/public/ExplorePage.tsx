import { useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { AnimatePresence, motion } from 'framer-motion';
import {
  ExternalLink,
  GitCompare,
  LayoutList,
  LocateFixed,
  Map as MapIcon,
  MapPin,
  RotateCcw,
  Search,
  SlidersHorizontal,
  Star,
} from 'lucide-react';
import { PublicLayout } from '../../components/layout/Layouts';
import { MessCard } from '../../components/marketplace/MessCard';
import { MessLeafletMap } from '../../components/marketplace/MessLeafletMap';
import {
  Badge,
  Button,
  Card,
  EmptyState,
  Select,
  Skeleton,
  Toggle,
  useOnlineStatus,
} from '../../components/ui/Primitives';
import { useToast } from '../../context/ToastContext';
import { apiRequest } from '../../lib/api';
import { getCompareIds } from '../../lib/compare';
import { CARD_LIFT_SPRING, TACTILE_SPRING } from '../../lib/motion';
import { MarketplaceMessCard } from '../../types';

const SHIRPUR_AREAS = [
  { label: 'All Shirpur Areas', area: '' },
  { label: 'Karwand Naka', area: 'Karwand Naka', lat: 21.3518, lng: 74.8805 },
  { label: 'SVKM / NMIMS Gate', area: 'SVKM', lat: 21.3562, lng: 74.876 },
  { label: 'Nimzari Road', area: 'Nimzari', lat: 21.3489, lng: 74.8842 },
  { label: 'Main Road / Bus Stand', area: 'Main Road', lat: 21.3531, lng: 74.8794 },
];

export function ExplorePage() {
  const { showToast } = useToast();
  const [searchParams, setSearchParams] = useSearchParams();
  const [q, setQ] = useState(searchParams.get('q') || '');
  const [city, setCity] = useState(searchParams.get('city') ?? 'Shirpur');
  const [area, setArea] = useState(searchParams.get('area') || '');
  const [slot, setSlot] = useState(searchParams.get('slot') || 'ALL');
  const [purchaseType, setPurchaseType] = useState(searchParams.get('purchase_type') || 'ALL');
  const [category, setCategory] = useState(searchParams.get('category') || 'ALL');
  const [dietType, setDietType] = useState(searchParams.get('diet_type') || 'ALL');
  const [sortBy, setSortBy] = useState(searchParams.get('sort_by') || 'rating');
  const [minPrice, setMinPrice] = useState(searchParams.get('min_price') || '');
  const [maxPrice, setMaxPrice] = useState(searchParams.get('max_price') || '');
  const [minRating, setMinRating] = useState(searchParams.get('min_rating') || '');
  const [onlyOpen, setOnlyOpen] = useState(false);

  const [viewMode, setViewMode] = useState<'LIST' | 'MAP'>('LIST');
  const [coords, setCoords] = useState<{ lat: number; lng: number; label: string } | null>(null);
  const [locating, setLocating] = useState(false);
  const [selectedPinId, setSelectedPinId] = useState<string | null>(null);
  const [compareCount, setCompareCount] = useState<number>(() => getCompareIds().length);

  useEffect(() => {
    const onCompare = () => setCompareCount(getCompareIds().length);
    window.addEventListener('messora-compare-change', onCompare);
    return () => window.removeEventListener('messora-compare-change', onCompare);
  }, []);

  useEffect(() => {
    const next = new URLSearchParams();
    if (q.trim()) next.set('q', q.trim());
    if (city) next.set('city', city);
    if (area.trim()) next.set('area', area.trim());
    if (slot !== 'ALL') next.set('slot', slot);
    if (purchaseType !== 'ALL') next.set('purchase_type', purchaseType);
    if (category !== 'ALL') next.set('category', category);
    if (dietType !== 'ALL') next.set('diet_type', dietType);
    if (sortBy !== 'rating') next.set('sort_by', sortBy);
    if (minPrice) next.set('min_price', minPrice);
    if (maxPrice) next.set('max_price', maxPrice);
    if (minRating) next.set('min_rating', minRating);
    setSearchParams(next, { replace: true });
  }, [q, city, area, slot, purchaseType, category, dietType, sortBy, minPrice, maxPrice, minRating, setSearchParams]);

  const queryStr = new URLSearchParams({
    ...(q.trim() ? { q: q.trim() } : {}),
    ...(city ? { city } : {}),
    ...(area.trim() ? { area: area.trim() } : {}),
    ...(slot !== 'ALL' ? { slot } : {}),
    ...(purchaseType !== 'ALL' ? { purchase_type: purchaseType } : {}),
    ...(category !== 'ALL' ? { category } : {}),
    ...(dietType !== 'ALL' ? { diet_type: dietType } : {}),
    ...(sortBy ? { sort_by: sortBy } : {}),
    ...(minPrice ? { min_price: minPrice } : {}),
    ...(maxPrice ? { max_price: maxPrice } : {}),
    ...(minRating ? { min_rating: minRating } : {}),
    ...(onlyOpen ? { only_open: 'true' } : {}),
    ...(coords ? { lat: String(coords.lat), lng: String(coords.lng) } : {}),
  }).toString();

  const { data: messes, isLoading } = useQuery({
    queryKey: ['explore-messes', queryStr],
    queryFn: () =>
      apiRequest<MarketplaceMessCard[]>(`/marketplace/messes${queryStr ? `?${queryStr}` : ''}`, { skipAuth: true }),
  });

  const online = useOnlineStatus();

  const requestMyLocation = () => {
    if (!navigator.geolocation) {
      showToast('Geolocation not supported in this browser — pick an area manually below.', 'warning');
      return;
    }
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setCoords({
          lat: Number(pos.coords.latitude.toFixed(5)),
          lng: Number(pos.coords.longitude.toFixed(5)),
          label: 'Your GPS Location',
        });
        setSortBy('distance');
        setLocating(false);
        showToast('Sorted approved messes by distance from your location!', 'success');
      },
      () => {
        setLocating(false);
        showToast('Location permission denied — use the quick Shirpur area presets instead.', 'info');
      },
      { enableHighAccuracy: false, timeout: 7000 }
    );
  };

  const resetFilters = () => {
    setQ('');
    setArea('');
    setSlot('ALL');
    setPurchaseType('ALL');
    setCategory('ALL');
    setDietType('ALL');
    setSortBy('rating');
    setMinPrice('');
    setMaxPrice('');
    setMinRating('');
    setOnlyOpen(false);
    setCoords(null);
  };

  // Compute bounding box for key-free interactive Map View
  const mapPins = useMemo(() => {
    const withCoords = (messes || []).filter((m) => m.latitude != null && m.longitude != null);
    if (withCoords.length === 0) return { items: [], withoutCoords: messes || [] };
    const lats = withCoords.map((m) => m.latitude as number);
    const lngs = withCoords.map((m) => m.longitude as number);
    if (coords) {
      lats.push(coords.lat);
      lngs.push(coords.lng);
    }
    const minLat = Math.min(...lats) - 0.004;
    const maxLat = Math.max(...lats) + 0.004;
    const minLng = Math.min(...lngs) - 0.004;
    const maxLng = Math.max(...lngs) + 0.004;
    const latSpan = Math.max(0.008, maxLat - minLat);
    const lngSpan = Math.max(0.008, maxLng - minLng);

    const items = withCoords.map((m) => ({
      mess: m,
      xPct: 10 + (((m.longitude as number) - minLng) / lngSpan) * 80,
      yPct: 12 + (1 - ((m.latitude as number) - minLat) / latSpan) * 76,
    }));
    const userPin = coords
      ? {
          xPct: 10 + ((coords.lng - minLng) / lngSpan) * 80,
          yPct: 12 + (1 - (coords.lat - minLat) / latSpan) * 76,
        }
      : null;
    const withoutCoords = (messes || []).filter((m) => m.latitude == null || m.longitude == null);
    return { items, userPin, withoutCoords };
  }, [messes, coords]);

  const activePinMess =
    (messes || []).find((m) => m.id === selectedPinId) || mapPins.items[0]?.mess || null;

  return (
    <PublicLayout city={city || 'All Cities'} onCityChange={setCity}>
      <div className="mx-auto max-w-7xl px-4 py-6 sm:px-6 sm:py-8">
        <div className="mb-6 flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
          <div>
            <h1 className="text-2xl font-extrabold text-[#0F3D2E] sm:text-3xl">Explore Messes Near You</h1>
            <p className="text-sm text-slate-600">
              Verify before they eat your chair 🪑 — filter approved messes by location, diet, timings, and price.
            </p>
            {!online && (
              <Badge tone="amber" className="mt-2">
                Showing last saved menus
              </Badge>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              variant={coords?.label === 'Your GPS Location' ? 'primary' : 'outline'}
              className="min-h-[48px]"
              onClick={requestMyLocation}
              disabled={locating}
            >
              <LocateFixed className="h-4 w-4" />
              <span>{locating ? 'Locating...' : coords ? `Near ${coords.label}` : 'Near Me (GPS)'}</span>
            </Button>

            <div className="inline-flex rounded-xl border border-slate-300 bg-white p-1">
              {(['LIST', 'MAP'] as const).map((mode) => {
                const active = viewMode === mode;
                return (
                  <button
                    key={mode}
                    type="button"
                    onClick={() => setViewMode(mode)}
                    className={`relative inline-flex min-h-[48px] sm:min-h-[40px] items-center gap-1.5 rounded-lg px-3.5 text-xs font-bold transition-colors ${
                      active ? 'text-white' : 'text-slate-700 hover:bg-slate-100'
                    }`}
                  >
                    {active && (
                      <motion.span
                        layoutId="exploreListMapPill"
                        transition={TACTILE_SPRING}
                        className="absolute inset-0 rounded-lg bg-[#0F3D2E] shadow-sm"
                      />
                    )}
                    <span className="relative z-10 inline-flex items-center gap-1.5">
                      {mode === 'LIST' ? <LayoutList className="h-4 w-4" /> : <MapIcon className="h-4 w-4" />}
                      <span>{mode === 'LIST' ? 'List' : 'Map'}</span>
                    </span>
                  </button>
                );
              })}
            </div>

            <Button variant="outline" onClick={resetFilters} className="min-h-[48px]">
              <RotateCcw className="h-4 w-4" />
              <span>Reset</span>
            </Button>
          </div>
        </div>

        {/* Quick Humor Pill Shortcuts + Shirpur Area Presets */}
        <div className="mb-4 flex flex-wrap items-center gap-2">
          <motion.button
            type="button"
            whileTap={{ scale: 0.94 }}
            transition={TACTILE_SPRING}
            onClick={() => setDietType(dietType === 'VEG' ? 'ALL' : 'VEG')}
            className={`min-h-[48px] sm:min-h-[38px] rounded-full border px-3 py-1 text-xs font-extrabold transition ${
              dietType === 'VEG' ? 'border-[#15803D] bg-[#0F3D2E] text-white shadow-sm' : 'border-slate-300 bg-white text-slate-700'
            }`}
          >
            Veg Only 🥦
          </motion.button>
          <motion.button
            type="button"
            whileTap={{ scale: 0.94 }}
            transition={TACTILE_SPRING}
            onClick={() => {
              if (maxPrice === '2500') {
                setMaxPrice('');
              } else {
                setPurchaseType('SUBSCRIPTION');
                setMaxPrice('2500');
              }
            }}
            className={`min-h-[48px] sm:min-h-[38px] rounded-full border px-3 py-1 text-xs font-extrabold transition ${
              maxPrice === '2500' ? 'border-[#15803D] bg-[#0F3D2E] text-white shadow-sm' : 'border-slate-300 bg-white text-slate-700'
            }`}
          >
            Under ₹2,500
          </motion.button>
          <motion.button
            type="button"
            whileTap={{ scale: 0.94 }}
            transition={TACTILE_SPRING}
            onClick={() => setOnlyOpen(!onlyOpen)}
            className={`min-h-[48px] sm:min-h-[38px] rounded-full border px-3 py-1 text-xs font-extrabold transition ${
              onlyOpen ? 'border-[#15803D] bg-[#0F3D2E] text-white shadow-sm' : 'border-slate-300 bg-white text-slate-700'
            }`}
          >
            Open Now ⏰
          </motion.button>
          <motion.button
            type="button"
            whileTap={{ scale: 0.94 }}
            transition={TACTILE_SPRING}
            onClick={() => setMinRating(minRating === '4' ? '' : '4')}
            className={`min-h-[48px] sm:min-h-[38px] rounded-full border px-3 py-1 text-xs font-extrabold transition ${
              minRating === '4' ? 'border-[#15803D] bg-[#0F3D2E] text-white shadow-sm' : 'border-slate-300 bg-white text-slate-700'
            }`}
          >
            Top Rated ★
          </motion.button>
          <span className="ml-1 text-xs font-bold uppercase tracking-wide text-slate-400">| Areas:</span>
          {SHIRPUR_AREAS.map((preset) => {
            const active = preset.area === '' ? area === '' && !coords : area.toLowerCase() === preset.area.toLowerCase();
            return (
              <motion.button
                key={preset.label}
                type="button"
                whileTap={{ scale: 0.95 }}
                transition={TACTILE_SPRING}
                onClick={() => {
                  setArea(preset.area);
                  if (preset.lat != null && preset.lng != null) {
                    setCoords({ lat: preset.lat, lng: preset.lng, label: preset.label });
                  } else {
                    setCoords(null);
                  }
                }}
                className={`min-h-[48px] sm:min-h-[38px] rounded-full border px-3 py-1 text-xs font-bold transition ${
                  active
                    ? 'border-[#15803D] bg-emerald-50 text-[#0F3D2E]'
                    : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'
                }`}
              >
                {preset.label}
              </motion.button>
            );
          })}
        </div>

        {/* Filter Bar */}
        <Card className="mb-6 space-y-4 p-4 sm:p-5">
          <div className="grid gap-3 md:grid-cols-4">
            <label className="block space-y-1.5 md:col-span-2">
              <span className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-slate-600">
                <Search className="h-3.5 w-3.5" /> Search Mess, Area or Dish
              </span>
              <input
                type="text"
                value={q}
                onChange={(e) => setQ(e.target.value)}
                placeholder="e.g., Sai Mess, Paneer, Poha, Karwand Naka..."
                className="min-h-[48px] w-full rounded-xl border border-slate-300 px-3.5 py-2 text-base focus:border-[#15803D] focus:outline-none"
              />
            </label>

            <Select label="Meal Slot" value={slot} onChange={(e) => setSlot(e.target.value)}>
              <option value="ALL">All Slots (Breakfast/Lunch/Dinner)</option>
              <option value="BREAKFAST">Breakfast</option>
              <option value="LUNCH">Lunch</option>
              <option value="DINNER">Dinner</option>
            </Select>

            <Select label="Purchase Type" value={purchaseType} onChange={(e) => setPurchaseType(e.target.value)}>
              <option value="ALL">Single Meals &amp; Subscriptions</option>
              <option value="INDIVIDUAL">Individual Meals Available</option>
              <option value="SUBSCRIPTION">Monthly Subscriptions Available</option>
            </Select>
          </div>

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6">
            <label className="block space-y-1.5">
              <span className="block text-sm font-semibold text-slate-700">Area / Locality</span>
              <input
                type="text"
                value={area}
                onChange={(e) => setArea(e.target.value)}
                placeholder="e.g., SVKM Gate"
                className="min-h-[48px] w-full rounded-xl border border-slate-300 px-3.5 py-2 text-base focus:border-[#15803D] focus:outline-none"
              />
            </label>

            <Select label="Diet Option" value={dietType} onChange={(e) => setDietType(e.target.value)}>
              <option value="ALL">Veg &amp; Non-Veg</option>
              <option value="VEG">Pure Veg / Veg Friendly</option>
              <option value="NON_VEG">Non-Veg Served</option>
            </Select>

            <Select label="Category" value={category} onChange={(e) => setCategory(e.target.value)}>
              <option value="ALL">All Categories</option>
              <option value="COLLEGE">College Mess</option>
              <option value="PRIVATE_STUDENT">Private Student Mess</option>
              <option value="HOSTEL">Hostel Mess</option>
              <option value="PG">PG Mess</option>
              <option value="TRADITIONAL">Traditional Dining</option>
              <option value="OTHER">Other</option>
            </Select>

            <div className="grid grid-cols-2 gap-2">
              <label className="block space-y-1.5">
                <span className="block text-sm font-semibold text-slate-700">Min ₹</span>
                <input
                  type="number"
                  min={0}
                  value={minPrice}
                  onChange={(e) => setMinPrice(e.target.value)}
                  placeholder="0"
                  className="min-h-[48px] w-full rounded-xl border border-slate-300 px-3 py-2 text-base tabular-nums focus:border-[#15803D] focus:outline-none"
                />
              </label>
              <label className="block space-y-1.5">
                <span className="block text-sm font-semibold text-slate-700">Max ₹</span>
                <input
                  type="number"
                  min={0}
                  value={maxPrice}
                  onChange={(e) => setMaxPrice(e.target.value)}
                  placeholder="3000"
                  className="min-h-[48px] w-full rounded-xl border border-slate-300 px-3 py-2 text-base tabular-nums focus:border-[#15803D] focus:outline-none"
                />
              </label>
            </div>

            <Select label="Sort By" value={sortBy} onChange={(e) => setSortBy(e.target.value)}>
              <option value="rating">Highest Rated</option>
              {coords && <option value="distance">Nearest Distance</option>}
              <option value="price_asc">Price: Low to High</option>
              <option value="price_desc">Price: High to Low</option>
            </Select>

            <div className="flex items-end pb-1">
              <Toggle checked={onlyOpen} onChange={setOnlyOpen} label="Open Now Only" />
            </div>
          </div>
        </Card>

        {isLoading ? (
          <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            <Skeleton className="h-80" />
            <Skeleton className="h-80" />
            <Skeleton className="h-80" />
          </div>
        ) : !messes || messes.length === 0 ? (
          <EmptyState
            icon={<SlidersHorizontal className="h-6 w-6" />}
            title="No messes match your filters"
            description="Try clearing the price cap, switching diet/purchase type, or searching across all Shirpur areas."
            action={
              <Button className="min-h-[48px]" onClick={resetFilters}>
                Clear All Filters
              </Button>
            }
          />
        ) : viewMode === 'MAP' ? (
          <div className="space-y-5">
            <div className="grid gap-5 lg:grid-cols-12">
              <Card className="relative overflow-hidden bg-white p-4 lg:col-span-8">
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wider text-[#0F3D2E]">
                    <MapPin className="h-3.5 w-3.5 text-[#15803D]" />
                    Interactive Mess Map • OpenStreetMap ({mapPins.items.length} pins)
                  </span>
                  <span className="text-xs text-slate-600">Tap any marker to inspect timings &amp; pricing</span>
                </div>

                <MessLeafletMap
                  messes={messes}
                  selectedId={activePinMess?.id || null}
                  userCoords={coords ? { lat: coords.lat, lng: coords.lng } : null}
                  onSelectMess={(id) => setSelectedPinId(id)}
                />

                {Boolean(import.meta.env.VITE_GOOGLE_MAPS_API_KEY) && activePinMess?.latitude != null && activePinMess?.longitude != null && (
                  <p className="mt-2 text-right text-[11px] font-semibold text-slate-600">
                    Optional Google Maps fallback enabled via API key
                  </p>
                )}
              </Card>

              <div className="space-y-4 lg:col-span-4">
                <AnimatePresence mode="wait">
                {activePinMess ? (
                  <motion.div
                    key={activePinMess.id}
                    initial={{ opacity: 0, y: 12 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={{ opacity: 0, y: -8 }}
                    transition={CARD_LIFT_SPRING}
                  >
                  <Card className="space-y-3 p-5">
                    <div className="flex items-center justify-between">
                      <Badge tone={activePinMess.is_open ? 'emerald' : 'crimson'}>
                        {activePinMess.is_open ? 'Open Now' : 'Closed'}
                      </Badge>
                      {activePinMess.distance_km != null && (
                        <span className="text-xs font-bold text-[#0F3D2E] tabular-nums">
                          {activePinMess.distance_km} km away
                        </span>
                      )}
                    </div>
                    <div>
                      <h2 className="text-lg font-extrabold text-[#0F3D2E]">{activePinMess.name}</h2>
                      <p className="text-xs text-slate-600">
                        {activePinMess.area}, {activePinMess.city}
                      </p>
                    </div>
                    <div className="flex flex-wrap gap-2 text-xs">
                      {activePinMess.rating_count > 0 && (
                        <Badge tone="amber">
                          <Star className="h-3 w-3 fill-amber-500 text-amber-500" />
                          {Number(activePinMess.rating_avg).toFixed(1)} ({activePinMess.rating_count})
                        </Badge>
                      )}
                      {activePinMess.min_individual_price != null && (
                        <Badge tone="saffron">Single ₹{Number(activePinMess.min_individual_price).toFixed(0)}</Badge>
                      )}
                      {activePinMess.min_subscription_price != null && (
                        <Badge tone="indigo">Monthly ₹{Number(activePinMess.min_subscription_price).toFixed(0)}</Badge>
                      )}
                    </div>
                    <div className="flex flex-col gap-2 pt-2">
                      <Link to={`/mess/${activePinMess.slug}`}>
                        <Button className="min-h-[48px] w-full">View Full Menu &amp; Plans</Button>
                      </Link>
                      {activePinMess.latitude != null && activePinMess.longitude != null && (
                        <a
                          href={`https://www.google.com/maps/search/?api=1&query=${activePinMess.latitude},${activePinMess.longitude}`}
                          target="_blank"
                          rel="noreferrer"
                        >
                          <Button variant="outline" className="min-h-[48px] w-full">
                            <ExternalLink className="h-4 w-4" />
                            <span>Open in Google Maps</span>
                          </Button>
                        </a>
                      )}
                    </div>
                  </Card>
                  </motion.div>
                ) : (
                  <Card className="p-5 text-sm text-slate-600">
                    None of the filtered messes have pinned coordinates yet. Switch to List View to inspect all messes.
                  </Card>
                )}
                </AnimatePresence>

                {mapPins.withoutCoords.length > 0 && (
                  <Card className="p-4 text-xs text-slate-600">
                    <p className="font-bold text-slate-800">
                      {mapPins.withoutCoords.length} mess(es) without GPS coordinates:
                    </p>
                    <ul className="mt-1.5 space-y-1">
                      {mapPins.withoutCoords.map((m) => (
                        <li key={m.id}>
                          <Link to={`/mess/${m.slug}`} className="font-semibold text-[#15803D] hover:underline">
                            {m.name}
                          </Link>{' '}
                          — {m.area}
                        </li>
                      ))}
                    </ul>
                  </Card>
                )}
              </div>
            </div>
          </div>
        ) : (
          <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {messes.map((mess, idx) => (
              <MessCard key={mess.id} mess={mess} index={idx} />
            ))}
          </div>
        )}
      </div>

      {/* Sticky Compare Bar */}
      <AnimatePresence>
        {compareCount > 0 && (
          <motion.div
            initial={{ y: 40, opacity: 0 }}
            animate={{ y: 0, opacity: 1 }}
            exit={{ y: 40, opacity: 0 }}
            transition={TACTILE_SPRING}
            className="fixed bottom-20 left-1/2 z-40 w-[calc(100%-2rem)] max-w-md -translate-x-1/2 md:bottom-6"
          >
            <div className="flex items-center justify-between gap-3 rounded-2xl border border-[#15803D] bg-[#0F3D2E] px-4 py-3 text-white shadow-xl">
              <div className="flex items-center gap-2 text-sm font-bold">
                <GitCompare className="h-4.5 w-4.5 text-emerald-300" />
                <span>{compareCount} mess{compareCount > 1 ? 'es' : ''} selected</span>
              </div>
              <Link to="/compare">
                <Button className="min-h-[44px] bg-[#15803D] px-3 py-1.5 text-xs text-white hover:bg-emerald-600">
                  Compare Now
                </Button>
              </Link>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </PublicLayout>
  );
}
