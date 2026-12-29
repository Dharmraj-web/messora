import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { AnimatePresence, motion } from 'framer-motion';
import { CalendarDays, Camera, Clock, Pencil, Plus, Save, Sun, Sunrise, Moon, Trash2, Upload, X } from 'lucide-react';
import { OwnerLayout } from '../../components/layout/Layouts';
import {
  AlertBanner,
  Badge,
  Button,
  Card,
  Input,
  Modal,
  Select,
  Skeleton,
  Textarea,
  Toggle,
  useOnlineStatus,
} from '../../components/ui/Primitives';
import { useToast } from '../../context/ToastContext';
import { API_BASE_URL, ApiError, apiRequest, getAccessToken, resolveAssetUrl } from '../../lib/api';
import { CARD_LIFT_SPRING, TACTILE_SPRING } from '../../lib/motion';
import { DailyMenu, IndividualMealConfig, MealSchedule } from '../../types';

type DailySessionKey = 'MORNING' | 'AFTERNOON' | 'EVENING';

const SESSION_META: Record<
  DailySessionKey,
  { label: string; shortLabel: string; defaultOpen: string; defaultClose: string; fallbackSlot: string }
> = {
  MORNING: { label: 'Morning / Breakfast', shortLabel: 'Morning', defaultOpen: '08:00', defaultClose: '10:30', fallbackSlot: 'BREAKFAST' },
  AFTERNOON: { label: 'Afternoon / Lunch', shortLabel: 'Afternoon', defaultOpen: '12:00', defaultClose: '14:30', fallbackSlot: 'LUNCH' },
  EVENING: { label: 'Evening / Dinner', shortLabel: 'Evening', defaultOpen: '19:30', defaultClose: '22:00', fallbackSlot: 'DINNER' },
};

function todayIstDateString(): string {
  const ist = new Date(Date.now() + 330 * 60_000);
  return ist.toISOString().slice(0, 10);
}

function defaultSessionByIst(): DailySessionKey {
  const istHour = new Date(Date.now() + 330 * 60_000).getUTCHours();
  if (istHour < 11) return 'MORNING';
  if (istHour < 16) return 'AFTERNOON';
  return 'EVENING';
}

function formatTime12h(hhmm?: string | null): string {
  if (!hhmm || !hhmm.includes(':')) return '';
  const [hStr, mStr] = hhmm.split(':');
  const h = Number(hStr);
  const m = Number(mStr);
  if (Number.isNaN(h) || Number.isNaN(m)) return hhmm;
  const suffix = h >= 12 ? 'PM' : 'AM';
  const h12 = h % 12 === 0 ? 12 : h % 12;
  return `${h12}:${String(m).padStart(2, '0')} ${suffix}`;
}

interface MenuWorkspaceData {
  menu_date: string;
  schedules: MealSchedule[];
  daily_menus: DailyMenu[];
  individual_configs: IndividualMealConfig[];
}

export function OwnerMenuPage() {
  const { showToast } = useToast();
  const online = useOnlineStatus();
  const queryClient = useQueryClient();

  const [selectedDate, setSelectedDate] = useState<string>(todayIstDateString);

  const { data, isLoading } = useQuery({
    queryKey: ['owner-menu-workspace', selectedDate],
    queryFn: () => apiRequest<MenuWorkspaceData>(`/owner/menu?menu_date=${encodeURIComponent(selectedDate)}`),
  });

  const [schedules, setSchedules] = useState<MealSchedule[]>([]);
  const [indConfigs, setIndConfigs] = useState<IndividualMealConfig[]>([]);

  const [selectedSession, setSelectedSession] = useState<DailySessionKey>(defaultSessionByIst);
  const [titleText, setTitleText] = useState('');
  const [dishesText, setDishesText] = useState('');
  const [openingTime, setOpeningTime] = useState(() => SESSION_META[defaultSessionByIst()].defaultOpen);
  const [closingTime, setClosingTime] = useState(() => SESSION_META[defaultSessionByIst()].defaultClose);
  const [mealPrice, setMealPrice] = useState('');
  const [maxPlates, setMaxPlates] = useState('');
  const [instructions, setInstructions] = useState('');
  const [photoFile, setPhotoFile] = useState<File | null>(null);
  const [photoPreviewUrl, setPhotoPreviewUrl] = useState<string | null>(null);
  const [publishingDaily, setPublishingDaily] = useState(false);
  const [dailyError, setDailyError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const dailyFormRef = useRef<HTMLFormElement | null>(null);

  const [editingDaily, setEditingDaily] = useState<DailyMenu | null>(null);
  const [editTitleText, setEditTitleText] = useState('');
  const [editDishesText, setEditDishesText] = useState('');
  const [editOpeningTime, setEditOpeningTime] = useState('12:00');
  const [editClosingTime, setEditClosingTime] = useState('14:30');
  const [editMealPrice, setEditMealPrice] = useState('');
  const [editMaxPlates, setEditMaxPlates] = useState('');
  const [editInstructions, setEditInstructions] = useState('');
  const [editMenuStatus, setEditMenuStatus] = useState<'DRAFT' | 'PUBLISHED'>('PUBLISHED');
  const [editRemovePhoto, setEditRemovePhoto] = useState(false);
  const [editPhotoFile, setEditPhotoFile] = useState<File | null>(null);
  const [editPhotoPreview, setEditPhotoPreview] = useState<string | null>(null);
  const [editDailyError, setEditDailyError] = useState<string | null>(null);
  const [savingEditDaily, setSavingEditDaily] = useState(false);
  const editFileInputRef = useRef<HTMLInputElement | null>(null);

  const [deleteTargetDaily, setDeleteTargetDaily] = useState<DailyMenu | null>(null);
  const [deletingDaily, setDeletingDaily] = useState(false);

  const menusBySession = useMemo(() => {
    const map: Record<DailySessionKey, DailyMenu | null> = {
      MORNING: null,
      AFTERNOON: null,
      EVENING: null,
    };
    for (const dm of data?.daily_menus || []) {
      const key = (dm.session_type ||
        (dm.slot === 'BREAKFAST' ? 'MORNING' : dm.slot === 'LUNCH' ? 'AFTERNOON' : 'EVENING')) as DailySessionKey;
      if (key in map) map[key] = dm;
    }
    return map;
  }, [data?.daily_menus]);

  const activeSessionRecord = menusBySession[selectedSession];

  useEffect(() => {
    if (data) {
      setSchedules(data.schedules);
      setIndConfigs(data.individual_configs);
    }
  }, [data]);

  useEffect(() => {
    const rec = menusBySession[selectedSession];
    const meta = SESSION_META[selectedSession];
    setDailyError(null);
    setPhotoFile(null);
    setPhotoPreviewUrl(null);
    if (rec) {
      setTitleText(rec.title || '');
      setDishesText(rec.dishes_text || rec.items_summary || '');
      setOpeningTime(rec.opening_time || meta.defaultOpen);
      setClosingTime(rec.closing_time || meta.defaultClose);
      setMealPrice(rec.meal_price != null ? String(rec.meal_price) : '');
      setMaxPlates(rec.max_plates != null ? String(rec.max_plates) : '');
      setInstructions(rec.instructions || '');
    } else {
      setTitleText('');
      setDishesText('');
      setOpeningTime(meta.defaultOpen);
      setClosingTime(meta.defaultClose);
      setMealPrice('');
      setMaxPlates('');
      setInstructions('');
    }
  }, [selectedSession, menusBySession]);

  useEffect(() => {
    return () => {
      if (photoPreviewUrl && photoPreviewUrl.startsWith('blob:')) {
        URL.revokeObjectURL(photoPreviewUrl);
      }
      if (editPhotoPreview && editPhotoPreview.startsWith('blob:')) {
        URL.revokeObjectURL(editPhotoPreview);
      }
    };
  }, [photoPreviewUrl, editPhotoPreview]);

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['owner-menu-workspace'] });
    queryClient.invalidateQueries({ queryKey: ['owner-dashboard'] });
    queryClient.invalidateQueries({ queryKey: ['owner-dashboard-live-menu'] });
    queryClient.invalidateQueries({ queryKey: ['public-mess-detail'] });
    queryClient.invalidateQueries({ queryKey: ['public-messes'] });
  };

  const saveSchedules = async () => {
    try {
      await apiRequest('/owner/menu/schedules', {
        method: 'PUT',
        body: JSON.stringify({ schedules }),
      });
      showToast('Meal timings updated!', 'success');
      invalidate();
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Failed to save timings', 'error');
    }
  };

  const saveIndividualConfigs = async () => {
    try {
      await apiRequest('/owner/menu/individual-configs', {
        method: 'PUT',
        body: JSON.stringify({
          configs: indConfigs.map((c) => ({
            slot: c.slot,
            is_enabled: c.is_enabled,
            price: Number(c.price),
            daily_limit: c.daily_limit || null,
            cutoff_time: c.cutoff_time || null,
          })),
        }),
      });
      showToast('Single-meal pricing & limits saved!', 'success');
      invalidate();
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Failed to save config', 'error');
    }
  };

  const handleDailyPhotoPick = (e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0];
    e.target.value = '';
    if (!f) return;
    if (!f.type.startsWith('image/')) {
      setDailyError('Please choose a valid photo (JPG, PNG, or WebP).');
      return;
    }
    if (f.size > 5 * 1024 * 1024) {
      setDailyError('Photo must be 5 MB or smaller.');
      return;
    }
    setDailyError(null);
    if (photoPreviewUrl && photoPreviewUrl.startsWith('blob:')) {
      URL.revokeObjectURL(photoPreviewUrl);
    }
    setPhotoFile(f);
    setPhotoPreviewUrl(URL.createObjectURL(f));
  };

  const removePersistedDailyPhoto = async () => {
    if (photoFile) {
      setPhotoFile(null);
      if (photoPreviewUrl && photoPreviewUrl.startsWith('blob:')) {
        URL.revokeObjectURL(photoPreviewUrl);
      }
      setPhotoPreviewUrl(null);
      return;
    }
    if (!activeSessionRecord?.id || !activeSessionRecord.photo_url) return;
    try {
      await apiRequest(`/owner/menu/daily/${activeSessionRecord.id}/photo`, { method: 'DELETE' });
      showToast('Food photo removed from today’s menu.', 'info');
      invalidate();
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Could not remove photo', 'error');
    }
  };

  const saveDailyMenuWithStatus = async (menuStatus: 'DRAFT' | 'PUBLISHED') => {
    if (!data) return;
    const trimmed = dishesText.trim();
    if (trimmed.length < 2 || trimmed.length > 500) {
      setDailyError('Please list today’s dishes (2 to 500 characters).');
      return;
    }
    if (!openingTime || !closingTime || closingTime <= openingTime) {
      setDailyError('Closing time must be strictly after opening time.');
      return;
    }

    setDailyError(null);
    setPublishingDaily(true);
    try {
      const fd = new FormData();
      fd.append('menu_date', selectedDate || data.menu_date);
      fd.append('session_type', selectedSession);
      if (titleText.trim()) fd.append('title', titleText.trim());
      fd.append('dishes_text', trimmed);
      fd.append('opening_time', openingTime);
      fd.append('closing_time', closingTime);
      fd.append('menu_status', menuStatus);
      fd.append('is_active', menuStatus === 'PUBLISHED' ? 'true' : 'false');
      if (mealPrice.trim()) fd.append('meal_price', mealPrice.trim());
      if (maxPlates.trim()) fd.append('max_plates', maxPlates.trim());
      if (instructions.trim()) fd.append('instructions', instructions.trim());
      if (photoFile) {
        fd.append('photo', photoFile);
      }

      const token = getAccessToken();
      const res = await fetch(`${API_BASE_URL}/owner/menu/daily`, {
        method: 'POST',
        headers: token ? { Authorization: `Bearer ${token}` } : {},
        body: fd,
        credentials: 'include',
      });
      const resJson = await res.json();
      if (!res.ok) {
        throw new Error(resJson?.error?.message || 'Failed to save daily menu');
      }

      showToast(
        `${SESSION_META[selectedSession].label} ${menuStatus === 'DRAFT' ? 'saved as Draft' : 'published live!'}`,
        'success'
      );
      setPhotoFile(null);
      setPhotoPreviewUrl(null);
      invalidate();
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to save daily menu';
      setDailyError(msg);
      showToast(msg, 'error');
    } finally {
      setPublishingDaily(false);
    }
  };

  const saveDailyMenu = async (e: React.FormEvent) => {
    e.preventDefault();
    await saveDailyMenuWithStatus('PUBLISHED');
  };

  const openEditDailyModal = (dm: DailyMenu) => {
    setEditingDaily(dm);
    setEditTitleText(dm.title || '');
    setEditDishesText(dm.dishes_text || dm.items_summary || '');
    const sessKey = (dm.session_type ||
      (dm.slot === 'BREAKFAST' ? 'MORNING' : dm.slot === 'LUNCH' ? 'AFTERNOON' : 'EVENING')) as DailySessionKey;
    const meta = SESSION_META[sessKey] || SESSION_META.AFTERNOON;
    setEditOpeningTime(dm.opening_time || meta.defaultOpen);
    setEditClosingTime(dm.closing_time || meta.defaultClose);
    setEditMealPrice(dm.meal_price != null ? String(dm.meal_price) : '');
    setEditMaxPlates(dm.max_plates != null ? String(dm.max_plates) : '');
    setEditInstructions(dm.instructions || '');
    setEditMenuStatus(dm.menu_status === 'DRAFT' ? 'DRAFT' : 'PUBLISHED');
    setEditRemovePhoto(false);
    setEditPhotoFile(null);
    if (editPhotoPreview && editPhotoPreview.startsWith('blob:')) {
      URL.revokeObjectURL(editPhotoPreview);
    }
    setEditPhotoPreview(null);
    setEditDailyError(null);
  };

  const handleEditPhotoPick = (e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0];
    e.target.value = '';
    if (!f) return;
    if (!f.type.startsWith('image/')) {
      setEditDailyError('Please choose a valid photo (JPG, PNG, or WebP).');
      return;
    }
    if (f.size > 5 * 1024 * 1024) {
      setEditDailyError('Photo must be 5 MB or smaller.');
      return;
    }
    setEditDailyError(null);
    if (editPhotoPreview && editPhotoPreview.startsWith('blob:')) {
      URL.revokeObjectURL(editPhotoPreview);
    }
    setEditPhotoFile(f);
    setEditPhotoPreview(URL.createObjectURL(f));
    setEditRemovePhoto(false);
  };

  const submitEditDailyMenu = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingDaily) return;
    const trimmed = editDishesText.trim();
    if (trimmed.length < 2 || trimmed.length > 500) {
      setEditDailyError('Dishes description must be 2 to 500 characters.');
      return;
    }
    if (!editOpeningTime || !editClosingTime || editClosingTime <= editOpeningTime) {
      setEditDailyError('Closing time must be strictly after opening time.');
      return;
    }

    setEditDailyError(null);
    setSavingEditDaily(true);
    try {
      const token = getAccessToken();
      let res: Response;
      if (editPhotoFile) {
        const fd = new FormData();
        if (editTitleText.trim()) fd.append('title', editTitleText.trim());
        fd.append('dishes_text', trimmed);
        fd.append('opening_time', editOpeningTime);
        fd.append('closing_time', editClosingTime);
        fd.append('menu_status', editMenuStatus);
        fd.append('meal_price', editMealPrice.trim());
        fd.append('max_plates', editMaxPlates.trim());
        fd.append('instructions', editInstructions.trim());
        fd.append('remove_photo', 'false');
        fd.append('photo', editPhotoFile);
        res = await fetch(`${API_BASE_URL}/owner/menu/daily/${editingDaily.id}`, {
          method: 'PATCH',
          headers: token ? { Authorization: `Bearer ${token}` } : {},
          body: fd,
          credentials: 'include',
        });
        const resJson = await res.json();
        if (!res.ok) {
          throw new Error(resJson?.error?.message || 'Failed to update daily menu');
        }
      } else {
        await apiRequest(`/owner/menu/daily/${editingDaily.id}`, {
          method: 'PATCH',
          body: JSON.stringify({
            ...(editTitleText.trim() ? { title: editTitleText.trim() } : {}),
            dishes_text: trimmed,
            opening_time: editOpeningTime,
            closing_time: editClosingTime,
            menu_status: editMenuStatus,
            meal_price: editMealPrice.trim() || null,
            max_plates: editMaxPlates.trim() || null,
            instructions: editInstructions.trim() || null,
            remove_photo: editRemovePhoto,
          }),
        });
      }

      showToast('Daily menu updated!', 'success');
      setEditingDaily(null);
      invalidate();
    } catch (err) {
      const msg = err instanceof ApiError || err instanceof Error ? err.message : 'Failed to update daily menu';
      setEditDailyError(msg);
      showToast(msg, 'error');
    } finally {
      setSavingEditDaily(false);
    }
  };

  const confirmDeleteDailyMenu = async () => {
    if (!deleteTargetDaily) return;
    setDeletingDaily(true);
    try {
      await apiRequest(`/owner/menu/daily/${deleteTargetDaily.id}`, { method: 'DELETE' });
      const label =
        deleteTargetDaily.session_type === 'MORNING' || deleteTargetDaily.slot === 'LUNCH'
          ? 'Morning / Lunch'
          : 'Evening / Dinner';
      showToast(`${label} menu deleted permanently.`, 'success');
      setDeleteTargetDaily(null);
      invalidate();
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Could not delete daily menu', 'error');
    } finally {
      setDeletingDaily(false);
    }
  };

  return (
    <OwnerLayout>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-extrabold text-[#0F3D2E]">Dynamic 3-Slot Daily Menu OS</h1>
            <p className="text-sm text-gray-600">
              Write today&apos;s fresh Morning, Afternoon &amp; Evening menus in seconds — no static predefined dish catalogs needed.
            </p>
          </div>
        </div>

        {isLoading ? (
          <Skeleton className="h-72" />
        ) : (
          <>
            {/* Mobile-First Daily Dish / Menu Publisher (Morning & Evening) */}
            <Card className="border-emerald-200/90 p-5 sm:p-6">
              <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h2 className="text-lg font-extrabold text-[#0F3D2E]">
                    Daily Menu ({data?.menu_date || selectedDate})
                  </h2>
                  <p className="text-xs text-slate-600">
                    Publish, edit, replace photos, or remove Morning / Lunch and Evening / Dinner menus.
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <label className="inline-flex items-center gap-2 rounded-xl border border-slate-300 bg-white px-3 py-1.5">
                    <CalendarDays className="h-4 w-4 text-[#15803D]" />
                    <input
                      type="date"
                      aria-label="Daily menu date"
                      value={selectedDate}
                      onChange={(e) => {
                        if (e.target.value) setSelectedDate(e.target.value);
                      }}
                      className="min-h-[36px] bg-transparent text-base font-bold text-[#0F3D2E] focus:outline-none sm:text-sm"
                    />
                  </label>
                  <Badge tone="emerald">Live Storefront Sync</Badge>
                </div>
              </div>

              {/* 3-Slot Dynamic Quick Toggle Tabs */}
              <div className="mb-5 grid grid-cols-1 gap-2.5 sm:grid-cols-3">
                {(['MORNING', 'AFTERNOON', 'EVENING'] as const).map((sess) => {
                  const active = selectedSession === sess;
                  const meta = SESSION_META[sess];
                  return (
                    <button
                      key={sess}
                      type="button"
                      onClick={() => setSelectedSession(sess)}
                      className={`relative flex min-h-[52px] items-center justify-center gap-2 rounded-2xl border-2 px-3 py-2.5 text-sm font-bold transition ${
                        active
                          ? 'border-[#15803D] bg-[#0F3D2E] text-white shadow-sm'
                          : 'border-slate-200 bg-slate-50 text-slate-800 hover:bg-slate-100'
                      }`}
                    >
                      {sess === 'MORNING' ? (
                        <Sunrise className="h-4.5 w-4.5 text-amber-300" />
                      ) : sess === 'AFTERNOON' ? (
                        <Sun className="h-4.5 w-4.5 text-amber-400" />
                      ) : (
                        <Moon className="h-4.5 w-4.5 text-emerald-300" />
                      )}
                      <span>{meta.label}</span>
                    </button>
                  );
                })}
              </div>

              {dailyError && (
                <AlertBanner tone="error" onDismiss={() => setDailyError(null)} className="mb-4">
                  {dailyError}
                </AlertBanner>
              )}

              <div className="grid gap-6 lg:grid-cols-12">
                <form ref={dailyFormRef} onSubmit={saveDailyMenu} className="space-y-4 lg:col-span-7">
                  <Input
                    label="Menu Title (Optional)"
                    value={titleText}
                    maxLength={140}
                    onChange={(e) => setTitleText(e.target.value)}
                    placeholder={`e.g., ${SESSION_META[selectedSession].shortLabel} Special Thali`}
                  />

                  <div>
                    <div className="mb-1.5 flex items-center justify-between">
                      <label htmlFor="daily-dishes-input" className="block text-sm font-bold text-slate-800">Today&apos;s Dishes</label>
                      <span className="text-xs font-medium text-slate-500 tabular-nums">
                        {dishesText.length}/500
                      </span>
                    </div>
                    <Textarea
                      id="daily-dishes-input"
                      required
                      rows={3}
                      maxLength={500}
                      value={dishesText}
                      onChange={(e) => setDishesText(e.target.value)}
                      placeholder="e.g., Dal Tadka, Bhindi Fry, 4 Chapati, Rice, Papad"
                      className="text-base"
                    />
                  </div>

                  <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                    <label className="block space-y-1.5">
                      <span className="block text-sm font-bold text-slate-800">Opening Time</span>
                      <input
                        type="time"
                        required
                        value={openingTime}
                        onChange={(e) => setOpeningTime(e.target.value)}
                        className="min-h-[48px] w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-base font-semibold text-slate-900 tabular-nums focus:border-[#16A34A] focus:outline-none focus:ring-2 focus:ring-emerald-200"
                      />
                    </label>
                    <label className="block space-y-1.5">
                      <span className="block text-sm font-bold text-slate-800">Closing Time</span>
                      <input
                        type="time"
                        required
                        value={closingTime}
                        onChange={(e) => setClosingTime(e.target.value)}
                        className="min-h-[48px] w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-base font-semibold text-slate-900 tabular-nums focus:border-[#16A34A] focus:outline-none focus:ring-2 focus:ring-emerald-200"
                      />
                    </label>
                    <Input
                      label="Price (₹)"
                      type="number"
                      min={0}
                      step="1"
                      value={mealPrice}
                      onChange={(e) => setMealPrice(e.target.value)}
                      placeholder="80"
                    />
                    <Input
                      label="Max Plates"
                      type="number"
                      min={1}
                      value={maxPlates}
                      onChange={(e) => setMaxPlates(e.target.value)}
                      placeholder="No cap"
                    />
                  </div>

                  <Input
                    label="Special Instructions (Optional)"
                    value={instructions}
                    maxLength={300}
                    onChange={(e) => setInstructions(e.target.value)}
                    placeholder="e.g., Extra ghee roti on request • Parcel available"
                  />

                  {/* Optional Mobile Camera / Gallery Food Photo Upload */}
                  <div className="space-y-2.5 rounded-2xl border border-slate-200 bg-[#FAFBF9] p-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <p className="text-sm font-bold text-slate-900">Food Photo (Optional)</p>
                        <p className="text-xs text-slate-600">
                          Snap a quick thali photo with your phone camera or pick from gallery (auto-compressed).
                        </p>
                      </div>
                      <input
                        ref={fileInputRef}
                        type="file"
                        accept="image/*"
                        onChange={handleDailyPhotoPick}
                        className="hidden"
                      />
                      <Button
                        type="button"
                        variant="outline"
                        disabled={!online || publishingDaily}
                        onClick={() => fileInputRef.current?.click()}
                        className="min-h-[48px]"
                      >
                        <Camera className="h-4 w-4 text-[#15803D]" />
                        <span>
                          {photoPreviewUrl || activeSessionRecord?.photo_url ? 'Replace Photo' : 'Add Photo'}
                        </span>
                      </Button>
                    </div>

                    {(photoPreviewUrl || activeSessionRecord?.photo_url) && (
                      <div className="relative overflow-hidden rounded-xl border border-slate-200 bg-white">
                        <img
                          src={photoPreviewUrl || resolveAssetUrl(activeSessionRecord?.photo_url) || ''}
                          alt="Daily menu preview"
                          className="h-44 w-full object-cover"
                        />
                        <button
                          type="button"
                          onClick={removePersistedDailyPhoto}
                          aria-label="Remove food photo"
                          className="absolute right-2.5 top-2.5 inline-flex min-h-[38px] items-center gap-1 rounded-xl border border-red-200 bg-white/95 px-2.5 py-1 text-xs font-bold text-red-700 shadow-sm hover:bg-red-50"
                        >
                          <X className="h-3.5 w-3.5" />
                          <span>Remove</span>
                        </button>
                      </div>
                    )}
                  </div>

                  <div className="flex flex-wrap gap-2.5">
                    <Button
                      type="button"
                      variant="outline"
                      disabled={!online || publishingDaily}
                      onClick={() => void saveDailyMenuWithStatus('DRAFT')}
                      className="min-h-[48px] flex-1"
                    >
                      <Save className="h-4 w-4" />
                      <span>Save Draft</span>
                    </Button>
                    <Button
                      type="submit"
                      disabled={!online || publishingDaily}
                      className="min-h-[48px] flex-[2] bg-[#15803D] text-base font-bold text-white hover:bg-[#0F3D2E]"
                    >
                      <Upload className="h-4.5 w-4.5" />
                      <span>
                        {publishingDaily
                          ? 'Saving...'
                          : activeSessionRecord
                            ? `Update ${SESSION_META[selectedSession].shortLabel} Menu`
                            : `Publish ${SESSION_META[selectedSession].shortLabel} Menu`}
                      </span>
                    </Button>
                  </div>
                </form>

                {/* Live 3-Slot Session Cards (Edit, Draft/Publish, Photo Replace & Delete) */}
                <div className="space-y-3 lg:col-span-5">
                  <p className="text-xs font-bold uppercase tracking-wide text-slate-500">
                    3 Daily Slots for {data?.menu_date || selectedDate}
                  </p>
                  {(['MORNING', 'AFTERNOON', 'EVENING'] as const).map((sess) => {
                    const dm = menusBySession[sess];
                    const label = SESSION_META[sess].label;
                    return (
                      <AnimatePresence key={sess} mode="wait">
                        {dm ? (
                          <motion.div
                            key={dm.id}
                            layout
                            initial={{ opacity: 0, y: 10, scale: 0.98 }}
                            animate={{ opacity: 1, y: 0, scale: 1 }}
                            exit={{ opacity: 0, scale: 0.94, y: -8 }}
                            transition={CARD_LIFT_SPRING}
                            className={`rounded-2xl border p-4 ${
                              dm.menu_status === 'DRAFT'
                                ? 'border-amber-200 bg-amber-50/40'
                                : dm.menu_status === 'CLOSED'
                                  ? 'border-slate-300 bg-slate-100/70'
                                  : 'border-emerald-200 bg-emerald-50/50'
                            }`}
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <div className="flex flex-wrap items-center gap-1.5">
                                <Badge tone={dm.menu_status === 'DRAFT' ? 'amber' : dm.menu_status === 'CLOSED' ? 'slate' : 'emerald'}>
                                  {label}
                                </Badge>
                                <Badge tone={dm.menu_status === 'DRAFT' ? 'amber' : dm.menu_status === 'CLOSED' ? 'slate' : 'emerald'}>
                                  {dm.menu_status || 'PUBLISHED'}
                                </Badge>
                              </div>
                              {dm.opening_time && dm.closing_time && (
                                <span className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-white px-2.5 py-0.5 text-xs font-bold text-[#0F3D2E] tabular-nums">
                                  <Clock className="h-3 w-3 text-[#15803D]" />
                                  {formatTime12h(dm.opening_time)} – {formatTime12h(dm.closing_time)}
                                </span>
                              )}
                            </div>

                            <div className="mt-2.5 space-y-2">
                              {dm.title && <p className="text-xs font-extrabold text-[#0F3D2E]">{dm.title}</p>}
                              <p className="text-sm font-semibold text-slate-900">
                                {dm.dishes_text || dm.items_summary}
                              </p>
                              <div className="flex flex-wrap items-center gap-2 text-xs">
                                {dm.meal_price != null && (
                                  <Badge tone="saffron">₹{Number(dm.meal_price).toFixed(0)}</Badge>
                                )}
                                {dm.max_plates != null && (
                                  <Badge tone="slate">
                                    Booked {dm.booked_plates ?? 0}/{dm.max_plates} plates
                                  </Badge>
                                )}
                              </div>
                              {dm.photo_url && (
                                <img
                                  src={resolveAssetUrl(dm.photo_url) || ''}
                                  alt={label}
                                  className="h-28 w-full rounded-xl object-cover"
                                />
                              )}
                              <div className="flex flex-wrap gap-2 pt-1">
                                <motion.button
                                  type="button"
                                  whileTap={{ scale: 0.96 }}
                                  transition={TACTILE_SPRING}
                                  disabled={!online}
                                  onClick={() => openEditDailyModal(dm)}
                                  className="inline-flex min-h-[48px] sm:min-h-[40px] flex-1 items-center justify-center gap-1.5 rounded-xl border border-emerald-300 bg-white px-3 py-2 text-xs font-bold text-[#0F3D2E] hover:bg-emerald-50 disabled:opacity-50"
                                >
                                  <Pencil className="h-3.5 w-3.5 text-[#15803D]" />
                                  <span>Edit Menu</span>
                                </motion.button>
                                <motion.button
                                  type="button"
                                  whileTap={{ scale: 0.96 }}
                                  transition={TACTILE_SPRING}
                                  disabled={!online}
                                  onClick={() => setDeleteTargetDaily(dm)}
                                  className="inline-flex min-h-[48px] sm:min-h-[40px] items-center justify-center gap-1.5 rounded-xl border border-red-200 bg-white px-3 py-2 text-xs font-bold text-[#E11D48] hover:bg-red-50 disabled:opacity-50"
                                >
                                  <Trash2 className="h-3.5 w-3.5" />
                                  <span>Delete</span>
                                </motion.button>
                              </div>
                            </div>
                          </motion.div>
                        ) : (
                          <motion.div
                            key={`empty-${sess}`}
                            initial={{ opacity: 0, y: 8 }}
                            animate={{ opacity: 1, y: 0 }}
                            exit={{ opacity: 0, y: -6 }}
                            transition={CARD_LIFT_SPRING}
                            className="rounded-2xl border border-dashed border-slate-300 bg-slate-50/80 p-4"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <Badge tone="slate">{label}</Badge>
                            </div>
                            <p className="mt-2.5 text-xs font-medium text-slate-600">
                              No menu published for this slot yet.
                            </p>
                            <Button
                              type="button"
                              variant="outline"
                              onClick={() => {
                                setSelectedSession(sess);
                                dailyFormRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' });
                                window.setTimeout(() => {
                                  document.getElementById('daily-dishes-input')?.focus();
                                }, 180);
                              }}
                              className="mt-3 min-h-[48px] sm:min-h-[40px] w-full text-xs"
                            >
                              <Plus className="h-3.5 w-3.5 text-[#15803D]" />
                              <span>Add {SESSION_META[sess].shortLabel} Menu</span>
                            </Button>
                          </motion.div>
                        )}
                      </AnimatePresence>
                    );
                  })}
                </div>
              </div>
            </Card>

            {/* Meal Timings Bar */}
            <Card className="p-5">
              <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
                <h2 className="flex items-center gap-2 text-base font-extrabold text-gray-900">
                  <Clock className="h-4.5 w-4.5 text-[#16A34A]" />
                  <span>Meal Timings Bar</span>
                </h2>
                <Button variant="secondary" onClick={saveSchedules} disabled={!online}>
                  <Save className="h-4 w-4" />
                  <span>Save Timings</span>
                </Button>
              </div>
              <div className="grid gap-3 md:grid-cols-3">
                {schedules.map((s, idx) => (
                  <div key={s.slot} className="space-y-2 rounded-xl border border-gray-200 bg-[#FAFBF9] p-3.5">
                    <div className="flex items-center justify-between">
                      <span className="text-sm font-bold text-[#0F3D2E]">{s.slot}</span>
                      <Toggle
                        checked={s.is_served}
                        onChange={(next) =>
                          setSchedules((prev) => prev.map((x, i) => (i === idx ? { ...x, is_served: next } : x)))
                        }
                        label={s.is_served ? 'Served' : 'Off'}
                      />
                    </div>
                    <div className="grid grid-cols-2 gap-2">
                      <input
                        type="time"
                        value={s.start_time}
                        onChange={(e) =>
                          setSchedules((p) => p.map((x, i) => (i === idx ? { ...x, start_time: e.target.value } : x)))
                        }
                        className="rounded-lg border border-gray-300 bg-white px-2.5 py-1.5 text-sm tabular-nums"
                      />
                      <input
                        type="time"
                        value={s.end_time}
                        onChange={(e) =>
                          setSchedules((p) => p.map((x, i) => (i === idx ? { ...x, end_time: e.target.value } : x)))
                        }
                        className="rounded-lg border border-gray-300 bg-white px-2.5 py-1.5 text-sm tabular-nums"
                      />
                    </div>
                  </div>
                ))}
              </div>
            </Card>

            {/* Individual Meal Configuration Panel */}
            <Card className="p-5">
              <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-base font-extrabold text-gray-900">
                    Individual Meal Purchase Settings (Non-Subscribers)
                  </h2>
                  <p className="text-xs text-gray-500">
                    Enable walk-in / single-meal orders independently per slot with optional daily caps &amp; cutoffs.
                  </p>
                </div>
                <Button variant="secondary" onClick={saveIndividualConfigs} disabled={!online}>
                  <Save className="h-4 w-4" />
                  <span>Save Single-Meal Config</span>
                </Button>
              </div>
              <div className="grid gap-3 md:grid-cols-3">
                {indConfigs.map((cfg, idx) => (
                  <div key={cfg.slot} className="space-y-3 rounded-xl border border-orange-200 bg-orange-50/30 p-4">
                    <div className="flex items-center justify-between">
                      <Badge tone="saffron">{cfg.slot}</Badge>
                      <Toggle
                        checked={cfg.is_enabled}
                        onChange={(next) =>
                          setIndConfigs((p) => p.map((x, i) => (i === idx ? { ...x, is_enabled: next } : x)))
                        }
                        label={cfg.is_enabled ? 'Enabled' : 'Disabled'}
                      />
                    </div>
                    <Input
                      label="Price (₹)"
                      type="number"
                      min={0}
                      value={cfg.price}
                      onChange={(e) =>
                        setIndConfigs((p) =>
                          p.map((x, i) => (i === idx ? { ...x, price: Number(e.target.value) } : x))
                        )
                      }
                    />
                    <div className="grid grid-cols-2 gap-2">
                      <Input
                        label="Daily Limit"
                        type="number"
                        min={1}
                        placeholder="No cap"
                        value={cfg.daily_limit ?? ''}
                        onChange={(e) =>
                          setIndConfigs((p) =>
                            p.map((x, i) =>
                              i === idx ? { ...x, daily_limit: e.target.value ? Number(e.target.value) : null } : x
                            )
                          )
                        }
                      />
                      <Input
                        label="Cutoff Time"
                        type="time"
                        value={cfg.cutoff_time ?? ''}
                        onChange={(e) =>
                          setIndConfigs((p) =>
                            p.map((x, i) => (i === idx ? { ...x, cutoff_time: e.target.value || null } : x))
                          )
                        }
                      />
                    </div>
                  </div>
                ))}
              </div>
            </Card>

          </>
        )}
      </div>

      {/* Edit Published Daily Menu Modal / Bottom Sheet */}
      <Modal
        open={Boolean(editingDaily)}
        onClose={() => {
          if (!savingEditDaily) setEditingDaily(null);
        }}
        title={`Edit ${
          editingDaily?.session_type === 'MORNING' || editingDaily?.slot === 'BREAKFAST'
            ? 'Morning / Breakfast'
            : editingDaily?.session_type === 'AFTERNOON' || editingDaily?.slot === 'LUNCH'
              ? 'Afternoon / Lunch'
              : 'Evening / Dinner'
        } Menu (${editingDaily?.menu_date || ''})`}
      >
        {editingDaily && (
          <form onSubmit={submitEditDailyMenu} className="space-y-4">
            {editDailyError && (
              <AlertBanner tone="error" onDismiss={() => setEditDailyError(null)}>
                {editDailyError}
              </AlertBanner>
            )}
            <div className="grid gap-3 sm:grid-cols-2">
              <Input
                label="Title (Optional)"
                value={editTitleText}
                maxLength={140}
                onChange={(e) => setEditTitleText(e.target.value)}
              />
              <Select
                label="Visibility Status"
                value={editMenuStatus}
                onChange={(e) => setEditMenuStatus(e.target.value as 'DRAFT' | 'PUBLISHED')}
              >
                <option value="PUBLISHED">Published (Live)</option>
                <option value="DRAFT">Draft (Hidden)</option>
              </Select>
            </div>
            <div>
              <div className="mb-1.5 flex items-center justify-between">
                <label className="block text-sm font-bold text-slate-800">Dishes</label>
                <span className="text-xs font-medium text-slate-500 tabular-nums">
                  {editDishesText.length}/500
                </span>
              </div>
              <Textarea
                required
                rows={3}
                maxLength={500}
                value={editDishesText}
                onChange={(e) => setEditDishesText(e.target.value)}
                className="text-base"
              />
            </div>

            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <label className="block space-y-1.5">
                <span className="block text-sm font-bold text-slate-800">Opening</span>
                <input
                  type="time"
                  required
                  value={editOpeningTime}
                  onChange={(e) => setEditOpeningTime(e.target.value)}
                  className="min-h-[48px] w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-base font-semibold text-slate-900 tabular-nums focus:border-[#16A34A] focus:outline-none"
                />
              </label>
              <label className="block space-y-1.5">
                <span className="block text-sm font-bold text-slate-800">Closing</span>
                <input
                  type="time"
                  required
                  value={editClosingTime}
                  onChange={(e) => setEditClosingTime(e.target.value)}
                  className="min-h-[48px] w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-base font-semibold text-slate-900 tabular-nums focus:border-[#16A34A] focus:outline-none"
                />
              </label>
              <Input
                label="Price (₹)"
                type="number"
                min={0}
                value={editMealPrice}
                onChange={(e) => setEditMealPrice(e.target.value)}
              />
              <Input
                label="Max Plates"
                type="number"
                min={1}
                value={editMaxPlates}
                onChange={(e) => setEditMaxPlates(e.target.value)}
              />
            </div>

            <Input
              label="Instructions (Optional)"
              maxLength={300}
              value={editInstructions}
              onChange={(e) => setEditInstructions(e.target.value)}
            />

            <div className="space-y-3 rounded-2xl border border-slate-200 bg-[#FAFBF9] p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-sm font-bold text-slate-900">Food Photo</p>
                <div className="flex flex-wrap gap-2">
                  <input
                    ref={editFileInputRef}
                    type="file"
                    accept="image/*"
                    onChange={handleEditPhotoPick}
                    className="hidden"
                  />
                  <Button
                    type="button"
                    variant="outline"
                    disabled={!online || savingEditDaily}
                    onClick={() => editFileInputRef.current?.click()}
                    className="min-h-[48px]"
                  >
                    <Camera className="h-4 w-4 text-[#15803D]" />
                    <span>
                      {editPhotoPreview || (editingDaily.photo_url && !editRemovePhoto) ? 'Replace Photo' : 'Add Photo'}
                    </span>
                  </Button>
                  {(editPhotoPreview || (editingDaily.photo_url && !editRemovePhoto)) && (
                    <Button
                      type="button"
                      variant="outline"
                      disabled={savingEditDaily}
                      onClick={() => {
                        setEditPhotoFile(null);
                        setEditPhotoPreview(null);
                        setEditRemovePhoto(true);
                      }}
                      className="min-h-[48px] border-red-200 text-[#E11D48] hover:bg-red-50"
                    >
                      <X className="h-4 w-4" />
                      <span>Remove Photo</span>
                    </Button>
                  )}
                </div>
              </div>

              {(editPhotoPreview || (editingDaily.photo_url && !editRemovePhoto)) ? (
                <img
                  src={editPhotoPreview || resolveAssetUrl(editingDaily.photo_url) || ''}
                  alt="Edited menu photo preview"
                  className="h-40 w-full rounded-xl border border-slate-200 object-cover"
                />
              ) : (
                <p className="text-xs text-slate-600">
                  {editRemovePhoto
                    ? 'Photo will be removed when saved (text-only menu stays live).'
                    : 'No photo attached (text-only menu).'}
                </p>
              )}
            </div>

            <div className="flex flex-wrap gap-2.5 pt-1">
              <Button
                type="button"
                variant="outline"
                disabled={savingEditDaily}
                onClick={() => setEditingDaily(null)}
                className="min-h-[48px] flex-1"
              >
                Cancel
              </Button>
              <Button type="submit" disabled={!online || savingEditDaily} className="min-h-[48px] flex-1">
                <Save className="h-4 w-4" />
                <span>{savingEditDaily ? 'Saving Changes...' : 'Save Changes'}</span>
              </Button>
            </div>
          </form>
        )}
      </Modal>

      {/* Two-Step Guard: Delete Daily Menu Confirmation Modal */}
      <Modal
        open={Boolean(deleteTargetDaily)}
        onClose={() => {
          if (!deletingDaily) setDeleteTargetDaily(null);
        }}
        title="Delete Daily Menu?"
      >
        {deleteTargetDaily && (
          <div className="space-y-4">
            <AlertBanner tone="warning" title="Storefront Menu Removal">
              This removes the published menu and its attached food photo from your storefront immediately.
            </AlertBanner>
            <div className="space-y-1.5 rounded-2xl border border-slate-200 bg-[#FAFBF9] p-4 text-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <Badge tone="emerald">
                  {deleteTargetDaily.session_type === 'EVENING' || deleteTargetDaily.slot === 'DINNER'
                    ? 'Evening / Dinner'
                    : 'Morning / Lunch'}
                </Badge>
                <span className="font-mono text-xs font-semibold text-slate-600">{deleteTargetDaily.menu_date}</span>
              </div>
              <p className="pt-1 font-semibold text-slate-900">
                {deleteTargetDaily.dishes_text || deleteTargetDaily.items_summary}
              </p>
            </div>
            <div className="flex flex-wrap gap-2.5">
              <Button
                type="button"
                variant="outline"
                disabled={deletingDaily}
                onClick={() => setDeleteTargetDaily(null)}
                className="min-h-[48px] flex-1"
              >
                Cancel
              </Button>
              <Button
                type="button"
                disabled={!online || deletingDaily}
                onClick={() => void confirmDeleteDailyMenu()}
                className="min-h-[48px] flex-1 bg-[#E11D48] text-white hover:bg-rose-700"
              >
                <Trash2 className="h-4 w-4" />
                <span>{deletingDaily ? 'Deleting...' : 'Delete Permanently'}</span>
              </Button>
            </div>
          </div>
        )}
      </Modal>
    </OwnerLayout>
  );
}
