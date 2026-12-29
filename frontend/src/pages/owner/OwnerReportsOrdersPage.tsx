import { useQuery } from '@tanstack/react-query';
import { BarChart3, Clock, Download, Ticket, Utensils } from 'lucide-react';
import { OwnerLayout } from '../../components/layout/Layouts';
import { Badge, Button, Card, EmptyState, Skeleton, statusBadgeTone, useOnlineStatus } from '../../components/ui/Primitives';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { ApiError, apiRequest, downloadAuthenticatedFile } from '../../lib/api';
import { MealPassItem } from '../../types';

interface OwnerOrderRow {
  id: string;
  order_code: string;
  student_name: string;
  student_mobile: string;
  meal_date: string;
  slot: string;
  quantity: number;
  unit_price: number;
  total_amount: number;
  payment_status: string;
  order_status: string;
}

export function OwnerOrdersPage() {
  const { data: orders, isLoading } = useQuery({
    queryKey: ['owner-individual-orders'],
    queryFn: () => apiRequest<OwnerOrderRow[]>('/owner/individual-orders'),
  });

  return (
    <OwnerLayout>
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-extrabold text-[#0F3D2E]">Single-Meal Orders</h1>
          <p className="text-sm text-gray-500">
            All marketplace single-meal orders; paid orders automatically generate a Digital Meal Pass.
          </p>
        </div>

        {isLoading ? (
          <Skeleton className="h-56" />
        ) : !orders || orders.length === 0 ? (
          <EmptyState
            icon={<Ticket className="h-6 w-6" />}
            title="No single-meal orders yet"
            description="When visitors or students place an individual meal order from the marketplace, it appears here."
          />
        ) : (
          <div className="space-y-3">
            {orders.map((o) => (
              <Card key={o.id} className="flex flex-wrap items-center justify-between gap-3 p-4">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="text-sm font-extrabold text-[#0F3D2E] tabular-nums">{o.order_code}</span>
                    <Badge tone={statusBadgeTone(o.order_status)}>{o.order_status}</Badge>
                    <Badge tone={statusBadgeTone(o.payment_status)}>{o.payment_status}</Badge>
                  </div>
                  <p className="mt-1 font-bold text-gray-900">
                    {o.student_name} ({o.student_mobile})
                  </p>
                  <p className="text-xs text-gray-500 tabular-nums">
                    {o.meal_date} • {o.slot} × {o.quantity}
                  </p>
                </div>
                <p className="text-xl font-extrabold text-gray-900 tabular-nums">₹{o.total_amount.toFixed(0)}</p>
              </Card>
            ))}
          </div>
        )}
      </div>
    </OwnerLayout>
  );
}

export function OwnerReportsPage() {
  const { user } = useAuth();
  const { showToast } = useToast();
  const online = useOnlineStatus();
  const { data, isLoading } = useQuery({
    queryKey: ['owner-reports'],
    queryFn: () =>
      apiRequest<{
        summary: {
          total_menu_items: number;
          active_subscription_plans: number;
          enabled_individual_slots: number;
          total_students: number;
        };
        orders_by_slot: { slot: string; order_count: number; total_meals: number; gross_amount: number }[];
      }>('/owner/reports'),
  });

  const { data: mealReports } = useQuery({
    queryKey: ['owner-reports-meals'],
    queryFn: () =>
      apiRequest<{
        date: string;
        total_served: number;
        by_slot: Record<string, number>;
        by_entitlement: Record<string, number>;
        served_log: MealPassItem[];
      }>('/owner/reports/meals'),
  });

  return (
    <OwnerLayout>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-extrabold text-[#0F3D2E]">Operational &amp; Meal Reports</h1>
            <p className="text-sm text-gray-500">
              Live counts across served Digital Meal Passes, subscriptions, single meals, and menu catalog.
            </p>
          </div>
          {user?.role === 'MESS_OWNER' && (
            <Button
              variant="outline"
              disabled={!online}
              onClick={async () => {
                try {
                  await downloadAuthenticatedFile('/owner/export/meals', 'mess-meals.csv');
                  showToast('Meals CSV downloaded.', 'success');
                } catch (err) {
                  showToast(err instanceof ApiError ? err.message : 'Export failed', 'error');
                }
              }}
            >
              <Download className="h-4 w-4" />
              <span>Export Meals CSV</span>
            </Button>
          )}
        </div>

        {mealReports && (
          <Card className="space-y-4 p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="flex items-center gap-2 text-base font-extrabold text-gray-900">
                <Utensils className="h-4.5 w-4.5 text-[#16A34A]" />
                <span>Meals Served Today ({mealReports.date})</span>
              </h2>
              <Badge tone="emerald" className="tabular-nums">
                Total Served: {mealReports.total_served}
              </Badge>
            </div>
            <div className="grid gap-3 sm:grid-cols-5">
              <div className="rounded-xl bg-[#FAFBF9] p-3.5 text-center">
                <p className="text-xs font-bold text-gray-500">BREAKFAST</p>
                <p className="mt-1 text-2xl font-extrabold text-[#0F3D2E] tabular-nums">
                  {mealReports.by_slot.BREAKFAST || 0}
                </p>
              </div>
              <div className="rounded-xl bg-[#FAFBF9] p-3.5 text-center">
                <p className="text-xs font-bold text-gray-500">LUNCH</p>
                <p className="mt-1 text-2xl font-extrabold text-[#0F3D2E] tabular-nums">
                  {mealReports.by_slot.LUNCH || 0}
                </p>
              </div>
              <div className="rounded-xl bg-[#FAFBF9] p-3.5 text-center">
                <p className="text-xs font-bold text-gray-500">DINNER</p>
                <p className="mt-1 text-2xl font-extrabold text-[#0F3D2E] tabular-nums">
                  {mealReports.by_slot.DINNER || 0}
                </p>
              </div>
              <div className="rounded-xl bg-indigo-50 p-3.5 text-center">
                <p className="text-xs font-bold text-[#4338CA]">SUBSCRIPTION</p>
                <p className="mt-1 text-2xl font-extrabold text-[#4338CA] tabular-nums">
                  {mealReports.by_entitlement.SUBSCRIPTION || 0}
                </p>
              </div>
              <div className="rounded-xl bg-orange-50 p-3.5 text-center">
                <p className="text-xs font-bold text-[#C2410C]">SINGLE MEALS</p>
                <p className="mt-1 text-2xl font-extrabold text-[#C2410C] tabular-nums">
                  {mealReports.by_entitlement.INDIVIDUAL_MEAL || 0}
                </p>
              </div>
            </div>
          </Card>
        )}

        {isLoading || !data ? (
          <Skeleton className="h-56" />
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Card className="p-5">
              <p className="text-xs font-bold uppercase text-gray-500">Menu Items</p>
              <p className="mt-1 text-2xl font-extrabold text-[#0F3D2E] tabular-nums">
                {data.summary.total_menu_items}
              </p>
            </Card>
            <Card className="p-5">
              <p className="text-xs font-bold uppercase text-gray-500">Active Sub Plans</p>
              <p className="mt-1 text-2xl font-extrabold text-[#0F3D2E] tabular-nums">
                {data.summary.active_subscription_plans}
              </p>
            </Card>
            <Card className="p-5">
              <p className="text-xs font-bold uppercase text-gray-500">Single-Meal Slots</p>
              <p className="mt-1 text-2xl font-extrabold text-[#0F3D2E] tabular-nums">
                {data.summary.enabled_individual_slots}
              </p>
            </Card>
            <Card className="p-5">
              <p className="text-xs font-bold uppercase text-gray-500">Total Students</p>
              <p className="mt-1 text-2xl font-extrabold text-[#0F3D2E] tabular-nums">
                {data.summary.total_students}
              </p>
            </Card>
          </div>
        )}
        {data && data.orders_by_slot.length > 0 && (
          <Card className="p-5">
            <h2 className="mb-3 flex items-center gap-2 text-base font-bold text-gray-900">
              <BarChart3 className="h-4.5 w-4.5 text-[#16A34A]" />
              <span>Single-Meal Orders by Slot</span>
            </h2>
            <div className="grid gap-3 sm:grid-cols-3">
              {data.orders_by_slot.map((r) => (
                <div key={r.slot} className="rounded-xl bg-[#FAFBF9] p-4 text-sm">
                  <p className="font-bold text-[#0F3D2E]">{r.slot}</p>
                  <p className="mt-1 text-xs text-gray-600 tabular-nums">
                    {r.total_meals} meals ({r.order_count} orders) • ₹{r.gross_amount.toFixed(0)}
                  </p>
                </div>
              ))}
            </div>
          </Card>
        )}
      </div>
    </OwnerLayout>
  );
}

export function OwnerPhaseModulePlaceholder({ title, phase }: { title: string; phase: string }) {
  return (
    <OwnerLayout>
      <EmptyState
        icon={<Clock className="h-6 w-6" />}
        title={`${title} — Launching in ${phase}`}
        description={`Your Phase 0–6 foundation is live and ready for ${title} in ${phase}.`}
      />
    </OwnerLayout>
  );
}
