import React, { Suspense, lazy } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MotionConfig } from 'framer-motion';
import { InstallPrompt } from './components/ui/InstallPrompt';
import { SwUpdateToast } from './components/ui/SwUpdateToast';
import { AuthProvider, useAuth } from './context/AuthContext';
import { ToastProvider } from './context/ToastContext';
import { HomePage } from './pages/public/HomePage';
import { EmployeePermissionKey, UserRole } from './types';

const ExplorePage = lazy(() => import('./pages/public/ExplorePage').then((m) => ({ default: m.ExplorePage })));
const ComparePage = lazy(() => import('./pages/public/ComparePage').then((m) => ({ default: m.ComparePage })));
const MessDetailPage = lazy(() => import('./pages/public/MessDetailPage').then((m) => ({ default: m.MessDetailPage })));
const MealCheckoutPage = lazy(() => import('./pages/public/MealCheckoutPage').then((m) => ({ default: m.MealCheckoutPage })));
const StudentOrdersPage = lazy(() => import('./pages/public/StudentOrdersPage').then((m) => ({ default: m.StudentOrdersPage })));
const OfflinePage = lazy(() => import('./pages/public/OfflinePage').then((m) => ({ default: m.OfflinePage })));
const NotFoundPage = lazy(() => import('./pages/public/LegalPages').then((m) => ({ default: m.NotFoundPage })));
const PrivacyPolicyPage = lazy(() => import('./pages/public/LegalPages').then((m) => ({ default: m.PrivacyPolicyPage })));
const TermsPage = lazy(() => import('./pages/public/LegalPages').then((m) => ({ default: m.TermsPage })));
const RefundPolicyPage = lazy(() => import('./pages/public/LegalPages').then((m) => ({ default: m.RefundPolicyPage })));
const StudentPassesPage = lazy(() => import('./pages/student/StudentPassesPage').then((m) => ({ default: m.StudentPassesPage })));
const StudentBudgetPage = lazy(() => import('./pages/student/StudentBudgetPage').then((m) => ({ default: m.StudentBudgetPage })));
const StudentReceiptsPage = lazy(() => import('./pages/student/StudentReceiptsPage').then((m) => ({ default: m.StudentReceiptsPage })));
const StudentProfilePage = lazy(() => import('./pages/student/StudentProfilePage').then((m) => ({ default: m.StudentProfilePage })));
const StudentReviewsComplaintsPage = lazy(() =>
  import('./pages/student/StudentReviewsComplaintsPage').then((m) => ({ default: m.StudentReviewsComplaintsPage }))
);
const LoginPage = lazy(() => import('./pages/auth/LoginPage').then((m) => ({ default: m.LoginPage })));
const MessRegisterWizardPage = lazy(() =>
  import('./pages/auth/MessRegisterWizardPage').then((m) => ({ default: m.MessRegisterWizardPage }))
);
const OwnerDashboardPage = lazy(() => import('./pages/owner/OwnerDashboardPage').then((m) => ({ default: m.OwnerDashboardPage })));
const OwnerMenuPage = lazy(() => import('./pages/owner/OwnerMenuPage').then((m) => ({ default: m.OwnerMenuPage })));
const OwnerPlansPage = lazy(() => import('./pages/owner/OwnerPlansPage').then((m) => ({ default: m.OwnerPlansPage })));
const OwnerPoliciesPage = lazy(() => import('./pages/owner/OwnerPoliciesPage').then((m) => ({ default: m.OwnerPoliciesPage })));
const OwnerStudentsPage = lazy(() => import('./pages/owner/OwnerStudentsPage').then((m) => ({ default: m.OwnerStudentsPage })));
const OwnerEmployeesPage = lazy(() => import('./pages/owner/OwnerEmployeesPage').then((m) => ({ default: m.OwnerEmployeesPage })));
const OwnerSettingsPage = lazy(() => import('./pages/owner/OwnerSettingsPage').then((m) => ({ default: m.OwnerSettingsPage })));
const OwnerPricingPage = lazy(() => import('./pages/owner/OwnerPricingPage').then((m) => ({ default: m.OwnerPricingPage })));
const OwnerSubscriptionsPage = lazy(() =>
  import('./pages/owner/OwnerSubscriptionsPage').then((m) => ({ default: m.OwnerSubscriptionsPage }))
);
const OwnerPaymentsPage = lazy(() => import('./pages/owner/OwnerPaymentsPage').then((m) => ({ default: m.OwnerPaymentsPage })));
const StaffPassVerifyPage = lazy(() => import('./pages/owner/StaffPassVerifyPage').then((m) => ({ default: m.StaffPassVerifyPage })));
const OwnerAttendancePage = lazy(() => import('./pages/owner/OwnerAttendancePage').then((m) => ({ default: m.OwnerAttendancePage })));
const OwnerTrustPage = lazy(() => import('./pages/owner/OwnerTrustPage').then((m) => ({ default: m.OwnerTrustPage })));
const OwnerReviewsPage = lazy(() => import('./pages/owner/OwnerReviewsPage').then((m) => ({ default: m.OwnerReviewsPage })));
const OwnerComplaintsPage = lazy(() => import('./pages/owner/OwnerComplaintsPage').then((m) => ({ default: m.OwnerComplaintsPage })));
const OwnerOrdersPage = lazy(() => import('./pages/owner/OwnerReportsOrdersPage').then((m) => ({ default: m.OwnerOrdersPage })));
const OwnerReportsPage = lazy(() => import('./pages/owner/OwnerReportsOrdersPage').then((m) => ({ default: m.OwnerReportsPage })));
const AdminDashboardPage = lazy(() => import('./pages/admin/AdminDashboardPage').then((m) => ({ default: m.AdminDashboardPage })));
const AdminMessApprovalsPage = lazy(() =>
  import('./pages/admin/AdminMessApprovalsPage').then((m) => ({ default: m.AdminMessApprovalsPage }))
);
const AdminChangeRequestsPage = lazy(() =>
  import('./pages/admin/AdminChangeRequestsPage').then((m) => ({ default: m.AdminChangeRequestsPage }))
);
const AdminTrustPage = lazy(() => import('./pages/admin/AdminTrustPage').then((m) => ({ default: m.AdminTrustPage })));
const AdminAuditLogsPage = lazy(() => import('./pages/admin/AdminAuditLogsPage').then((m) => ({ default: m.AdminAuditLogsPage })));
const AdminSettingsPage = lazy(() => import('./pages/admin/AdminAuditLogsPage').then((m) => ({ default: m.AdminSettingsPage })));

function PageLoader() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-[#FAFBF9]">
      <div className="flex flex-col items-center gap-3">
        <div className="h-9 w-9 animate-spin rounded-full border-3 border-emerald-200 border-t-[#15803D]" />
        <p className="text-sm font-semibold text-[#0F3D2E]">Loading Messora...</p>
      </div>
    </div>
  );
}

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      staleTime: 15_000,
    },
  },
});

function EmployeeLanding() {
  const { user } = useAuth();
  if (
    user?.role === 'MESS_EMPLOYEE' &&
    user.permissions.length === 1 &&
    user.permissions[0] === 'MANAGE_MEAL_PASSES'
  ) {
    return <Navigate to="/employee/passes" replace />;
  }
  return <OwnerDashboardPage />;
}

function RoleGuard({
  roles,
  permission,
  children,
}: {
  roles: UserRole[];
  permission?: EmployeePermissionKey;
  children: React.ReactNode;
}) {
  const { user, loading } = useAuth();
  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#FAFBF9] text-sm font-semibold text-gray-500">
        Loading Messora...
      </div>
    );
  }
  if (!user) return <Navigate to="/login" replace />;
  if (!roles.includes(user.role)) return <Navigate to="/" replace />;
  if (user.role === 'MESS_EMPLOYEE' && permission && !user.permissions.includes(permission)) {
    return <Navigate to="/employee/dashboard" replace />;
  }
  return <>{children}</>;
}

export function App() {
  return (
    <MotionConfig reducedMotion="user">
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <AuthProvider>
            <BrowserRouter>
            <Suspense fallback={<PageLoader />}>
              <Routes>
                {/* Zero-Login Public Marketplace & Student Hub */}
                <Route path="/" element={<HomePage />} />
                <Route path="/explore" element={<ExplorePage />} />
                <Route path="/compare" element={<ComparePage />} />
                <Route path="/offline" element={<OfflinePage />} />
                <Route path="/privacy" element={<PrivacyPolicyPage />} />
                <Route path="/terms" element={<TermsPage />} />
                <Route path="/refund-policy" element={<RefundPolicyPage />} />
              <Route path="/mess/:slug" element={<MessDetailPage />} />
              <Route path="/checkout/meal/:messId" element={<MealCheckoutPage />} />
              <Route path="/my-orders" element={<StudentOrdersPage mode="orders" />} />
              <Route path="/subscriptions" element={<StudentOrdersPage mode="subscriptions" />} />
              <Route path="/passes" element={<StudentPassesPage />} />
              <Route path="/passes/:id" element={<StudentPassesPage />} />
              <Route path="/reviews" element={<StudentReviewsComplaintsPage defaultTab="REVIEWS" />} />
              <Route path="/complaints" element={<StudentReviewsComplaintsPage defaultTab="COMPLAINTS" />} />
              <Route
                path="/budget"
                element={
                  <RoleGuard roles={['STUDENT']}>
                    <StudentBudgetPage />
                  </RoleGuard>
                }
              />
              <Route
                path="/receipts"
                element={
                  <RoleGuard roles={['STUDENT']}>
                    <StudentReceiptsPage />
                  </RoleGuard>
                }
              />
              <Route
                path="/profile"
                element={
                  <RoleGuard roles={['STUDENT']}>
                    <StudentProfilePage />
                  </RoleGuard>
                }
              />

              {/* Auth & 4-Step Mess Registration */}
              <Route path="/login" element={<LoginPage />} />
              <Route path="/signup" element={<LoginPage initialMode="STUDENT_SIGNUP" />} />
              <Route path="/register-mess" element={<MessRegisterWizardPage />} />

              {/* Owner Routes */}
              <Route
                path="/owner/dashboard"
                element={
                  <RoleGuard roles={['MESS_OWNER']}>
                    <OwnerDashboardPage />
                  </RoleGuard>
                }
              />
              <Route
                path="/owner/menu"
                element={
                  <RoleGuard roles={['MESS_OWNER']}>
                    <OwnerMenuPage />
                  </RoleGuard>
                }
              />
              <Route
                path="/owner/passes"
                element={
                  <RoleGuard roles={['MESS_OWNER']}>
                    <StaffPassVerifyPage />
                  </RoleGuard>
                }
              />
              <Route
                path="/owner/attendance"
                element={
                  <RoleGuard roles={['MESS_OWNER']}>
                    <OwnerAttendancePage />
                  </RoleGuard>
                }
              />
              <Route
                path="/owner/trust"
                element={
                  <RoleGuard roles={['MESS_OWNER']}>
                    <OwnerTrustPage />
                  </RoleGuard>
                }
              />
              <Route
                path="/owner/subscriptions"
                element={
                  <RoleGuard roles={['MESS_OWNER']}>
                    <OwnerSubscriptionsPage />
                  </RoleGuard>
                }
              />
              <Route
                path="/owner/payments"
                element={
                  <RoleGuard roles={['MESS_OWNER']}>
                    <OwnerPaymentsPage />
                  </RoleGuard>
                }
              />
              <Route
                path="/owner/plans"
                element={
                  <RoleGuard roles={['MESS_OWNER']}>
                    <OwnerPlansPage />
                  </RoleGuard>
                }
              />
              <Route
                path="/owner/policies"
                element={
                  <RoleGuard roles={['MESS_OWNER']}>
                    <OwnerPoliciesPage />
                  </RoleGuard>
                }
              />
              <Route
                path="/owner/students"
                element={
                  <RoleGuard roles={['MESS_OWNER']}>
                    <OwnerStudentsPage />
                  </RoleGuard>
                }
              />
              <Route
                path="/owner/employees"
                element={
                  <RoleGuard roles={['MESS_OWNER']}>
                    <OwnerEmployeesPage />
                  </RoleGuard>
                }
              />
              <Route
                path="/owner/settings"
                element={
                  <RoleGuard roles={['MESS_OWNER']}>
                    <OwnerSettingsPage />
                  </RoleGuard>
                }
              />
              <Route
                path="/owner/pricing"
                element={
                  <RoleGuard roles={['MESS_OWNER']}>
                    <OwnerPricingPage />
                  </RoleGuard>
                }
              />
              <Route
                path="/owner/orders"
                element={
                  <RoleGuard roles={['MESS_OWNER']}>
                    <OwnerOrdersPage />
                  </RoleGuard>
                }
              />
              <Route
                path="/owner/reports"
                element={
                  <RoleGuard roles={['MESS_OWNER']}>
                    <OwnerReportsPage />
                  </RoleGuard>
                }
              />
              <Route
                path="/owner/reviews"
                element={
                  <RoleGuard roles={['MESS_OWNER']}>
                    <OwnerReviewsPage />
                  </RoleGuard>
                }
              />
              <Route
                path="/owner/complaints"
                element={
                  <RoleGuard roles={['MESS_OWNER']}>
                    <OwnerComplaintsPage />
                  </RoleGuard>
                }
              />

              {/* Scoped Employee Routes */}
              <Route
                path="/employee/dashboard"
                element={
                  <RoleGuard roles={['MESS_EMPLOYEE']}>
                    <EmployeeLanding />
                  </RoleGuard>
                }
              />
              <Route
                path="/employee/passes"
                element={
                  <RoleGuard roles={['MESS_EMPLOYEE']} permission="MANAGE_MEAL_PASSES">
                    <StaffPassVerifyPage />
                  </RoleGuard>
                }
              />
              <Route
                path="/employee/attendance"
                element={
                  <RoleGuard roles={['MESS_EMPLOYEE']} permission="MANAGE_MEAL_PASSES">
                    <OwnerAttendancePage />
                  </RoleGuard>
                }
              />
              <Route
                path="/employee/subscriptions"
                element={
                  <RoleGuard roles={['MESS_EMPLOYEE']} permission="MANAGE_STUDENTS">
                    <OwnerSubscriptionsPage />
                  </RoleGuard>
                }
              />
              <Route
                path="/employee/menu"
                element={
                  <RoleGuard roles={['MESS_EMPLOYEE']} permission="MANAGE_MENU">
                    <OwnerMenuPage />
                  </RoleGuard>
                }
              />
              <Route
                path="/employee/students"
                element={
                  <RoleGuard roles={['MESS_EMPLOYEE']} permission="MANAGE_STUDENTS">
                    <OwnerStudentsPage />
                  </RoleGuard>
                }
              />
              <Route
                path="/employee/orders"
                element={
                  <RoleGuard roles={['MESS_EMPLOYEE']} permission="MANAGE_MEAL_PASSES">
                    <OwnerOrdersPage />
                  </RoleGuard>
                }
              />
              <Route
                path="/employee/reports"
                element={
                  <RoleGuard roles={['MESS_EMPLOYEE']} permission="VIEW_REPORTS">
                    <OwnerReportsPage />
                  </RoleGuard>
                }
              />
              <Route
                path="/employee/payments"
                element={
                  <RoleGuard roles={['MESS_EMPLOYEE']} permission="MANAGE_PAYMENTS">
                    <OwnerPaymentsPage />
                  </RoleGuard>
                }
              />
              <Route
                path="/employee/complaints"
                element={
                  <RoleGuard roles={['MESS_EMPLOYEE']} permission="MANAGE_COMPLAINTS">
                    <OwnerComplaintsPage />
                  </RoleGuard>
                }
              />

              {/* Super Admin Routes */}
              <Route
                path="/admin/dashboard"
                element={
                  <RoleGuard roles={['SUPER_ADMIN']}>
                    <AdminDashboardPage />
                  </RoleGuard>
                }
              />
              <Route
                path="/admin/approvals"
                element={
                  <RoleGuard roles={['SUPER_ADMIN']}>
                    <AdminMessApprovalsPage defaultFilter="PENDING" />
                  </RoleGuard>
                }
              />
              <Route
                path="/admin/messes"
                element={
                  <RoleGuard roles={['SUPER_ADMIN']}>
                    <AdminMessApprovalsPage defaultFilter="ALL" />
                  </RoleGuard>
                }
              />
              <Route
                path="/admin/change-requests"
                element={
                  <RoleGuard roles={['SUPER_ADMIN']}>
                    <AdminChangeRequestsPage />
                  </RoleGuard>
                }
              />
              <Route
                path="/admin/trust"
                element={
                  <RoleGuard roles={['SUPER_ADMIN']}>
                    <AdminTrustPage />
                  </RoleGuard>
                }
              />
              <Route
                path="/admin/audit-logs"
                element={
                  <RoleGuard roles={['SUPER_ADMIN']}>
                    <AdminAuditLogsPage />
                  </RoleGuard>
                }
              />
              <Route
                path="/admin/settings"
                element={
                  <RoleGuard roles={['SUPER_ADMIN']}>
                    <AdminSettingsPage />
                  </RoleGuard>
                }
              />

              <Route path="*" element={<NotFoundPage />} />
            </Routes>
            </Suspense>
            <InstallPrompt />
            <SwUpdateToast />
            </BrowserRouter>
          </AuthProvider>
        </ToastProvider>
      </QueryClientProvider>
    </MotionConfig>
  );
}

export default App;
