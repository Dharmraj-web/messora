import { Link } from 'react-router-dom';
import { ArrowLeft, Compass, FileCheck2, Lock, ReceiptText, ShieldCheck } from 'lucide-react';
import { PublicLayout } from '../../components/layout/Layouts';
import { Button, Card } from '../../components/ui/Primitives';

export function NotFoundPage() {
  return (
    <PublicLayout>
      <div className="mx-auto flex min-h-[65vh] max-w-xl flex-col items-center justify-center px-4 py-12 text-center">
        <Card className="w-full space-y-5 p-8">
          <div className="mx-auto inline-flex h-14 w-14 items-center justify-center rounded-2xl bg-emerald-50 text-[#15803D]">
            <Compass className="h-7 w-7" />
          </div>
          <div className="space-y-2">
            <p className="text-xs font-extrabold uppercase tracking-widest text-[#15803D]">404 • Wrong Plate</p>
            <h1 className="text-2xl font-extrabold text-[#0F3D2E] sm:text-3xl">This page doesn&apos;t exist</h1>
            <p className="text-sm text-slate-600">
              Looks like this link got eaten before dinner. Head back to the Messora home page or browse approved
              messes near you.
            </p>
          </div>
          <div className="flex flex-col gap-3 sm:flex-row">
            <Link to="/" className="flex-1">
              <Button className="min-h-[48px] w-full">
                <ArrowLeft className="h-4 w-4" />
                <span>Go Home</span>
              </Button>
            </Link>
            <Link to="/explore" className="flex-1">
              <Button variant="outline" className="min-h-[48px] w-full">
                Explore Messes
              </Button>
            </Link>
          </div>
        </Card>
      </div>
    </PublicLayout>
  );
}

export function PrivacyPolicyPage() {
  return (
    <PublicLayout>
      <div className="mx-auto max-w-3xl space-y-6 px-4 py-8 sm:px-6">
        <div className="space-y-2">
          <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-3 py-1 text-xs font-extrabold text-[#0F3D2E]">
            <Lock className="h-3.5 w-3.5 text-[#15803D]" /> Privacy Policy
          </span>
          <h1 className="text-2xl font-extrabold text-[#0F3D2E] sm:text-3xl">Messora Privacy Policy</h1>
          <p className="text-sm text-slate-600">
            How Messora collects, stores, and protects student, mess owner, and staff information.
          </p>
        </div>

        <Card className="space-y-4 p-6 text-sm leading-relaxed text-slate-700">
          <div>
            <h2 className="text-base font-extrabold text-[#0F3D2E]">1. Information We Collect</h2>
            <p className="mt-1">
              We collect only what is needed to operate mess subscriptions, meal passes, and verified reviews: name,
              verified email/mobile number, city/area preference, and mess operational records.
            </p>
          </div>
          <div>
            <h2 className="text-base font-extrabold text-[#0F3D2E]">2. Multi-Tenant Data Isolation</h2>
            <p className="mt-1">
              Each mess tenant can view only its own students, menus, attendance logs, and payments. Student food
              budget trackers and external expenses are strictly private to the signed-in student.
            </p>
          </div>
          <div>
            <h2 className="text-base font-extrabold text-[#0F3D2E]">3. Security &amp; Session Handling</h2>
            <p className="mt-1">
              Passwords are salted and hashed with Argon2id, OTP verification tokens are HMAC-hashed, and HTTP-only
              rotating refresh cookies protect active sessions. Bank details entered by mess owners are never exposed
              publicly to students.
            </p>
          </div>
          <div>
            <h2 className="text-base font-extrabold text-[#0F3D2E]">4. Data Retention &amp; Exports</h2>
            <p className="mt-1">
              Students can export their profile, orders, receipts, and meal history from their account settings, while
              expired OTPs and stale read alerts are periodically pruned without touching payment receipts.
            </p>
          </div>
        </Card>
      </div>
    </PublicLayout>
  );
}

export function TermsPage() {
  return (
    <PublicLayout>
      <div className="mx-auto max-w-3xl space-y-6 px-4 py-8 sm:px-6">
        <div className="space-y-2">
          <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-3 py-1 text-xs font-extrabold text-[#0F3D2E]">
            <FileCheck2 className="h-3.5 w-3.5 text-[#15803D]" /> Terms of Service
          </span>
          <h1 className="text-2xl font-extrabold text-[#0F3D2E] sm:text-3xl">Messora Terms of Service</h1>
          <p className="text-sm text-slate-600">
            Platform usage guidelines for students, mess owners, and mess staff using Messora.
          </p>
        </div>

        <Card className="space-y-4 p-6 text-sm leading-relaxed text-slate-700">
          <div>
            <h2 className="text-base font-extrabold text-[#0F3D2E]">1. Marketplace &amp; Verification Role</h2>
            <p className="mt-1">
              Messora provides discovery, digital meal passes, menu publishing, and payment tracking tools. Independent
              mess kitchens prepare and serve meals directly according to their published timings and availability.
            </p>
          </div>
          <div>
            <h2 className="text-base font-extrabold text-[#0F3D2E]">2. Direct-to-Mess Payment Model</h2>
            <p className="mt-1">
              Student Cash and Direct UPI QR payments are paid directly to the selected mess&apos;s verified UPI or
              cash counter. Passes activate only after the mess owner or authorized staff verifies the transaction ID
              (UTR) or cash receipt.
            </p>
          </div>
          <div>
            <h2 className="text-base font-extrabold text-[#0F3D2E]">3. Integrity &amp; Fair Use</h2>
            <p className="mt-1">
              Each digital meal pass is valid for single atomic redemption. Submitting duplicate/fabricated UTRs,
              attempting pass replay, or tampering with staff/admin accounts results in immediate suspension. Verified
              reviews can only be submitted after at least one served meal pass and cannot be manually altered.
            </p>
          </div>
        </Card>
      </div>
    </PublicLayout>
  );
}

export function RefundPolicyPage() {
  return (
    <PublicLayout>
      <div className="mx-auto max-w-3xl space-y-6 px-4 py-8 sm:px-6">
        <div className="space-y-2">
          <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-3 py-1 text-xs font-extrabold text-[#0F3D2E]">
            <ReceiptText className="h-3.5 w-3.5 text-[#15803D]" /> Cancellation &amp; Refund Policy
          </span>
          <h1 className="text-2xl font-extrabold text-[#0F3D2E] sm:text-3xl">Cancellation &amp; Refund Policy</h1>
          <p className="text-sm text-slate-600">
            How Messora protects students with immutable per-mess policy snapshots at checkout.
          </p>
        </div>

        <Card className="space-y-4 p-6 text-sm leading-relaxed text-slate-700">
          <div>
            <h2 className="text-base font-extrabold text-[#0F3D2E]">1. Non-Retroactive Checkout Snapshots</h2>
            <p className="mt-1">
              Before requesting a subscription or ordering a single meal, Messora displays that mess&apos;s exact
              cancellation, pause, and refund policy and locks an immutable snapshot onto your order. Later edits by a
              mess owner never alter prior purchases.
            </p>
          </div>
          <div>
            <h2 className="text-base font-extrabold text-[#0F3D2E]">2. Direct Mess Settlements</h2>
            <p className="mt-1">
              Because Cash and Direct Mess UPI payments go directly to the mess owner, approved refunds or pro-rata
              credits are settled directly between the mess owner and student according to the locked policy snapshot.
            </p>
          </div>
          <div>
            <h2 className="text-base font-extrabold text-[#0F3D2E]">3. Rejected or Unverified Payments</h2>
            <p className="mt-1">
              If a payment reference is declined by a mess owner, no meal pass or subscription is activated, and you may
              re-submit a corrected reference or settle directly with the mess kitchen.
            </p>
          </div>
          <div className="rounded-xl border border-emerald-200 bg-emerald-50/70 p-3.5 text-xs font-semibold text-[#0F3D2E]">
            <ShieldCheck className="mr-1.5 inline h-4 w-4 text-[#15803D]" />
            Students use 100% of Messora features completely free forever with zero platform surcharges.
          </div>
        </Card>
      </div>
    </PublicLayout>
  );
}
