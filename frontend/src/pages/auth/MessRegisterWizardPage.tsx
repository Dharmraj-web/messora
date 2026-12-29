import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  ArrowLeft,
  ArrowRight,
  Building2,
  CheckCircle2,
  Plus,
  Trash2,
  Upload,
  UserPlus,
} from 'lucide-react';
import { PublicLayout } from '../../components/layout/Layouts';
import { EmailOtpVerification } from '../../components/ui/EmailOtpVerification';
import {
  Badge,
  Button,
  Card,
  Input,
  MessoraLogo,
  Select,
  Textarea,
  Toggle,
  useOnlineStatus,
} from '../../components/ui/Primitives';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { ApiError, apiRequest, uploadAsset } from '../../lib/api';
import { AuthResponse, EmployeePermissionKey } from '../../types';

const PERMISSION_OPTIONS: { key: EmployeePermissionKey; label: string }[] = [
  { key: 'MANAGE_MEAL_PASSES', label: 'Manage Meal Passes' },
  { key: 'MANAGE_STUDENTS', label: 'Manage Students' },
  { key: 'MANAGE_MENU', label: 'Manage Menu & Pricing' },
  { key: 'MANAGE_PAYMENTS', label: 'Manage Payments' },
  { key: 'VIEW_REPORTS', label: 'View Reports' },
  { key: 'MANAGE_COMPLAINTS', label: 'Manage Complaints' },
];

interface DraftEmployee {
  full_name: string;
  mobile_number: string;
  email: string;
  username: string;
  password: string;
  permissions: EmployeePermissionKey[];
}

export function MessRegisterWizardPage() {
  const [step, setStep] = useState<1 | 2 | 3 | 4>(1);
  const [submitting, setSubmitting] = useState(false);
  const [emailToken, setEmailToken] = useState<string | null>(null);
  const { setSession } = useAuth();
  const { showToast } = useToast();
  const navigate = useNavigate();
  const online = useOnlineStatus();

  const [owner, setOwner] = useState({
    owner_full_name: '',
    owner_mobile: '',
    owner_email: '',
    owner_password: '',
  });

  const [mess, setMess] = useState({
    mess_name: '',
    category: 'PRIVATE_STUDENT',
    registered_address: '',
    area: '',
    city: 'Shirpur',
    pincode: '425405',
    description: '',
    contact_phone: '',
    upi_id: '',
    available_slots: ['BREAKFAST', 'LUNCH', 'DINNER'] as string[],
    legal_owner: '',
    photo_url: '',
    doc_name: '',
    doc_url: '',
  });

  const [addEmployees, setAddEmployees] = useState(false);
  const [employees, setEmployees] = useState<DraftEmployee[]>([
    {
      full_name: '',
      mobile_number: '',
      email: '',
      username: '',
      password: '',
      permissions: ['MANAGE_MENU', 'MANAGE_MEAL_PASSES'],
    },
  ]);

  const toggleSlot = (slot: string) => {
    setMess((prev) => {
      const exists = prev.available_slots.includes(slot);
      const next = exists ? prev.available_slots.filter((s) => s !== slot) : [...prev.available_slots, slot];
      return { ...prev, available_slots: next.length ? next : prev.available_slots };
    });
  };

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>, kind: 'photo' | 'document') => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const res = await uploadAsset(file, kind);
      if (kind === 'photo') {
        setMess((p) => ({ ...p, photo_url: res.file_url }));
        showToast('Mess photo uploaded.', 'success');
      } else {
        setMess((p) => ({ ...p, doc_name: res.file_name, doc_url: res.file_url }));
        showToast('Verification document uploaded.', 'success');
      }
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Upload failed', 'error');
    }
  };

  const toggleEmployeePerm = (idx: number, perm: EmployeePermissionKey) => {
    setEmployees((prev) =>
      prev.map((emp, i) => {
        if (i !== idx) return emp;
        const has = emp.permissions.includes(perm);
        return {
          ...emp,
          permissions: has ? emp.permissions.filter((p) => p !== perm) : [...emp.permissions, perm],
        };
      })
    );
  };

  const handleSubmit = async () => {
    setSubmitting(true);
    try {
      const authRes = await apiRequest<AuthResponse>('/messes/register', {
        method: 'POST',
        skipAuth: true,
        body: JSON.stringify({
          owner_full_name: owner.owner_full_name,
          owner_mobile: owner.owner_mobile,
          owner_email: owner.owner_email,
          email_verification_token: emailToken,
          owner_password: owner.owner_password,
          mess_name: mess.mess_name,
          category: mess.category,
          registered_address: mess.registered_address,
          area: mess.area,
          city: mess.city,
          pincode: mess.pincode,
          description: mess.description || undefined,
          contact_phone: mess.contact_phone || owner.owner_mobile,
          upi_id: mess.upi_id.trim() || undefined,
          available_slots: mess.available_slots,
          ownership_info: { legal_owner: mess.legal_owner || owner.owner_full_name },
          photos: mess.photo_url ? [{ photo_url: mess.photo_url, is_cover: true }] : [],
          documents: mess.doc_url
            ? [{ doc_type: 'VERIFICATION', file_name: mess.doc_name, file_url: mess.doc_url }]
            : [],
          add_employees: addEmployees,
          employees: addEmployees
            ? employees
                .filter((e) => e.full_name && e.username && e.password)
                .map((e) => ({
                  ...e,
                  email: e.email || undefined,
                }))
            : [],
        }),
      });
      setSession(authRes);
      showToast('Mess registered! Pending Super Admin approval.', 'success');
      navigate('/owner/dashboard');
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Registration failed', 'error');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <PublicLayout>
      <div className="mx-auto max-w-3xl px-4 py-8 sm:px-6">
        <div className="mb-6 space-y-3">
          <MessoraLogo variant="horizontal" surface="light" size="md" subtitle="Partner Onboarding" />
          <div>
            <Badge tone="emerald">4-Step Partner Onboarding</Badge>
            <h1 className="mt-2 text-2xl font-extrabold text-[#0F3D2E] sm:text-3xl">Register Your Mess on Messora</h1>
          <p className="text-sm text-gray-500">
            Launch your digital menu, single-meal storefront, and student subscription plans.
          </p>
          </div>
        </div>

        {/* Stepper Indicator */}
        <div className="mb-6 grid grid-cols-4 gap-2">
          {[
            { num: 1, title: 'Owner' },
            { num: 2, title: 'Mess Info' },
            { num: 3, title: 'Staff (Opt.)' },
            { num: 4, title: 'Submit' },
          ].map((s) => (
            <div
              key={s.num}
              className={`rounded-xl border px-3 py-2 text-center text-xs font-bold ${
                step === s.num
                  ? 'border-[#16A34A] bg-emerald-50 text-[#0F3D2E]'
                  : step > s.num
                    ? 'border-emerald-200 bg-[#0F3D2E] text-white'
                    : 'border-gray-200 bg-white text-gray-400'
              }`}
            >
              {s.num}. {s.title}
            </div>
          ))}
        </div>

        <Card className="p-6 sm:p-8">
          {step === 1 && (
            <div className="space-y-4">
              <h2 className="text-lg font-extrabold text-gray-900">Step 1: Mess Owner Account</h2>

              <div className="grid gap-4 sm:grid-cols-2">
                <Input
                  label="Owner Full Name"
                  required
                  value={owner.owner_full_name}
                  onChange={(e) => setOwner({ ...owner, owner_full_name: e.target.value })}
                  placeholder="e.g., Full Name"
                />
                <Input
                  label="Mobile Number"
                  required
                  value={owner.owner_mobile}
                  onChange={(e) => setOwner({ ...owner, owner_mobile: e.target.value })}
                  placeholder="10-digit mobile"
                />
              </div>

              <EmailOtpVerification
                label="Owner Email Address"
                email={owner.owner_email}
                onEmailChange={(val) => setOwner({ ...owner, owner_email: val })}
                purpose="OWNER_REGISTER"
                verificationToken={emailToken}
                onVerified={(tok, verifiedEmail) => {
                  setEmailToken(tok);
                  setOwner((prev) => ({ ...prev, owner_email: verifiedEmail }));
                }}
                onReset={() => setEmailToken(null)}
                placeholder="owner@mess.in"
              />

              <Input
                label="Password"
                type="password"
                required
                value={owner.owner_password}
                onChange={(e) => setOwner({ ...owner, owner_password: e.target.value })}
                placeholder="Minimum 6 characters"
              />

              <div className="flex justify-end pt-2">
                <Button
                  disabled={!emailToken}
                  onClick={() => {
                    if (!owner.owner_full_name || !owner.owner_mobile || !emailToken || owner.owner_password.length < 6) {
                      showToast('Please verify your email OTP and complete all owner fields (password min 6 chars).', 'error');
                      return;
                    }
                    setStep(2);
                  }}
                >
                  <span>Next: Mess Information</span>
                  <ArrowRight className="h-4 w-4" />
                </Button>
              </div>
            </div>
          )}

          {step === 2 && (
            <div className="space-y-4">
              <h2 className="flex items-center gap-2 text-lg font-extrabold text-gray-900">
                <Building2 className="h-5 w-5 text-[#16A34A]" />
                <span>Step 2: Mess Details &amp; Verification</span>
              </h2>
              <div className="grid gap-4 sm:grid-cols-2">
                <Input
                  label="Mess Name"
                  required
                  value={mess.mess_name}
                  onChange={(e) => setMess({ ...mess, mess_name: e.target.value })}
                  placeholder="e.g., Annapurna Mess"
                />
                <Select
                  label="Mess Category"
                  value={mess.category}
                  onChange={(e) => setMess({ ...mess, category: e.target.value })}
                >
                  <option value="COLLEGE">College Mess</option>
                  <option value="PRIVATE_STUDENT">Private Student Mess</option>
                  <option value="HOSTEL">Hostel Mess</option>
                  <option value="PG">PG Mess</option>
                  <option value="TRADITIONAL">Traditional Dining Hall</option>
                  <option value="OTHER">Other</option>
                </Select>
              </div>

              <Textarea
                label="Registered Full Address"
                rows={2}
                value={mess.registered_address}
                onChange={(e) => setMess({ ...mess, registered_address: e.target.value })}
                placeholder="Shop/Plot number, street, landmark"
              />

              <div className="grid gap-4 sm:grid-cols-3">
                <Input
                  label="Area / Locality"
                  value={mess.area}
                  onChange={(e) => setMess({ ...mess, area: e.target.value })}
                  placeholder="e.g., Near SVKM Gate"
                />
                <Input
                  label="City"
                  value={mess.city}
                  onChange={(e) => setMess({ ...mess, city: e.target.value })}
                />
                <Input
                  label="Pincode"
                  value={mess.pincode}
                  onChange={(e) => setMess({ ...mess, pincode: e.target.value })}
                />
              </div>

              <div className="grid gap-4 sm:grid-cols-2">
                <Input
                  label="Public Contact Phone"
                  value={mess.contact_phone}
                  onChange={(e) => setMess({ ...mess, contact_phone: e.target.value })}
                  placeholder={owner.owner_mobile || 'Contact phone'}
                />
                <Input
                  label="Mess UPI ID (Optional)"
                  value={mess.upi_id}
                  onChange={(e) => setMess({ ...mess, upi_id: e.target.value.trim() })}
                  placeholder="e.g., yourmess@okicici"
                />
                <Input
                  label="Legal Owner / FSSAI Reference"
                  value={mess.legal_owner}
                  onChange={(e) => setMess({ ...mess, legal_owner: e.target.value })}
                  placeholder={owner.owner_full_name}
                />
              </div>

              <Textarea
                label="Description"
                rows={2}
                value={mess.description}
                onChange={(e) => setMess({ ...mess, description: e.target.value })}
                placeholder="Tell students about your thali style, hygiene, and special meals..."
              />

              <div>
                <span className="mb-2 block text-sm font-semibold text-gray-700">Available Meal Slots</span>
                <div className="flex flex-wrap gap-2">
                  {['BREAKFAST', 'LUNCH', 'DINNER'].map((s) => {
                    const active = mess.available_slots.includes(s);
                    return (
                      <button
                        key={s}
                        type="button"
                        onClick={() => toggleSlot(s)}
                        className={`min-h-[42px] rounded-xl border px-4 py-2 text-xs font-bold ${
                          active
                            ? 'border-[#16A34A] bg-emerald-50 text-[#15803D]'
                            : 'border-gray-200 bg-white text-gray-500'
                        }`}
                      >
                        {s}
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="grid gap-4 sm:grid-cols-2">
                <label className="flex cursor-pointer flex-col items-center justify-center rounded-xl border border-dashed border-gray-300 bg-gray-50 p-4 text-center hover:border-[#16A34A]">
                  <Upload className="h-5 w-5 text-[#16A34A]" />
                  <span className="mt-1 text-xs font-bold text-gray-700">
                    {mess.photo_url ? 'Cover Photo Uploaded ✓' : 'Upload Cover Photo (Optional)'}
                  </span>
                  <input type="file" accept="image/*" className="hidden" onChange={(e) => handleUpload(e, 'photo')} />
                </label>
                <label className="flex cursor-pointer flex-col items-center justify-center rounded-xl border border-dashed border-gray-300 bg-gray-50 p-4 text-center hover:border-[#16A34A]">
                  <Upload className="h-5 w-5 text-[#16A34A]" />
                  <span className="mt-1 text-xs font-bold text-gray-700">
                    {mess.doc_name ? `Doc: ${mess.doc_name}` : 'Upload Verification Doc (Private)'}
                  </span>
                  <input
                    type="file"
                    accept=".pdf,image/*"
                    className="hidden"
                    onChange={(e) => handleUpload(e, 'document')}
                  />
                </label>
              </div>

              <div className="flex justify-between pt-2">
                <Button variant="outline" onClick={() => setStep(1)}>
                  <ArrowLeft className="h-4 w-4" />
                  <span>Back</span>
                </Button>
                <Button
                  onClick={() => {
                    if (!mess.mess_name || !mess.registered_address || !mess.area || !mess.pincode) {
                      showToast('Please enter mess name, address, area, and pincode.', 'error');
                      return;
                    }
                    setStep(3);
                  }}
                >
                  <span>Next: Staff Setup</span>
                  <ArrowRight className="h-4 w-4" />
                </Button>
              </div>
            </div>
          )}

          {step === 3 && (
            <div className="space-y-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h2 className="flex items-center gap-2 text-lg font-extrabold text-gray-900">
                    <UserPlus className="h-5 w-5 text-[#16A34A]" />
                    <span>Step 3: Do you want to add employees?</span>
                  </h2>
                  <p className="text-xs text-gray-500">
                    Employees are completely optional — you can run solo or add/edit staff later anytime.
                  </p>
                </div>
                <Toggle
                  checked={addEmployees}
                  onChange={setAddEmployees}
                  label={addEmployees ? 'Yes, add staff' : 'No, run solo'}
                />
              </div>

              {addEmployees ? (
                <div className="space-y-4">
                  {employees.map((emp, idx) => (
                    <Card key={idx} className="space-y-3 border-emerald-200 bg-emerald-50/30 p-4">
                      <div className="flex items-center justify-between">
                        <span className="text-sm font-bold text-[#0F3D2E]">Employee #{idx + 1}</span>
                        {employees.length > 1 && (
                          <button
                            type="button"
                            onClick={() => setEmployees((prev) => prev.filter((_, i) => i !== idx))}
                            className="text-red-600 hover:text-red-700"
                          >
                            <Trash2 className="h-4 w-4" />
                          </button>
                        )}
                      </div>
                      <div className="grid gap-3 sm:grid-cols-2">
                        <Input
                          label="Full Name"
                          value={emp.full_name}
                          onChange={(e) =>
                            setEmployees((p) => p.map((x, i) => (i === idx ? { ...x, full_name: e.target.value } : x)))
                          }
                        />
                        <Input
                          label="Mobile Number"
                          value={emp.mobile_number}
                          onChange={(e) =>
                            setEmployees((p) =>
                              p.map((x, i) => (i === idx ? { ...x, mobile_number: e.target.value } : x))
                            )
                          }
                        />
                        <Input
                          label="Employee Username"
                          value={emp.username}
                          onChange={(e) =>
                            setEmployees((p) => p.map((x, i) => (i === idx ? { ...x, username: e.target.value } : x)))
                          }
                          placeholder="e.g., mess_staff_1"
                        />
                        <Input
                          label="Password"
                          type="password"
                          value={emp.password}
                          onChange={(e) =>
                            setEmployees((p) => p.map((x, i) => (i === idx ? { ...x, password: e.target.value } : x)))
                          }
                        />
                      </div>
                      <div>
                        <span className="mb-1.5 block text-xs font-bold uppercase tracking-wide text-gray-600">
                          Assigned Permissions
                        </span>
                        <div className="grid gap-2 sm:grid-cols-2">
                          {PERMISSION_OPTIONS.map((p) => (
                            <label key={p.key} className="flex items-center gap-2 text-xs font-semibold text-gray-700">
                              <input
                                type="checkbox"
                                checked={emp.permissions.includes(p.key)}
                                onChange={() => toggleEmployeePerm(idx, p.key)}
                                className="h-4 w-4 accent-[#16A34A]"
                              />
                              <span>{p.label}</span>
                            </label>
                          ))}
                        </div>
                      </div>
                    </Card>
                  ))}

                  <Button
                    type="button"
                    variant="outline"
                    onClick={() =>
                      setEmployees((p) => [
                        ...p,
                        {
                          full_name: '',
                          mobile_number: '',
                          email: '',
                          username: '',
                          password: '',
                          permissions: ['MANAGE_MEAL_PASSES'],
                        },
                      ])
                    }
                  >
                    <Plus className="h-4 w-4" />
                    <span>Add Another Employee</span>
                  </Button>
                </div>
              ) : (
                <div className="rounded-2xl border border-gray-200 bg-gray-50 p-5 text-sm text-gray-600">
                  Great! You&apos;ll start as a solo Mess Owner with full access to every module. You can add staff
                  accounts anytime from <strong>Owner Dashboard → Employees</strong>.
                </div>
              )}

              <div className="flex justify-between pt-2">
                <Button variant="outline" onClick={() => setStep(2)}>
                  <ArrowLeft className="h-4 w-4" />
                  <span>Back</span>
                </Button>
                <Button onClick={() => setStep(4)}>
                  <span>Next: Review &amp; Submit</span>
                  <ArrowRight className="h-4 w-4" />
                </Button>
              </div>
            </div>
          )}

          {step === 4 && (
            <div className="space-y-5">
              <h2 className="text-lg font-extrabold text-gray-900">Step 4: Review &amp; Submit</h2>
              <div className="space-y-3 rounded-2xl bg-[#FAFBF9] p-4 text-sm">
                <p>
                  <strong>Owner:</strong> {owner.owner_full_name} ({owner.owner_email} • {owner.owner_mobile})
                </p>
                <p>
                  <strong>Mess:</strong> {mess.mess_name} ({mess.category})
                </p>
                <p>
                  <strong>Address:</strong> {mess.registered_address}, {mess.area}, {mess.city} - {mess.pincode}
                </p>
                <p>
                  <strong>Meal Slots:</strong> {mess.available_slots.join(', ')}
                </p>
                <p>
                  <strong>Employees:</strong>{' '}
                  {addEmployees ? `${employees.filter((e) => e.username).length} staff account(s)` : 'Solo Owner'}
                </p>
              </div>

              <div className="flex justify-between pt-2">
                <Button variant="outline" onClick={() => setStep(3)}>
                  <ArrowLeft className="h-4 w-4" />
                  <span>Back</span>
                </Button>
                <Button onClick={handleSubmit} disabled={submitting || !online} className="min-h-[48px] px-6">
                  <CheckCircle2 className="h-4 w-4" />
                  <span>{submitting ? 'Submitting...' : 'Submit for Super Admin Approval'}</span>
                </Button>
              </div>
            </div>
          )}
        </Card>
      </div>
    </PublicLayout>
  );
}
