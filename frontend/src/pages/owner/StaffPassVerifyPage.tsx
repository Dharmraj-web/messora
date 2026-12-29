import { useEffect, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import jsQR from 'jsqr';
import {
  AlertTriangle,
  Camera,
  CameraOff,
  CheckCircle2,
  Keyboard,
  QrCode,
  Utensils,
} from 'lucide-react';
import { OwnerLayout } from '../../components/layout/Layouts';
import {
  Badge,
  Button,
  Card,
  Select,
  Skeleton,
  statusBadgeTone,
  useOnlineStatus,
} from '../../components/ui/Primitives';
import { useToast } from '../../context/ToastContext';
import { ApiError, apiRequest } from '../../lib/api';
import { MealPassItem } from '../../types';

export function StaffPassVerifyPage() {
  const online = useOnlineStatus();
  const { showToast } = useToast();
  const queryClient = useQueryClient();

  const [mode, setMode] = useState<'SCAN' | 'CODE'>('CODE');
  const [fallbackCode, setFallbackCode] = useState('');
  const [mealSlot, setMealSlot] = useState<'BREAKFAST' | 'LUNCH' | 'DINNER'>('LUNCH');
  const [manualQr, setManualQr] = useState('');
  const [busy, setBusy] = useState(false);

  const [verifiedPass, setVerifiedPass] = useState<MealPassItem | null>(null);
  const [redeemedPass, setRedeemedPass] = useState<MealPassItem | null>(null);
  const [atomicMode, setAtomicMode] = useState(true);
  const [verifyError, setVerifyError] = useState<{ code: string; message: string } | null>(null);

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [cameraError, setCameraError] = useState<string | null>(null);

  const { data: todayData, isLoading } = useQuery({
    queryKey: ['owner-passes-today'],
    queryFn: () =>
      apiRequest<{ date: string; total_today: number; served_count: number; passes: MealPassItem[] }>(
        '/owner/passes/today'
      ),
  });

  const verifyPayload = async (body: { qr_payload?: string; fallback_code?: string; meal_slot?: string }) => {
    if (busy) return;
    setBusy(true);
    setVerifyError(null);
    setVerifiedPass(null);
    setRedeemedPass(null);
    try {
      if (atomicMode) {
        const res = await apiRequest<{ redeemed: boolean; message: string; pass: MealPassItem }>('/passes/redeem', {
          method: 'POST',
          body: JSON.stringify(body),
        });
        setRedeemedPass(res.pass);
        setFallbackCode('');
        setManualQr('');
        showToast(`${res.pass.student_name}'s ${res.pass.meal_slot} meal redeemed & attendance saved!`, 'success');
      } else {
        const res = await apiRequest<MealPassItem>('/passes/verify', {
          method: 'POST',
          body: JSON.stringify(body),
        });
        setVerifiedPass(res);
        showToast('Pass Verified! Tap Confirm Meal Served.', 'success');
      }
      queryClient.invalidateQueries({ queryKey: ['owner-passes-today'] });
      queryClient.invalidateQueries({ queryKey: ['owner-attendance'] });
      queryClient.invalidateQueries({ queryKey: ['owner-attendance-summary'] });
      queryClient.invalidateQueries({ queryKey: ['owner-dashboard'] });
    } catch (err) {
      const apiErr = err instanceof ApiError ? err : new ApiError(400, 'VERIFY_FAILED', 'Verification failed');
      setVerifyError({ code: apiErr.code, message: apiErr.message });
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    if (mode !== 'SCAN') return;
    let active = true;
    let stream: MediaStream | null = null;
    let rafId = 0;

    const startCamera = async () => {
      try {
        setCameraError(null);
        stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' } });
        if (!active || !videoRef.current) return;
        videoRef.current.srcObject = stream;
        await videoRef.current.play();

        const tick = () => {
          if (!active || !videoRef.current || !canvasRef.current) return;
          const v = videoRef.current;
          if (v.readyState === v.HAVE_ENOUGH_DATA) {
            const c = canvasRef.current;
            c.width = v.videoWidth;
            c.height = v.videoHeight;
            const ctx = c.getContext('2d');
            if (ctx) {
              ctx.drawImage(v, 0, 0, c.width, c.height);
              const imgData = ctx.getImageData(0, 0, c.width, c.height);
              const code = jsQR(imgData.data, imgData.width, imgData.height);
              if (code?.data && code.data.startsWith('MSR1|')) {
                setMode('CODE');
                verifyPayload({ qr_payload: code.data });
                return;
              }
            }
          }
          rafId = requestAnimationFrame(tick);
        };
        rafId = requestAnimationFrame(tick);
      } catch {
        setCameraError('Camera unavailable or permission denied — use the 6-digit code keypad below.');
      }
    };

    startCamera();
    return () => {
      active = false;
      cancelAnimationFrame(rafId);
      stream?.getTracks().forEach((t) => t.stop());
    };
  }, [mode]);

  const confirmServed = async () => {
    if (!verifiedPass) return;
    setBusy(true);
    try {
      const served = await apiRequest<MealPassItem>(`/passes/${verifiedPass.id}/serve`, { method: 'POST' });
      setVerifiedPass(null);
      setFallbackCode('');
      setManualQr('');
      showToast(`${served.student_name}'s ${served.meal_slot} meal confirmed SERVED!`, 'success');
      queryClient.invalidateQueries({ queryKey: ['owner-passes-today'] });
      queryClient.invalidateQueries({ queryKey: ['owner-dashboard'] });
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Failed to confirm served', 'error');
    } finally {
      setBusy(false);
    }
  };

  const appendDigit = (d: string) => {
    if (fallbackCode.length < 6) setFallbackCode((prev) => prev + d);
  };

  return (
    <OwnerLayout>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-extrabold text-[#0F3D2E]">Verify Meal Pass</h1>
            <p className="text-sm text-gray-500">Scan student&apos;s rotating QR or enter the 6-digit counter code.</p>
          </div>
          {todayData && (
            <div className="flex items-center gap-2">
              <Badge tone="emerald" className="tabular-nums">
                Served Today: {todayData.served_count}
              </Badge>
              <Badge tone="slate" className="tabular-nums">
                Claimed Today: {todayData.total_today}
              </Badge>
            </div>
          )}
        </div>

        {/* Mode Toggle + Atomic 1-Scan Switch */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="grid w-full max-w-md grid-cols-2 gap-2">
            <Button variant={mode === 'SCAN' ? 'secondary' : 'outline'} onClick={() => setMode('SCAN')}>
              <Camera className="h-4 w-4" />
              <span>Scan Live QR</span>
            </Button>
            <Button variant={mode === 'CODE' ? 'secondary' : 'outline'} onClick={() => setMode('CODE')}>
              <Keyboard className="h-4 w-4" />
              <span>Enter 6-Digit Code</span>
            </Button>
          </div>
          <button
            type="button"
            onClick={() => setAtomicMode((v) => !v)}
            className={`min-h-[44px] rounded-xl border px-3.5 py-2 text-xs font-extrabold transition ${
              atomicMode
                ? 'border-[#15803D] bg-emerald-50 text-[#0F3D2E]'
                : 'border-slate-300 bg-white text-slate-700'
            }`}
          >
            {atomicMode ? '⚡ Instant Atomic Redeem (1-Scan)' : '2-Step Verify → Serve'}
          </button>
        </div>

        <div className="grid gap-6 lg:grid-cols-12">
          {/* Scanner / Keypad Card */}
          <Card className="p-5 lg:col-span-6">
            {mode === 'SCAN' ? (
              <div className="space-y-4">
                <div className="relative flex aspect-square max-h-80 w-full items-center justify-center overflow-hidden rounded-2xl bg-[#0F3D2E] text-white">
                  {cameraError ? (
                    <div className="space-y-2 p-6 text-center">
                      <CameraOff className="mx-auto h-8 w-8 text-amber-300" />
                      <p className="text-xs text-emerald-100">{cameraError}</p>
                    </div>
                  ) : (
                    <>
                      <video ref={videoRef} className="h-full w-full object-cover" playsInline muted />
                      <canvas ref={canvasRef} className="hidden" />
                      <div className="pointer-events-none absolute inset-8 rounded-2xl border-2 border-[#4ADE80]" />
                    </>
                  )}
                </div>

                {/* Paste QR fallback for desktop testing */}
                <div className="flex gap-2">
                  <input
                    type="text"
                    value={manualQr}
                    onChange={(e) => setManualQr(e.target.value)}
                    placeholder="Or paste MSR1|... token to test"
                    className="min-h-[44px] flex-1 rounded-xl border border-gray-300 px-3 text-sm"
                  />
                  <Button
                    disabled={!online || !manualQr.trim() || busy}
                    onClick={() => verifyPayload({ qr_payload: manualQr.trim() })}
                  >
                    <QrCode className="h-4 w-4" />
                    <span>Verify</span>
                  </Button>
                </div>
              </div>
            ) : (
              <div className="space-y-4">
                <Select
                  label="Meal Slot"
                  value={mealSlot}
                  onChange={(e) => setMealSlot(e.target.value as 'BREAKFAST' | 'LUNCH' | 'DINNER')}
                >
                  <option value="BREAKFAST">Breakfast</option>
                  <option value="LUNCH">Lunch</option>
                  <option value="DINNER">Dinner</option>
                </Select>

                <div className="rounded-2xl border border-gray-200 bg-[#FAFBF9] p-4 text-center">
                  <p className="text-xs font-bold uppercase text-gray-500">Enter Student&apos;s 6-Digit Code</p>
                  <input
                    type="text"
                    inputMode="numeric"
                    maxLength={6}
                    value={fallbackCode}
                    onChange={(e) => setFallbackCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
                    placeholder="••••••"
                    className="mt-2 w-full bg-transparent text-center text-3xl font-extrabold tracking-[0.4em] text-[#0F3D2E] tabular-nums focus:outline-none"
                  />
                </div>

                <div className="grid grid-cols-3 gap-2">
                  {['1', '2', '3', '4', '5', '6', '7', '8', '9', 'Clear', '0', '⌫'].map((k) => (
                    <button
                      key={k}
                      type="button"
                      onClick={() => {
                        if (k === 'Clear') setFallbackCode('');
                        else if (k === '⌫') setFallbackCode((p) => p.slice(0, -1));
                        else appendDigit(k);
                      }}
                      className="min-h-[48px] rounded-xl border border-gray-200 bg-white text-base font-bold text-gray-900 hover:bg-gray-50"
                    >
                      {k}
                    </button>
                  ))}
                </div>

                <Button
                  className="w-full min-h-[52px]"
                  disabled={!online || fallbackCode.length !== 6 || busy}
                  onClick={() => verifyPayload({ fallback_code: fallbackCode, meal_slot: mealSlot })}
                >
                  {atomicMode ? 'Redeem & Mark Attendance' : 'Verify 6-Digit Code'}
                </Button>
              </div>
            )}
          </Card>

          {/* Verification / Atomic Redemption Result Sheet */}
          <div className="space-y-4 lg:col-span-6">
            {redeemedPass && (
              <Card className="space-y-3 border-2 border-[#16A34A] bg-emerald-50/80 p-6">
                <div className="flex items-center justify-between">
                  <span className="inline-flex items-center gap-2 text-lg font-extrabold text-[#0F3D2E]">
                    <CheckCircle2 className="h-6 w-6 text-[#15803D]" />
                    Meal Redeemed &amp; Attendance Logged!
                  </span>
                  <Badge tone="emerald">SERVED</Badge>
                </div>
                <div className="rounded-2xl bg-white p-4 text-sm">
                  <p className="text-xl font-extrabold text-gray-900">{redeemedPass.student_name}</p>
                  <p className="text-xs text-gray-600 tabular-nums">
                    {redeemedPass.student_mobile_masked} • {redeemedPass.plan_or_order_label}
                  </p>
                  <div className="mt-2 flex items-center gap-2">
                    <Badge tone="emerald">{redeemedPass.meal_slot}</Badge>
                    <span className="text-xs font-semibold text-gray-600 tabular-nums">
                      {redeemedPass.served_at ? new Date(redeemedPass.served_at).toLocaleTimeString() : redeemedPass.meal_date}
                    </span>
                  </div>
                </div>
              </Card>
            )}

            {verifiedPass && (
              <Card className="space-y-4 border-2 border-[#16A34A] bg-emerald-50/70 p-6">
                <div className="flex items-center justify-between">
                  <span className="inline-flex items-center gap-2 text-lg font-extrabold text-[#15803D]">
                    <CheckCircle2 className="h-6 w-6" />
                    Pass Verified!
                  </span>
                  <Badge tone={verifiedPass.entitlement_type === 'SUBSCRIPTION' ? 'indigo' : 'saffron'}>
                    {verifiedPass.entitlement_type === 'SUBSCRIPTION' ? 'Subscription' : 'Paid Single Meal'}
                  </Badge>
                </div>

                <div className="rounded-2xl bg-white p-4 text-sm">
                  <p className="text-xl font-extrabold text-gray-900">{verifiedPass.student_name}</p>
                  <p className="text-xs text-gray-500 tabular-nums">
                    {verifiedPass.student_mobile_masked} • {verifiedPass.plan_or_order_label}
                  </p>
                  <div className="mt-2 flex items-center gap-2">
                    <Badge tone="emerald">{verifiedPass.meal_slot}</Badge>
                    <span className="text-xs font-semibold text-gray-600 tabular-nums">{verifiedPass.meal_date}</span>
                  </div>
                </div>

                <Button
                  className="w-full min-h-[56px] text-base"
                  disabled={!online || busy}
                  onClick={confirmServed}
                >
                  <Utensils className="h-5 w-5" />
                  <span>{busy ? 'Confirming...' : 'Confirm Meal Served'}</span>
                </Button>
              </Card>
            )}

            {verifyError && (
              <Card className="space-y-2 border-2 border-red-400 bg-red-50 p-6 text-red-950">
                <div className="flex items-center gap-2 text-lg font-extrabold text-red-700">
                  <AlertTriangle className="h-6 w-6" />
                  <span>Verification Blocked ({verifyError.code})</span>
                </div>
                <p className="text-sm font-medium">{verifyError.message}</p>
              </Card>
            )}

            {/* Today's Pass Feed */}
            <Card className="p-5">
              <h2 className="mb-3 text-base font-extrabold text-gray-900">Today&apos;s Meal Passes</h2>
              {isLoading ? (
                <Skeleton className="h-40" />
              ) : !todayData || todayData.passes.length === 0 ? (
                <p className="text-sm text-gray-500">No passes claimed or generated today yet.</p>
              ) : (
                <div className="max-h-80 space-y-2.5 overflow-y-auto pr-1">
                  {todayData.passes.map((p) => (
                    <div
                      key={p.id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-gray-200 bg-[#FAFBF9] px-3.5 py-2.5 text-xs"
                    >
                      <div>
                        <p className="font-bold text-gray-900">
                          {p.student_name} • {p.meal_slot}
                        </p>
                        <p className="text-gray-500 tabular-nums">
                          Code {p.fallback_code} •{' '}
                          {p.entitlement_type === 'SUBSCRIPTION' ? 'Subscription' : 'Single Meal'}
                        </p>
                      </div>
                      <Badge tone={statusBadgeTone(p.status)}>{p.status}</Badge>
                    </div>
                  ))}
                </div>
              )}
            </Card>
          </div>
        </div>
      </div>
    </OwnerLayout>
  );
}
