import React, { useEffect, useState } from 'react';
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { motion } from 'framer-motion';
import { TACTILE_SPRING } from '../../lib/motion';
import {
  BarChart3,
  Building2,
  CalendarCheck2,
  CalendarClock,
  CheckCircle2,
  ChevronDown,
  ClipboardCheck,
  Compass,
  CreditCard,
  Crown,
  FileCheck2,
  FileSpreadsheet,
  GitCompare,
  Home,
  LayoutDashboard,
  LogOut,
  MapPin,
  Menu,
  MessageSquareWarning,
  MoreHorizontal,
  Settings,
  ShieldCheck,
  Sparkles,
  Star,
  Ticket,
  UserCheck,
  Users,
  UtensilsCrossed,
  Wallet,
  X,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { apiRequest } from '../../lib/api';
import { getCompareIds } from '../../lib/compare';
import { EmployeePermissionKey } from '../../types';
import { Badge, MessoraLogo, OfflineBanner } from '../ui/Primitives';
import { NotificationBell } from '../ui/NotificationBell';
import { UpgradeProModal } from '../owner/UpgradeProModal';

export function PublicLayout({
  children,
  city = 'Shirpur',
  onCityChange,
}: {
  children: React.ReactNode;
  city?: string;
  onCityChange?: (city: string) => void;
}) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [cityOpen, setCityOpen] = useState(false);
  const [compareCount, setCompareCount] = useState<number>(() => getCompareIds().length);

  useEffect(() => {
    const sync = () => setCompareCount(getCompareIds().length);
    window.addEventListener('messora-compare-change', sync);
    return () => window.removeEventListener('messora-compare-change', sync);
  }, []);

  const dashboardHref =
    user?.role === 'SUPER_ADMIN'
      ? '/admin/dashboard'
      : user?.role === 'MESS_OWNER'
        ? '/owner/dashboard'
        : user?.role === 'MESS_EMPLOYEE'
          ? '/employee/dashboard'
          : '/profile';

  return (
    <div className="min-h-screen overflow-x-clip bg-[#FAFBF9] pb-20 md:pb-0">
      <OfflineBanner />
      <header className="no-print sticky top-0 z-40 border-b border-[#0F3D2E]/10 bg-[#FAFBF9]/85 backdrop-blur-md">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between gap-2 px-3 sm:gap-4 sm:px-6">
          <div className="flex min-w-0 items-center gap-2 sm:gap-4">
            <Link to="/" className="shrink-0">
              <MessoraLogo variant="horizontal" surface="light" size="sm" />
            </Link>
            <div className="relative min-w-0">
              <button
                type="button"
                onClick={() => setCityOpen((v) => !v)}
                className="inline-flex min-h-[40px] max-w-[125px] items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50/70 px-2.5 py-1 text-xs font-semibold text-[#0F3D2E] hover:bg-emerald-100/70 sm:max-w-none sm:gap-1.5 sm:px-3 sm:text-sm"
              >
                <MapPin className="h-3.5 w-3.5 shrink-0 text-[#16A34A]" />
                <span className="truncate">{city}</span>
                <ChevronDown className="h-3.5 w-3.5 shrink-0 opacity-70" />
              </button>
              {cityOpen && (
                <div className="absolute left-0 mt-1.5 w-44 rounded-xl border border-gray-200 bg-white p-1.5 shadow-lg">
                  {['Shirpur', 'Dhule', 'Jalgaon', 'All Cities'].map((c) => (
                    <button
                      key={c}
                      type="button"
                      onClick={() => {
                        onCityChange?.(c === 'All Cities' ? '' : c);
                        setCityOpen(false);
                      }}
                      className="flex w-full items-center justify-between rounded-lg px-3 py-2 text-left text-sm font-medium text-gray-700 hover:bg-emerald-50"
                    >
                      <span>{c}</span>
                      {(c === city || (c === 'All Cities' && !city)) && (
                        <CheckCircle2 className="h-4 w-4 text-[#16A34A]" />
                      )}
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>

          <nav className="hidden items-center gap-6 md:flex">
            <NavLink
              to="/"
              end
              className={({ isActive }) =>
                `text-sm font-semibold transition ${isActive ? 'text-[#15803D]' : 'text-gray-600 hover:text-gray-900'}`
              }
            >
              Home
            </NavLink>
            <NavLink
              to="/explore"
              className={({ isActive }) =>
                `text-sm font-semibold transition ${isActive ? 'text-[#15803D]' : 'text-gray-600 hover:text-gray-900'}`
              }
            >
              Explore
            </NavLink>
            <NavLink
              to="/compare"
              className={({ isActive }) =>
                `text-sm font-semibold transition ${isActive ? 'text-[#15803D]' : 'text-gray-600 hover:text-gray-900'}`
              }
            >
              Compare
            </NavLink>
            <NavLink
              to="/subscriptions"
              className={({ isActive }) =>
                `text-sm font-semibold transition ${isActive ? 'text-[#15803D]' : 'text-gray-600 hover:text-gray-900'}`
              }
            >
              Subscriptions
            </NavLink>
            <NavLink
              to="/passes"
              className={({ isActive }) =>
                `text-sm font-semibold transition ${isActive ? 'text-[#15803D]' : 'text-gray-600 hover:text-gray-900'}`
              }
            >
              Meal Passes
            </NavLink>
            <NavLink
              to="/my-orders"
              className={({ isActive }) =>
                `text-sm font-semibold transition ${isActive ? 'text-[#15803D]' : 'text-gray-600 hover:text-gray-900'}`
              }
            >
              My Orders
            </NavLink>
            {user?.role === 'STUDENT' && (
              <>
                <NavLink
                  to="/budget"
                  className={({ isActive }) =>
                    `text-sm font-semibold transition ${isActive ? 'text-[#15803D]' : 'text-gray-600 hover:text-gray-900'}`
                  }
                >
                  Budget
                </NavLink>
                <NavLink
                  to="/receipts"
                  className={({ isActive }) =>
                    `text-sm font-semibold transition ${isActive ? 'text-[#15803D]' : 'text-gray-600 hover:text-gray-900'}`
                  }
                >
                  Receipts
                </NavLink>
                <NavLink
                  to="/complaints"
                  className={({ isActive }) =>
                    `text-sm font-semibold transition ${isActive ? 'text-[#15803D]' : 'text-gray-600 hover:text-gray-900'}`
                  }
                >
                  Help
                </NavLink>
              </>
            )}
          </nav>

          <div className="flex items-center gap-2.5">
            <Link
              to="/register-mess"
              className="hidden rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-2 text-xs font-bold text-[#0F3D2E] hover:bg-emerald-100 sm:inline-flex"
            >
              List Your Mess
            </Link>
            {user ? (
              <div className="flex items-center gap-2">
                <NotificationBell />
                <button
                  type="button"
                  onClick={() => navigate(dashboardHref)}
                  className="inline-flex min-h-[40px] items-center gap-2 rounded-xl bg-[#0F3D2E] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#1B523F] sm:text-sm"
                >
                  <span>{user.full_name.split(' ')[0]}</span>
                </button>
                <button
                  type="button"
                  onClick={async () => {
                    await logout();
                    navigate('/login', { replace: true });
                  }}
                  title="Log Out"
                  className="hidden rounded-xl border border-gray-200 p-2 text-gray-500 hover:bg-gray-100 md:inline-flex"
                >
                  <LogOut className="h-4 w-4" />
                </button>
              </div>
            ) : (
              <Link
                to="/login"
                className="inline-flex min-h-[40px] items-center rounded-xl bg-[#16A34A] px-4 py-2 text-xs font-bold text-white shadow-sm hover:bg-[#15803D] sm:text-sm"
              >
                Login
              </Link>
            )}
          </div>
        </div>
      </header>

      <main className="min-w-0">{children}</main>

      <footer className="no-print mt-12 border-t border-slate-200 bg-white/80 py-6 text-xs text-slate-600">
        <div className="mx-auto flex max-w-7xl flex-col items-start justify-between gap-3 px-4 sm:flex-row sm:items-center sm:px-6">
          <p className="font-semibold text-[#0F3D2E]">
            Messora • Student Mess Management &amp; Local Food Discovery
          </p>
          <div className="flex flex-wrap items-center gap-4 font-semibold">
            <Link to="/explore" className="hover:text-[#15803D] hover:underline">
              Explore
            </Link>
            <Link to="/register-mess" className="hover:text-[#15803D] hover:underline">
              List Your Mess
            </Link>
            <Link to="/privacy" className="hover:text-[#15803D] hover:underline">
              Privacy Policy
            </Link>
            <Link to="/terms" className="hover:text-[#15803D] hover:underline">
              Terms
            </Link>
            <Link to="/refund-policy" className="hover:text-[#15803D] hover:underline">
              Refund Policy
            </Link>
          </div>
        </div>
      </footer>

      {/* Mobile 5-tab bottom navigation with shared-element magnetic active pill */}
      <nav className="no-print fixed bottom-0 left-0 right-0 z-40 grid grid-cols-5 border-t border-slate-200/80 bg-[#FAFBF9]/90 backdrop-blur-md md:hidden">
        {[
          { to: '/', end: true, icon: <Home className="h-5 w-5" />, label: 'Home' },
          { to: '/explore', end: false, icon: <Compass className="h-5 w-5" />, label: 'Explore' },
          {
            to: '/compare',
            end: false,
            icon: <GitCompare className="h-5 w-5" />,
            label: 'Compare',
            badge: compareCount,
          },
          { to: '/budget', end: false, icon: <Wallet className="h-5 w-5" />, label: 'Budget' },
          { to: '/passes', end: false, icon: <Ticket className="h-5 w-5" />, label: 'Pass' },
        ].map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.end}
            className={({ isActive }) =>
              `relative flex min-h-[58px] flex-col items-center justify-center gap-0.5 text-[11px] font-bold transition-colors ${
                isActive ? 'text-[#0F3D2E]' : 'text-slate-500'
              }`
            }
          >
            {({ isActive }) => (
              <>
                {isActive && (
                  <motion.span
                    layoutId="activeNavPill"
                    transition={TACTILE_SPRING}
                    className="absolute inset-x-1.5 inset-y-1.5 rounded-xl bg-emerald-100/90 shadow-xs"
                  />
                )}
                <span className="relative z-10">{item.icon}</span>
                <span className="relative z-10">{item.label}</span>
                {typeof item.badge === 'number' && item.badge > 0 && (
                  <span className="absolute right-2.5 top-1.5 z-20 inline-flex h-4 min-w-[16px] items-center justify-center rounded-full bg-[#F59E0B] px-1 text-[10px] font-extrabold text-slate-950">
                    {item.badge}
                  </span>
                )}
              </>
            )}
          </NavLink>
        ))}
      </nav>
    </div>
  );
}

interface OwnerNavItem {
  label: string;
  to: string;
  icon: React.ReactNode;
  ownerOnly?: boolean;
  permission?: EmployeePermissionKey;
}

export function OwnerLayout({ children }: { children: React.ReactNode }) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [moreOpen, setMoreOpen] = useState(false);
  const [upgradePrompt, setUpgradePrompt] = useState<{ open: boolean; feature?: string; message?: string }>({
    open: false,
  });

  useEffect(() => {
    const handler = (ev: Event) => {
      const detail = (ev as CustomEvent<{ feature?: string; message?: string }>).detail;
      setUpgradePrompt({ open: true, feature: detail?.feature, message: detail?.message });
    };
    window.addEventListener('messora-upgrade-required', handler);
    return () => window.removeEventListener('messora-upgrade-required', handler);
  }, []);

  const isEmployee = user?.role === 'MESS_EMPLOYEE';
  const basePrefix = isEmployee ? '/employee' : '/owner';
  const perms = new Set(user?.permissions || []);

  const allItems: OwnerNavItem[] = [
    { label: 'Dashboard', to: `${basePrefix}/dashboard`, icon: <LayoutDashboard className="h-4.5 w-4.5" /> },
    {
      label: 'Daily Menu 🍲',
      to: `${basePrefix}/menu`,
      icon: <UtensilsCrossed className="h-4.5 w-4.5" />,
      permission: 'MANAGE_MENU',
    },
    {
      label: 'Attendance & Passes 🎟️',
      to: `${basePrefix}/passes`,
      icon: <Ticket className="h-4.5 w-4.5" />,
      permission: 'MANAGE_MEAL_PASSES',
    },
    {
      label: 'Attendance Log',
      to: `${basePrefix}/attendance`,
      icon: <CalendarCheck2 className="h-4.5 w-4.5" />,
      permission: 'MANAGE_MEAL_PASSES',
    },
    {
      label: 'Subscriptions',
      to: `${basePrefix}/subscriptions`,
      icon: <CalendarClock className="h-4.5 w-4.5" />,
      permission: 'MANAGE_STUDENTS',
    },
    {
      label: 'Students',
      to: `${basePrefix}/students`,
      icon: <Users className="h-4.5 w-4.5" />,
      permission: 'MANAGE_STUDENTS',
    },
    {
      label: 'The Money Chase 💸',
      to: `${basePrefix}/payments`,
      icon: <CreditCard className="h-4.5 w-4.5" />,
      permission: 'MANAGE_PAYMENTS',
    },
    {
      label: 'Employees',
      to: '/owner/employees',
      icon: <UserCheck className="h-4.5 w-4.5" />,
      ownerOnly: true,
    },
    {
      label: 'Plans',
      to: '/owner/plans',
      icon: <CalendarClock className="h-4.5 w-4.5" />,
      ownerOnly: true,
    },
    {
      label: 'Policies',
      to: '/owner/policies',
      icon: <FileCheck2 className="h-4.5 w-4.5" />,
      ownerOnly: true,
    },
    {
      label: 'Reviews',
      to: `${basePrefix}/reviews`,
      icon: <Star className="h-4.5 w-4.5" />,
      ownerOnly: true,
    },
    {
      label: 'Trust Score',
      to: '/owner/trust',
      icon: <ShieldCheck className="h-4.5 w-4.5" />,
      ownerOnly: true,
    },
    {
      label: 'Salt & Pepper Complaints 🌶️',
      to: `${basePrefix}/complaints`,
      icon: <MessageSquareWarning className="h-4.5 w-4.5" />,
      permission: 'MANAGE_COMPLAINTS',
    },
    {
      label: 'Reports',
      to: `${basePrefix}/reports`,
      icon: <BarChart3 className="h-4.5 w-4.5" />,
      permission: 'VIEW_REPORTS',
    },
    {
      label: 'Settings',
      to: '/owner/settings',
      icon: <Settings className="h-4.5 w-4.5" />,
      ownerOnly: true,
    },
    {
      label: 'Pro Plan 👑',
      to: '/owner/pricing',
      icon: <Crown className="h-4.5 w-4.5" />,
      ownerOnly: true,
    },
  ];

  const visibleItems = allItems.filter((item) => {
    if (!isEmployee) return true;
    if (item.ownerOnly) return false;
    if (!item.permission) return true;
    return perms.has(item.permission);
  });

  return (
    <div className="flex min-h-screen flex-col overflow-x-clip bg-[#FAFBF9] pb-20 lg:pb-0">
      <OfflineBanner />
      <div className="flex flex-1 flex-col lg:flex-row">
      {/* Desktop Deep Forest Green Sidebar */}
      <aside className="no-print hidden w-64 shrink-0 flex-col justify-between bg-[#0F3D2E] text-white lg:flex">
        <div>
          <div className="flex items-center justify-between border-b border-[#1B523F] px-5 py-5">
            <Link to="/">
              <MessoraLogo
                variant="horizontal"
                surface="dark"
                size="sm"
                subtitle={isEmployee ? 'Staff Panel' : 'Owner Panel'}
              />
            </Link>
            <Badge tone="emerald" className="border-emerald-500/40 bg-[#1B523F] text-emerald-100">
              {isEmployee ? 'Staff' : 'Owner'}
            </Badge>
          </div>
          <div className="flex items-center justify-between border-b border-[#1B523F] px-5 py-3.5">
            <div className="min-w-0">
              <p className="truncate text-sm font-bold text-white">{user?.mess_name || 'Your Mess'}</p>
              <p className="truncate text-xs text-emerald-200/80">{user?.full_name}</p>
            </div>
            <NotificationBell dark />
          </div>

          <nav className="space-y-1 p-3">
            {visibleItems.map((item) => {
              const active = location.pathname === item.to;
              return (
                <Link
                  key={item.to}
                  to={item.to}
                  className={`relative flex items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-semibold transition ${
                    active ? 'text-white' : 'text-emerald-100/85 hover:bg-[#1B523F] hover:text-white'
                  }`}
                >
                  {active && (
                    <motion.span
                      layoutId="ownerSidebarPill"
                      transition={TACTILE_SPRING}
                      className="absolute inset-0 rounded-xl bg-[#1E8E5A] shadow-sm"
                    />
                  )}
                  <span className="relative z-10">{item.icon}</span>
                  <span className="relative z-10">{item.label}</span>
                </Link>
              );
            })}
          </nav>
        </div>

        <div className="space-y-3 p-4">
          {!isEmployee && (
            <Link
              to="/owner/pricing"
              className="block rounded-2xl border border-[#1E8E5A]/40 bg-[#1B523F]/80 p-4 transition hover:bg-[#1B523F]"
            >
              <div className="flex items-center justify-between gap-2 text-xs font-bold text-emerald-300">
                <span className="inline-flex items-center gap-1.5">
                  <Sparkles className="h-4 w-4" />
                  <span>Messora Pro</span>
                </span>
                <span className="rounded-full bg-[#F59E0B] px-2 py-0.5 text-[10px] font-extrabold text-slate-950">
                  ₹399/mo
                </span>
              </div>
              <p className="mt-1 text-xs text-emerald-100/85">
                Unlimited students, menu photos, Chapati Analytics &amp; bulk approvals →
              </p>
            </Link>
          )}
          <button
            type="button"
            onClick={async () => {
              await logout();
              navigate('/login', { replace: true });
            }}
            className="flex min-h-[48px] w-full items-center justify-center gap-2 rounded-xl border border-[#1B523F] py-2.5 text-sm font-semibold text-emerald-100 hover:bg-[#1B523F]"
          >
            <LogOut className="h-4 w-4" />
            <span>Log Out</span>
          </button>
        </div>
      </aside>

      {/* Main Content */}
      <div className="min-w-0 flex-1">
        <header className="no-print sticky top-0 z-30 flex items-center justify-between gap-2 border-b border-gray-200 bg-white px-3 py-3 sm:px-4 lg:hidden">
          <div className="flex min-w-0 items-center gap-2">
            <MessoraLogo variant="horizontal" surface="light" size="sm" />
            <span className="max-w-[110px] truncate text-xs font-bold text-slate-700 sm:max-w-[160px]">
              • {user?.mess_name || 'Mess'}
            </span>
          </div>
          <div className="flex shrink-0 items-center gap-1.5 sm:gap-2">
            <NotificationBell />
            <Link to="/explore" className="hidden text-xs font-semibold text-[#15803D] sm:inline">
              Marketplace
            </Link>
            <button
              type="button"
              onClick={async () => {
                await logout();
                navigate('/login', { replace: true });
              }}
              title="Log Out"
              aria-label="Log Out"
              className="inline-flex h-11 w-11 items-center justify-center rounded-xl border border-slate-200 text-slate-700"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        </header>

        <main className="mx-auto max-w-6xl p-3.5 sm:p-6 lg:p-8">{children}</main>
      </div>

      {/* Mobile Owner/Employee Bottom Bar */}
      <nav className="no-print fixed bottom-0 left-0 right-0 z-40 grid grid-cols-4 border-t border-gray-200 bg-white lg:hidden">
        <Link
          to={`${basePrefix}/dashboard`}
          className={`flex min-h-[58px] flex-col items-center justify-center gap-0.5 text-[11px] font-semibold ${
            location.pathname.endsWith('/dashboard') ? 'text-[#15803D]' : 'text-gray-500'
          }`}
        >
          <Home className="h-5 w-5" />
          <span>Home</span>
        </Link>
        {(!isEmployee || perms.has('MANAGE_MENU')) ? (
          <Link
            to={`${basePrefix}/menu`}
            className={`flex min-h-[58px] flex-col items-center justify-center gap-0.5 text-[11px] font-semibold ${
              location.pathname.endsWith('/menu') ? 'text-[#15803D]' : 'text-gray-500'
            }`}
          >
            <UtensilsCrossed className="h-5 w-5" />
            <span>Menu</span>
          </Link>
        ) : (
          <Link
            to={`${basePrefix}/passes`}
            className="flex min-h-[58px] flex-col items-center justify-center gap-0.5 text-[11px] font-semibold text-gray-500"
          >
            <Ticket className="h-5 w-5" />
            <span>Passes</span>
          </Link>
        )}
        {(!isEmployee || perms.has('MANAGE_STUDENTS')) ? (
          <Link
            to={`${basePrefix}/students`}
            className={`flex min-h-[58px] flex-col items-center justify-center gap-0.5 text-[11px] font-semibold ${
              location.pathname.endsWith('/students') ? 'text-[#15803D]' : 'text-gray-500'
            }`}
          >
            <Users className="h-5 w-5" />
            <span>Students</span>
          </Link>
        ) : (
          <Link
            to="/explore"
            className="flex min-h-[58px] flex-col items-center justify-center gap-0.5 text-[11px] font-semibold text-gray-500"
          >
            <Compass className="h-5 w-5" />
            <span>Market</span>
          </Link>
        )}
        <button
          type="button"
          onClick={() => setMoreOpen(true)}
          className="flex min-h-[58px] flex-col items-center justify-center gap-0.5 text-[11px] font-semibold text-gray-600"
        >
          <MoreHorizontal className="h-5 w-5" />
          <span>More</span>
        </button>
      </nav>

      {moreOpen && (
        <div className="fixed inset-0 z-50 flex items-end bg-black/45 lg:hidden" onClick={() => setMoreOpen(false)}>
          <div
            className="max-h-[75vh] w-full overflow-y-auto rounded-t-3xl bg-white p-5 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="mb-4 flex items-center justify-between">
              <h3 className="text-base font-bold text-gray-900">Mess Operations</h3>
              <button type="button" onClick={() => setMoreOpen(false)} className="rounded-lg p-1.5 text-gray-500">
                <X className="h-5 w-5" />
              </button>
            </div>
            <div className="grid grid-cols-2 gap-2.5">
              {visibleItems.map((item) => (
                <Link
                  key={item.to}
                  to={item.to}
                  onClick={() => setMoreOpen(false)}
                  className="flex min-h-[48px] items-center gap-2.5 rounded-xl border border-gray-200 bg-gray-50 px-3.5 py-2.5 text-sm font-semibold text-gray-800"
                >
                  <span className="text-[#15803D]">{item.icon}</span>
                  <span>{item.label}</span>
                </Link>
              ))}
            </div>
            <button
              type="button"
              onClick={async () => {
                setMoreOpen(false);
                await logout();
                navigate('/login', { replace: true });
              }}
              className="mt-3 flex min-h-[48px] w-full items-center justify-center gap-2 rounded-xl border border-red-200 bg-red-50 py-2.5 text-sm font-bold text-red-700"
            >
              <LogOut className="h-4 w-4" />
              <span>Log Out</span>
            </button>
          </div>
        </div>
      )}
      </div>
      <UpgradeProModal
        open={upgradePrompt.open}
        onClose={() => setUpgradePrompt({ open: false })}
        featureHint={upgradePrompt.feature}
        messageHint={upgradePrompt.message}
      />
    </div>
  );
}

export function AdminLayout({ children }: { children: React.ReactNode }) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [drawerOpen, setDrawerOpen] = useState(false);

  const { data: overview } = useQuery({
    queryKey: ['admin-overview-badge'],
    queryFn: () => apiRequest<{ kpis: { pending_approvals: number; pending_change_requests: number } }>('/admin/overview'),
    enabled: user?.role === 'SUPER_ADMIN',
  });

  const pendingApprovals = overview?.kpis?.pending_approvals ?? 0;
  const pendingChanges = overview?.kpis?.pending_change_requests ?? 0;

  const links = [
    { label: 'Dashboard', to: '/admin/dashboard', icon: <LayoutDashboard className="h-4.5 w-4.5" /> },
    {
      label: 'Mess Approvals',
      to: '/admin/approvals',
      icon: <ClipboardCheck className="h-4.5 w-4.5" />,
      badge: pendingApprovals,
    },
    {
      label: 'Change Requests',
      to: '/admin/change-requests',
      icon: <FileSpreadsheet className="h-4.5 w-4.5" />,
      badge: pendingChanges,
    },
    { label: 'All Messes', to: '/admin/messes', icon: <Building2 className="h-4.5 w-4.5" /> },
    { label: 'Trust Disputes', to: '/admin/trust', icon: <ShieldCheck className="h-4.5 w-4.5" /> },
    { label: 'Audit Logs', to: '/admin/audit-logs', icon: <FileCheck2 className="h-4.5 w-4.5" /> },
    { label: 'Settings', to: '/admin/settings', icon: <Settings className="h-4.5 w-4.5" /> },
  ];

  const SidebarContent = (
    <div className="flex h-full flex-col justify-between bg-[#0F3D2E] text-white">
      <div>
        <div className="flex items-center justify-between border-b border-[#1B523F] px-5 py-5">
          <Link to="/">
            <MessoraLogo variant="horizontal" surface="dark" size="sm" subtitle="Admin Panel" />
          </Link>
          <div className="flex items-center gap-2">
            <NotificationBell dark />
            <Badge tone="amber" className="border-amber-400/40 bg-[#1B523F] text-amber-200">
              Admin
            </Badge>
          </div>
        </div>
        <nav className="space-y-1 p-3">
          {links.map((item) => {
            const active = location.pathname === item.to;
            return (
              <Link
                key={item.to}
                to={item.to}
                onClick={() => setDrawerOpen(false)}
                className={`relative flex items-center justify-between rounded-xl px-3.5 py-2.5 text-sm font-semibold transition ${
                  active ? 'text-white' : 'text-emerald-100/85 hover:bg-[#1B523F] hover:text-white'
                }`}
              >
                {active && (
                  <motion.span
                    layoutId="adminSidebarPill"
                    transition={TACTILE_SPRING}
                    className="absolute inset-0 rounded-xl bg-[#1E8E5A]"
                  />
                )}
                <span className="relative z-10 flex items-center gap-3">
                  {item.icon}
                  <span>{item.label}</span>
                </span>
                {typeof item.badge === 'number' && item.badge > 0 && (
                  <span className="relative z-10 rounded-full bg-red-500 px-2 py-0.5 text-xs font-bold text-white tabular-nums">
                    {item.badge}
                  </span>
                )}
              </Link>
            );
          })}
        </nav>
      </div>
      <div className="border-t border-[#1B523F] p-4">
        <p className="mb-3 truncate text-xs text-emerald-200/80">{user?.email || user?.full_name}</p>
        <button
          type="button"
          onClick={async () => {
            await logout();
            navigate('/login', { replace: true });
          }}
          className="flex min-h-[48px] w-full items-center justify-center gap-2 rounded-xl border border-[#1B523F] py-2.5 text-sm font-semibold text-emerald-100 hover:bg-[#1B523F]"
        >
          <LogOut className="h-4 w-4" />
          <span>Log Out</span>
        </button>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen flex-col overflow-x-clip bg-[#FAFBF9]">
      <OfflineBanner />
      <div className="flex flex-1 flex-col lg:flex-row">
      <aside className="no-print hidden w-64 shrink-0 lg:block">{SidebarContent}</aside>

      <div className="min-w-0 flex-1">
        <header className="no-print sticky top-0 z-30 flex items-center justify-between gap-2 border-b border-gray-200 bg-white px-3 py-3 sm:px-4 lg:hidden">
          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={() => setDrawerOpen(true)}
              aria-label="Open admin menu"
              className="inline-flex h-11 w-11 items-center justify-center rounded-xl text-slate-700 hover:bg-slate-100"
            >
              <Menu className="h-6 w-6" />
            </button>
            <MessoraLogo variant="horizontal" surface="light" size="sm" />
          </div>
          <div className="flex items-center gap-2">
            <NotificationBell />
            <Badge tone="emerald">Admin</Badge>
          </div>
        </header>

        <main className="mx-auto max-w-6xl p-3.5 sm:p-6 lg:p-8">{children}</main>
      </div>

      {drawerOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden" onClick={() => setDrawerOpen(false)}>
          <div className="w-64" onClick={(e) => e.stopPropagation()}>
            {SidebarContent}
          </div>
          <div className="flex-1 bg-black/45" />
        </div>
      )}
      </div>
    </div>
  );
}
