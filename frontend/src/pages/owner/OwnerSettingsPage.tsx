import React, { useEffect, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Building2, Crop, Phone, QrCode, ShieldAlert, Sparkles, Upload } from 'lucide-react';
import { OwnerLayout } from '../../components/layout/Layouts';
import {
  Badge,
  Button,
  Card,
  Input,
  Skeleton,
  statusBadgeTone,
  Textarea,
  Toggle,
  useOnlineStatus,
} from '../../components/ui/Primitives';
import { QrCropModal } from '../../components/ui/QrCropModal';
import { useToast } from '../../context/ToastContext';
import { API_BASE_URL, ApiError, apiRequest, getAccessToken, resolveAssetUrl } from '../../lib/api';
import { MessChangeRequest } from '../../types';

interface OwnerProfileResponse {
  mess: {
    id: string;
    name: string;
    slug: string;
    category: string;
    registered_address: string;
    area: string;
    city: string;
    pincode: string;
    description?: string;
    contact_phone: string;
    upi_id?: string | null;
    upi_display_name?: string | null;
    upi_qr_url?: string | null;
    bank_account_holder?: string | null;
    bank_name?: string | null;
    bank_account_number?: string | null;
    bank_ifsc?: string | null;
    payout_mode?: 'LEDGER_MANUAL' | 'ROUTE_LINKED' | 'CASH_ONLY';
    razorpay_account_id?: string | null;
    payout_status?: 'PENDING_SETUP' | 'VERIFIED' | 'SUSPENDED';
    settlement_bank_ref?: string | null;
    is_open: boolean;
    is_listed: boolean;
    latitude?: number | null;
    longitude?: number | null;
    diet_summary?: string | null;
  };
  change_requests: MessChangeRequest[];
}

export function OwnerSettingsPage() {
  const { showToast } = useToast();
  const online = useOnlineStatus();
  const queryClient = useQueryClient();

  const { data, isLoading } = useQuery({
    queryKey: ['owner-profile'],
    queryFn: () => apiRequest<OwnerProfileResponse>('/owner/profile'),
  });

  const [ordinary, setOrdinary] = useState({
    description: '',
    area: '',
    city: '',
    pincode: '',
    upi_id: '',
    upi_display_name: '',
    latitude: '',
    longitude: '',
    diet_summary: 'VEG',
    is_open: true,
    is_listed: true,
  });

  const [sensitive, setSensitive] = useState({
    name: '',
    registered_address: '',
    reason: '',
  });

  const [phoneForm, setPhoneForm] = useState({ new_phone: '', otp_code: '', otpSent: false });
  const [paymentDetails, setPaymentDetails] = useState({
    upi_id: '',
    bank_account_holder: '',
    bank_name: '',
    bank_account_number: '',
    bank_ifsc: '',
  });
  const [qrUrl, setQrUrl] = useState<string | null>(null);
  const [rawQrSource, setRawQrSource] = useState<string | null>(null);
  const [cropOpen, setCropOpen] = useState(false);
  const [cropSrc, setCropSrc] = useState<string | null>(null);
  const [qrUploading, setQrUploading] = useState(false);
  const [savingPayDetails, setSavingPayDetails] = useState(false);
  const [savingOrdinary, setSavingOrdinary] = useState(false);
  const [savingSensitive, setSavingSensitive] = useState(false);
  const [phoneBusy, setPhoneBusy] = useState(false);

  useEffect(() => {
    if (data?.mess) {
      setOrdinary({
        description: data.mess.description || '',
        area: data.mess.area,
        city: data.mess.city,
        pincode: data.mess.pincode,
        upi_id: data.mess.upi_id || '',
        upi_display_name: data.mess.upi_display_name || '',
        latitude: data.mess.latitude != null ? String(data.mess.latitude) : '',
        longitude: data.mess.longitude != null ? String(data.mess.longitude) : '',
        diet_summary: data.mess.diet_summary || 'VEG',
        is_open: data.mess.is_open,
        is_listed: data.mess.is_listed,
      });
      setSensitive({
        name: data.mess.name,
        registered_address: data.mess.registered_address,
        reason: '',
      });
      setQrUrl(data.mess.upi_qr_url || null);
      setPaymentDetails({
        upi_id: data.mess.upi_id || '',
        bank_account_holder: data.mess.bank_account_holder || '',
        bank_name: data.mess.bank_name || '',
        bank_account_number: data.mess.bank_account_number || '',
        bank_ifsc: data.mess.bank_ifsc || '',
      });
    }
  }, [data]);

  const handleQrFileSelected = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    if (!['image/png', 'image/jpeg', 'image/webp'].includes(file.type.toLowerCase())) {
      showToast('Please select a PNG, JPG, or WebP QR image.', 'error');
      return;
    }
    const objUrl = URL.createObjectURL(file);
    setRawQrSource(objUrl);
    setCropSrc(objUrl);
    setCropOpen(true);
  };

  const openRecropModal = async () => {
    if (rawQrSource) {
      setCropSrc(rawQrSource);
      setCropOpen(true);
      return;
    }
    if (!qrUrl) return;
    const resolved = resolveAssetUrl(qrUrl);
    if (!resolved) return;
    try {
      const resp = await fetch(resolved);
      const blob = await resp.blob();
      const objUrl = URL.createObjectURL(blob);
      setRawQrSource(objUrl);
      setCropSrc(objUrl);
      setCropOpen(true);
    } catch {
      showToast('Could not load existing QR image for re-cropping. Please upload a new image.', 'error');
    }
  };

  const uploadCroppedQrPng = async (pngBlob: Blob) => {
    setQrUploading(true);
    try {
      const fd = new FormData();
      fd.append('file', pngBlob, 'upi-qr.png');
      const token = getAccessToken();
      const res = await fetch(`${API_BASE_URL}/owner/payment-qr`, {
        method: 'POST',
        headers: token ? { Authorization: `Bearer ${token}` } : {},
        body: fd,
        credentials: 'include',
      });
      const body = await res.json();
      if (!res.ok) {
        throw new Error(body?.error?.message || 'Failed to upload QR image');
      }
      setQrUrl(body.upi_qr_url);
      setCropOpen(false);
      showToast('Cropped UPI QR saved as lossless 1024×1024 PNG!', 'success');
      queryClient.invalidateQueries({ queryKey: ['owner-profile'] });
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Failed to upload QR image', 'error');
    } finally {
      setQrUploading(false);
    }
  };

  const savePaymentDetails = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingPayDetails(true);
    try {
      await apiRequest('/owner/payment-details', {
        method: 'PATCH',
        body: JSON.stringify(paymentDetails),
      });
      showToast('UPI ID & Bank details saved successfully!', 'success');
      queryClient.invalidateQueries({ queryKey: ['owner-profile'] });
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Failed to save payment details', 'error');
    } finally {
      setSavingPayDetails(false);
    }
  };

  const saveOrdinary = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingOrdinary(true);
    try {
      await apiRequest('/owner/profile', {
        method: 'PATCH',
        body: JSON.stringify({
          description: ordinary.description,
          area: ordinary.area,
          city: ordinary.city,
          pincode: ordinary.pincode,
          upi_id: ordinary.upi_id || undefined,
          upi_display_name: ordinary.upi_display_name || undefined,
          is_open: ordinary.is_open,
          is_listed: ordinary.is_listed,
          diet_summary: ordinary.diet_summary || undefined,
          latitude: ordinary.latitude.trim() ? Number(ordinary.latitude) : undefined,
          longitude: ordinary.longitude.trim() ? Number(ordinary.longitude) : undefined,
        }),
      });
      showToast('Ordinary settings updated live & recorded in audit log!', 'success');
      queryClient.invalidateQueries({ queryKey: ['owner-profile'] });
      queryClient.invalidateQueries({ queryKey: ['owner-dashboard'] });
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Update failed', 'error');
    } finally {
      setSavingOrdinary(false);
    }
  };

  const submitChangeRequest = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingSensitive(true);
    try {
      await apiRequest('/owner/profile/change-request', {
        method: 'POST',
        body: JSON.stringify({
          name: sensitive.name !== data?.mess.name ? sensitive.name : undefined,
          registered_address:
            sensitive.registered_address !== data?.mess.registered_address ? sensitive.registered_address : undefined,
          reason: sensitive.reason || undefined,
        }),
      });
      showToast('Sensitive change request submitted for Super Admin approval!', 'success');
      setSensitive((s) => ({ ...s, reason: '' }));
      queryClient.invalidateQueries({ queryKey: ['owner-profile'] });
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Submission failed', 'error');
    } finally {
      setSavingSensitive(false);
    }
  };

  const sendPhoneOtp = async () => {
    setPhoneBusy(true);
    try {
      await apiRequest('/owner/profile/phone/request-otp', {
        method: 'POST',
        body: JSON.stringify({ new_phone: phoneForm.new_phone }),
      });
      setPhoneForm((p) => ({ ...p, otpSent: true }));
      showToast('OTP sent! (Check backend server console in development mode)', 'info');
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Failed to send OTP', 'error');
    } finally {
      setPhoneBusy(false);
    }
  };

  const verifyPhoneOtp = async (e: React.FormEvent) => {
    e.preventDefault();
    setPhoneBusy(true);
    try {
      await apiRequest('/owner/profile/phone/verify', {
        method: 'POST',
        body: JSON.stringify({ new_phone: phoneForm.new_phone, otp_code: phoneForm.otp_code }),
      });
      showToast('Verified & updated contact phone!', 'success');
      setPhoneForm({ new_phone: '', otp_code: '', otpSent: false });
      queryClient.invalidateQueries({ queryKey: ['owner-profile'] });
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Invalid OTP', 'error');
    } finally {
      setPhoneBusy(false);
    }
  };

  return (
    <OwnerLayout>
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-extrabold text-[#0F3D2E]">Hybrid Mess Profile &amp; Settings</h1>
          <p className="text-sm text-gray-500">
            Ordinary operational fields update immediately; verified identity fields require Super Admin approval.
          </p>
        </div>

        {isLoading ? (
          <Skeleton className="h-72" />
        ) : (
          <div className="grid gap-6 lg:grid-cols-12">
            {/* Ordinary Updates */}
            <Card className="p-6 lg:col-span-6">
              <div className="mb-4 flex items-center justify-between">
                <h2 className="flex items-center gap-2 text-base font-extrabold text-gray-900">
                  <Sparkles className="h-4.5 w-4.5 text-[#16A34A]" />
                  <span>Ordinary Settings (Instant Save)</span>
                </h2>
                <Badge tone="emerald">Live Immediately</Badge>
              </div>
              <form onSubmit={saveOrdinary} className="space-y-4">
                <div className="flex flex-wrap gap-4 rounded-xl bg-[#FAFBF9] p-3">
                  <Toggle
                    checked={ordinary.is_open}
                    onChange={(next) => setOrdinary({ ...ordinary, is_open: next })}
                    label={ordinary.is_open ? 'Mess Open' : 'Temporarily Closed'}
                  />
                  <Toggle
                    checked={ordinary.is_listed}
                    onChange={(next) => setOrdinary({ ...ordinary, is_listed: next })}
                    label="Listed on Marketplace"
                  />
                </div>
                <div className="grid grid-cols-3 gap-3">
                  <Input
                    label="Area"
                    value={ordinary.area}
                    onChange={(e) => setOrdinary({ ...ordinary, area: e.target.value })}
                  />
                  <Input
                    label="City"
                    value={ordinary.city}
                    onChange={(e) => setOrdinary({ ...ordinary, city: e.target.value })}
                  />
                  <Input
                    label="Pincode"
                    value={ordinary.pincode}
                    onChange={(e) => setOrdinary({ ...ordinary, pincode: e.target.value })}
                  />
                </div>
                <div className="grid gap-3 sm:grid-cols-2">
                  <Input
                    label="Mess UPI ID (Direct Payments)"
                    value={ordinary.upi_id}
                    onChange={(e) => setOrdinary({ ...ordinary, upi_id: e.target.value.trim() })}
                    placeholder="e.g., yourmess@okicici"
                  />
                  <Input
                    label="UPI Payee Display Name"
                    value={ordinary.upi_display_name}
                    onChange={(e) => setOrdinary({ ...ordinary, upi_display_name: e.target.value })}
                    placeholder="e.g., Annapurna Mess"
                  />
                </div>
                <div className="grid gap-3 sm:grid-cols-3">
                  <label className="block space-y-1.5">
                    <span className="block text-sm font-semibold text-gray-700">Diet Type</span>
                    <select
                      value={ordinary.diet_summary}
                      onChange={(e) => setOrdinary({ ...ordinary, diet_summary: e.target.value })}
                      className="min-h-[48px] w-full rounded-xl border border-gray-300 bg-white px-3 text-base focus:border-[#15803D] focus:outline-none"
                    >
                      <option value="VEG">Pure Veg</option>
                      <option value="NON_VEG">Non-Veg</option>
                      <option value="BOTH">Veg &amp; Non-Veg</option>
                    </select>
                  </label>
                  <Input
                    label="Latitude (Optional)"
                    type="number"
                    step="0.00001"
                    value={ordinary.latitude}
                    onChange={(e) => setOrdinary({ ...ordinary, latitude: e.target.value })}
                    placeholder="21.3518"
                  />
                  <Input
                    label="Longitude (Optional)"
                    type="number"
                    step="0.00001"
                    value={ordinary.longitude}
                    onChange={(e) => setOrdinary({ ...ordinary, longitude: e.target.value })}
                    placeholder="74.8805"
                  />
                </div>
                <Textarea
                  label="Public Description"
                  rows={3}
                  value={ordinary.description}
                  onChange={(e) => setOrdinary({ ...ordinary, description: e.target.value })}
                />
                <Button type="submit" disabled={savingOrdinary || !online}>
                  {savingOrdinary ? 'Saving...' : 'Save Ordinary Changes'}
                </Button>
              </form>
            </Card>

            {/* Important Fields (Change Request) */}
            <Card className="p-6 lg:col-span-6">
              <div className="mb-4 flex items-center justify-between">
                <h2 className="flex items-center gap-2 text-base font-extrabold text-gray-900">
                  <ShieldAlert className="h-4.5 w-4.5 text-amber-600" />
                  <span>Important Details (Approval Required)</span>
                </h2>
                <Badge tone="amber">Super Admin Review</Badge>
              </div>
              <p className="mb-4 text-xs text-gray-600">
                Existing verified details stay live on the marketplace until Super Admin approves your change request.
              </p>
              <form onSubmit={submitChangeRequest} className="space-y-4">
                <Input
                  label="Mess Name"
                  value={sensitive.name}
                  onChange={(e) => setSensitive({ ...sensitive, name: e.target.value })}
                />
                <Textarea
                  label="Registered Address"
                  rows={2}
                  value={sensitive.registered_address}
                  onChange={(e) => setSensitive({ ...sensitive, registered_address: e.target.value })}
                />
                <Input
                  label="Reason for Change"
                  value={sensitive.reason}
                  onChange={(e) => setSensitive({ ...sensitive, reason: e.target.value })}
                  placeholder="e.g., Relocated to expanded dining hall"
                />
                <Button type="submit" variant="secondary" disabled={savingSensitive || !online}>
                  {savingSensitive ? 'Submitting...' : 'Submit Change Request'}
                </Button>
              </form>

              {(data?.change_requests || []).length > 0 && (
                <div className="mt-5 space-y-2 border-t border-gray-100 pt-4">
                  <p className="text-xs font-bold uppercase text-gray-500">Submitted Requests</p>
                  {data?.change_requests.map((cr) => (
                    <div key={cr.id} className="rounded-xl border border-gray-200 bg-[#FAFBF9] p-3 text-xs">
                      <div className="flex items-center justify-between">
                        <span className="font-bold text-gray-900">
                          Fields: {Object.keys(cr.new_values).join(', ')}
                        </span>
                        <Badge tone={statusBadgeTone(cr.status)}>{cr.status}</Badge>
                      </div>
                      {cr.review_note && <p className="mt-1 text-gray-600">Admin Note: {cr.review_note}</p>}
                    </div>
                  ))}
                </div>
              )}
            </Card>

            {/* UPI QR & Bank Details */}
            <Card className="p-6 lg:col-span-12">
              <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="flex items-center gap-2 text-base font-extrabold text-gray-900">
                    <QrCode className="h-4.5 w-4.5 text-[#16A34A]" />
                    <span>UPI QR &amp; Bank Details</span>
                  </h2>
                  <p className="text-xs text-gray-500">
                    Students scan your uploaded UPI QR during checkout and submit their Transaction ID for your approval.
                  </p>
                </div>
                <Badge tone={qrUrl || paymentDetails.upi_id ? 'emerald' : 'amber'}>
                  {qrUrl ? 'QR Uploaded' : paymentDetails.upi_id ? 'UPI ID Only' : 'No QR Uploaded'}
                </Badge>
              </div>

              <div className="grid gap-6 lg:grid-cols-12">
                <div className="flex flex-col items-center justify-center rounded-2xl border border-dashed border-emerald-300 bg-[#FAFBF9] p-5 text-center lg:col-span-4">
                  {qrUrl ? (
                    <div className="mb-3 rounded-xl border-4 border-white bg-white p-2 shadow-sm">
                      <img
                        src={resolveAssetUrl(qrUrl)}
                        alt="Mess UPI QR Code"
                        className="max-h-52 w-auto rounded-lg object-contain"
                      />
                    </div>
                  ) : (
                    <div className="mb-3 flex h-32 w-32 items-center justify-center rounded-2xl bg-emerald-50 text-[#15803D]">
                      <QrCode className="h-12 w-12" />
                    </div>
                  )}
                  <div className="flex flex-wrap items-center justify-center gap-2">
                    <label className="inline-flex min-h-[48px] cursor-pointer items-center justify-center gap-2 rounded-xl bg-[#0F3D2E] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#1B523F]">
                      <Upload className="h-4 w-4" />
                      <span>{qrUploading ? 'Uploading QR...' : qrUrl ? 'Replace QR' : 'Upload UPI QR Image'}</span>
                      <input
                        type="file"
                        accept="image/png,image/jpeg,image/webp"
                        disabled={qrUploading || !online}
                        onChange={handleQrFileSelected}
                        className="sr-only"
                      />
                    </label>
                    {(qrUrl || rawQrSource) && (
                      <Button
                        type="button"
                        variant="outline"
                        className="min-h-[48px]"
                        disabled={qrUploading || !online}
                        onClick={() => void openRecropModal()}
                      >
                        <Crop className="h-4 w-4" />
                        <span>Re-crop</span>
                      </Button>
                    )}
                  </div>
                  <p className="mt-2 text-xs text-gray-500">
                    Select any QR standee photo (PNG, JPG, WebP) to crop cleanly to 1024×1024 PNG
                  </p>
                </div>

                <form onSubmit={savePaymentDetails} className="space-y-4 lg:col-span-8">
                  <div className="grid gap-4 sm:grid-cols-2">
                    <Input
                      label="UPI ID (VPA)"
                      value={paymentDetails.upi_id}
                      onChange={(e) => setPaymentDetails({ ...paymentDetails, upi_id: e.target.value.trim() })}
                      placeholder="e.g., yourmess@okicici"
                    />
                    <Input
                      label="Bank Account Holder Name"
                      value={paymentDetails.bank_account_holder}
                      onChange={(e) => setPaymentDetails({ ...paymentDetails, bank_account_holder: e.target.value })}
                      placeholder="e.g., Account Holder Name"
                    />
                    <Input
                      label="Bank Name"
                      value={paymentDetails.bank_name}
                      onChange={(e) => setPaymentDetails({ ...paymentDetails, bank_name: e.target.value })}
                      placeholder="e.g., State Bank of India"
                    />
                    <Input
                      label="Bank Account Number"
                      value={paymentDetails.bank_account_number}
                      onChange={(e) =>
                        setPaymentDetails({ ...paymentDetails, bank_account_number: e.target.value })
                      }
                      placeholder="Private — never shown to students"
                    />
                    <Input
                      label="IFSC Code"
                      value={paymentDetails.bank_ifsc}
                      onChange={(e) =>
                        setPaymentDetails({ ...paymentDetails, bank_ifsc: e.target.value.toUpperCase() })
                      }
                      placeholder="e.g., SBIN0001234"
                      className="uppercase"
                    />
                  </div>
                  <Button type="submit" className="min-h-[48px]" disabled={savingPayDetails || !online}>
                    <Building2 className="h-4 w-4" />
                    <span>{savingPayDetails ? 'Saving...' : 'Save UPI & Bank Details'}</span>
                  </Button>
                </form>
              </div>
            </Card>

            {/* Phone OTP Verification */}
            <Card className="p-6 lg:col-span-6">
              <h2 className="mb-2 flex items-center gap-2 text-base font-extrabold text-gray-900">
                <Phone className="h-4.5 w-4.5 text-[#16A34A]" />
                <span>Verified Contact Phone (Current: {data?.mess.contact_phone})</span>
              </h2>
              <form onSubmit={verifyPhoneOtp} className="mt-3 flex flex-wrap items-end gap-3">
                <div className="min-w-[220px] flex-1">
                  <Input
                    label="New Contact Phone"
                    value={phoneForm.new_phone}
                    onChange={(e) => setPhoneForm({ ...phoneForm, new_phone: e.target.value })}
                    placeholder="Enter new 10-digit phone"
                  />
                </div>
                <Button
                  type="button"
                  variant="outline"
                  onClick={sendPhoneOtp}
                  disabled={phoneBusy || !phoneForm.new_phone || !online}
                >
                  {phoneBusy ? 'Sending...' : 'Send OTP'}
                </Button>
                {phoneForm.otpSent && (
                  <>
                    <div className="w-40">
                      <Input
                        label="Enter OTP"
                        value={phoneForm.otp_code}
                        onChange={(e) => setPhoneForm({ ...phoneForm, otp_code: e.target.value })}
                        placeholder="6-digit OTP"
                      />
                    </div>
                    <Button type="submit" disabled={phoneBusy || !phoneForm.otp_code || !online}>
                      {phoneBusy ? 'Verifying...' : 'Verify & Switch Phone'}
                    </Button>
                  </>
                )}
              </form>
            </Card>

            {/* Settlement & Payout Status (Route-Ready Read-Only) */}
            <Card className="p-6 lg:col-span-6">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-base font-extrabold text-gray-900">Settlement &amp; Payout Status</h2>
                <Badge tone={statusBadgeTone(data?.mess.payout_status || 'PENDING_SETUP')}>
                  {(data?.mess.payout_status || 'PENDING_SETUP').replace(/_/g, ' ')}
                </Badge>
              </div>
              <p className="mb-4 text-xs text-gray-600">
                Razorpay Route split settlements transfer digital meal/subscription earnings directly to your verified
                linked account (managed by Messora Super Admin).
              </p>
              <div className="grid gap-2.5 rounded-2xl border border-gray-200 bg-[#FAFBF9] p-4 text-sm">
                <div className="flex items-center justify-between">
                  <span className="text-gray-500">Payout Mode</span>
                  <Badge tone={data?.mess.payout_mode === 'ROUTE_LINKED' ? 'indigo' : 'slate'}>
                    {(data?.mess.payout_mode || 'LEDGER_MANUAL').replace(/_/g, ' ')}
                  </Badge>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-gray-500">Razorpay Linked Account</span>
                  <span className="font-mono text-xs font-bold text-[#0F3D2E]">
                    {data?.mess.razorpay_account_id || 'Not linked yet'}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-gray-500">Settlement Bank Ref</span>
                  <span className="font-semibold text-gray-900">
                    {data?.mess.settlement_bank_ref || 'Pending KYC setup'}
                  </span>
                </div>
              </div>
            </Card>
          </div>
        )}
      </div>

      <QrCropModal
        open={cropOpen}
        imageSrc={cropSrc}
        onClose={() => setCropOpen(false)}
        onConfirm={uploadCroppedQrPng}
        uploading={qrUploading}
      />
    </OwnerLayout>
  );
}
