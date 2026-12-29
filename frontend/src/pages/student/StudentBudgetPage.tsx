import { useEffect, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { motion } from 'framer-motion';
import { CalendarCheck2, Plus, Receipt, Trash2, UtensilsCrossed, Wallet } from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { PublicLayout } from '../../components/layout/Layouts';
import {
  AlertBanner,
  Badge,
  Button,
  Card,
  Input,
  Select,
  Skeleton,
} from '../../components/ui/Primitives';
import { useToast } from '../../context/ToastContext';
import { ApiError, apiRequest } from '../../lib/api';
import { AnimatedCounter, CARD_LIFT_SPRING, LiquidProgress } from '../../lib/motion';
import { StudentBudgetSummary } from '../../types';

const PIE_COLORS = ['#0F3D2E', '#15803D', '#F59E0B', '#4F46E5', '#0284C7', '#64748B'];

export function StudentBudgetPage() {
  const { showToast } = useToast();
  const queryClient = useQueryClient();

  const currentMonth = new Date().toISOString().slice(0, 7);
  const [month, setMonth] = useState(currentMonth);

  const { data, isLoading } = useQuery({
    queryKey: ['student-budget', month],
    queryFn: () => apiRequest<StudentBudgetSummary>(`/student/budget?month=${month}`),
  });

  const [budgetAmount, setBudgetAmount] = useState('');
  const [thresholdPct, setThresholdPct] = useState('80');
  const [savingBudget, setSavingBudget] = useState(false);

  const [expForm, setExpForm] = useState({
    expense_date: new Date().toISOString().slice(0, 10),
    category: 'SNACKS',
    title: '',
    amount: '',
    notes: '',
  });
  const [addingExp, setAddingExp] = useState(false);

  useEffect(() => {
    if (data) {
      setBudgetAmount(data.has_budget ? String(data.budget_amount) : '');
      setThresholdPct(String(data.alert_threshold_pct));
    }
  }, [data]);

  const saveBudgetConfig = async (e: React.FormEvent) => {
    e.preventDefault();
    const amt = Number(budgetAmount);
    if (!amt || amt <= 0) {
      showToast('Enter a valid monthly budget amount in ₹', 'error');
      return;
    }
    setSavingBudget(true);
    try {
      await apiRequest('/student/budget', {
        method: 'PUT',
        body: JSON.stringify({
          month_key: month,
          budget_amount: amt,
          alert_threshold_pct: Number(thresholdPct) || 80,
        }),
      });
      showToast('Monthly budget saved!', 'success');
      queryClient.invalidateQueries({ queryKey: ['student-budget'] });
      queryClient.invalidateQueries({ queryKey: ['home-student-budget'] });
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Failed to save budget', 'error');
    } finally {
      setSavingBudget(false);
    }
  };

  const addManualExpense = async (e: React.FormEvent) => {
    e.preventDefault();
    const amt = Number(expForm.amount);
    if (!expForm.title.trim() || !amt || amt <= 0) {
      showToast('Enter title and amount > ₹0', 'error');
      return;
    }
    setAddingExp(true);
    try {
      await apiRequest('/student/budget/expenses', {
        method: 'POST',
        body: JSON.stringify({
          expense_date: expForm.expense_date,
          category: expForm.category,
          title: expForm.title.trim(),
          amount: amt,
          notes: expForm.notes.trim() || undefined,
        }),
      });
      showToast('Private food expense logged', 'success');
      setExpForm((p) => ({ ...p, title: '', amount: '', notes: '' }));
      queryClient.invalidateQueries({ queryKey: ['student-budget'] });
      queryClient.invalidateQueries({ queryKey: ['home-student-budget'] });
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Failed to add expense', 'error');
    } finally {
      setAddingExp(false);
    }
  };

  const deleteExpense = async (id: string) => {
    try {
      await apiRequest(`/student/budget/expenses/${id}`, { method: 'DELETE' });
      showToast('Expense removed', 'info');
      queryClient.invalidateQueries({ queryKey: ['student-budget'] });
      queryClient.invalidateQueries({ queryKey: ['home-student-budget'] });
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Could not delete expense', 'error');
    }
  };

  const walletCryingBadge =
    data?.warning_state === 'OVER_BUDGET'
      ? 'Wallet Crying Level: SOS 😭'
      : data?.warning_state === 'NEAR_LIMIT'
      ? 'Wallet Crying Level: Medium 🫠'
      : 'Wallet Crying Level: Low 😎';

  return (
    <PublicLayout>
      <div className="mx-auto max-w-6xl space-y-6 px-4 py-8 sm:px-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <Badge tone="emerald">{walletCryingBadge}</Badge>
            <h1 className="mt-2 text-2xl font-extrabold text-[#0F3D2E] sm:text-3xl">Food Budget Tracker</h1>
            <p className="text-sm text-slate-600">
              Automatically combines your verified Messora subscriptions &amp; single meals with your private daily snacks log.
            </p>
          </div>
          <div className="w-full sm:w-48">
            <Input label="Month" type="month" value={month} onChange={(e) => setMonth(e.target.value)} />
          </div>
        </div>

        {isLoading || !data ? (
          <Skeleton className="h-96" />
        ) : (
          <>
            {data.warning_state === 'OVER_BUDGET' && (
              <AlertBanner tone="error" title="Monthly Food Budget Exceeded">
                You have spent ₹{data.total_spent.toFixed(0)} ({data.percent_used}% of your ₹
                {data.budget_amount.toFixed(0)} budget). Time to pause late-night chai!
              </AlertBanner>
            )}
            {data.warning_state === 'NEAR_LIMIT' && (
              <AlertBanner tone="warning" title="Approaching Monthly Food Budget">
                You have used {data.percent_used}% of your monthly budget. ₹{data.remaining.toFixed(0)} remaining.
              </AlertBanner>
            )}

            {/* Liquid Physics Budget Burn Gauge */}
            <Card className="p-5 sm:p-6">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <p className="text-xs font-extrabold uppercase tracking-wider text-slate-500">
                    Monthly Burn Meter
                  </p>
                  <p className="mt-1 text-2xl font-extrabold text-[#0F3D2E] tabular-nums">
                    <AnimatedCounter value={Math.round(data.total_spent)} prefix="₹" />{' '}
                    <span className="text-sm font-semibold text-slate-500">
                      {data.has_budget ? `/ ₹${data.budget_amount.toFixed(0)} goal` : '(no goal set yet)'}
                    </span>
                  </p>
                </div>
                <Badge
                  tone={
                    data.warning_state === 'OVER_BUDGET'
                      ? 'crimson'
                      : data.warning_state === 'NEAR_LIMIT'
                      ? 'amber'
                      : 'emerald'
                  }
                >
                  {data.has_budget ? `${data.percent_used}% used` : walletCryingBadge}
                </Badge>
              </div>
              <div className="mt-4">
                <LiquidProgress percent={data.has_budget ? data.percent_used : 18} />
              </div>
            </Card>

            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {[
                {
                  label: 'Total Spent This Month',
                  amount: Math.round(data.total_spent),
                  subtext: data.has_budget
                    ? `₹${data.remaining.toFixed(0)} remaining`
                    : 'Set a monthly budget below',
                  icon: <Wallet className="h-5 w-5" />,
                  iconCls: 'bg-emerald-50 text-[#15803D]',
                },
                {
                  label: 'Messora Subscriptions',
                  amount: Math.round(data.subscription_spent),
                  subtext: 'Verified Messora payments',
                  icon: <CalendarCheck2 className="h-5 w-5" />,
                  iconCls: 'bg-indigo-50 text-indigo-700',
                },
                {
                  label: 'Messora Single Meals',
                  amount: Math.round(data.individual_meal_spent),
                  subtext: 'Verified individual meals',
                  icon: <UtensilsCrossed className="h-5 w-5" />,
                  iconCls: 'bg-amber-50 text-amber-700',
                },
                {
                  label: 'Private External Food',
                  amount: Math.round(data.manual_spent),
                  subtext: 'Snacks, tea & outside tiffin',
                  icon: <Receipt className="h-5 w-5" />,
                  iconCls: 'bg-slate-100 text-slate-700',
                },
              ].map((stat, idx) => (
                <motion.div
                  key={stat.label}
                  initial={{ opacity: 0, y: 12 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ ...CARD_LIFT_SPRING, delay: idx * 0.05 }}
                >
                  <Card className="h-full p-5">
                    <div className="flex items-start justify-between gap-3">
                      <div className="space-y-1">
                        <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">{stat.label}</p>
                        <p className="text-2xl font-extrabold text-[#0F3D2E] tabular-nums">
                          <AnimatedCounter value={stat.amount} prefix="₹" />
                        </p>
                        <p className="text-xs text-slate-600">{stat.subtext}</p>
                      </div>
                      <div className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl ${stat.iconCls}`}>
                        {stat.icon}
                      </div>
                    </div>
                  </Card>
                </motion.div>
              ))}
            </div>

            <div className="grid gap-6 lg:grid-cols-2">
              <Card className="p-5 sm:p-6">
                <h2 className="text-base font-extrabold text-[#0F3D2E]">Monthly Budget Goal ({month})</h2>
                <form onSubmit={saveBudgetConfig} className="mt-4 space-y-4">
                  <div className="grid gap-3 sm:grid-cols-2">
                    <Input
                      label="Monthly Budget (₹)"
                      type="number"
                      min="1"
                      step="10"
                      value={budgetAmount}
                      onChange={(e) => setBudgetAmount(e.target.value)}
                      placeholder="e.g., 4500"
                    />
                    <Input
                      label="Warning Threshold (%)"
                      type="number"
                      min="10"
                      max="100"
                      value={thresholdPct}
                      onChange={(e) => setThresholdPct(e.target.value)}
                    />
                  </div>
                  <Button type="submit" className="min-h-[48px] w-full sm:w-auto" disabled={savingBudget}>
                    {savingBudget ? 'Saving...' : 'Save Budget Goal'}
                  </Button>
                </form>
              </Card>

              <Card className="p-5 sm:p-6">
                <h2 className="text-base font-extrabold text-[#0F3D2E]">Log Outside / Manual Food Expense</h2>
                <form onSubmit={addManualExpense} className="mt-4 space-y-3">
                  <div className="grid gap-3 sm:grid-cols-2">
                    <Input
                      label="Date"
                      type="date"
                      value={expForm.expense_date}
                      onChange={(e) => setExpForm({ ...expForm, expense_date: e.target.value })}
                    />
                    <Select
                      label="Category"
                      value={expForm.category}
                      onChange={(e) => setExpForm({ ...expForm, category: e.target.value })}
                    >
                      <option value="SNACKS">Snacks &amp; Tea</option>
                      <option value="EXTERNAL_MEAL">Outside Meal</option>
                      <option value="TIFFIN">Extra Tiffin</option>
                      <option value="OTHER">Other Food</option>
                    </Select>
                  </div>
                  <div className="grid gap-3 sm:grid-cols-2">
                    <Input
                      label="Item / Description"
                      value={expForm.title}
                      onChange={(e) => setExpForm({ ...expForm, title: e.target.value })}
                      placeholder="e.g., Evening Poha & Chai"
                    />
                    <Input
                      label="Amount (₹)"
                      type="number"
                      min="1"
                      step="1"
                      value={expForm.amount}
                      onChange={(e) => setExpForm({ ...expForm, amount: e.target.value })}
                      placeholder="e.g., 45"
                    />
                  </div>
                  <Button type="submit" className="min-h-[48px] w-full sm:w-auto" disabled={addingExp}>
                    <Plus className="h-4 w-4" />
                    <span>{addingExp ? 'Adding...' : 'Add Food Expense'}</span>
                  </Button>
                </form>
              </Card>
            </div>

            <div className="grid gap-6 lg:grid-cols-2">
              <Card className="p-5 sm:p-6">
                <h2 className="mb-4 text-base font-extrabold text-[#0F3D2E]">Daily Spend (₹)</h2>
                <div className="h-64 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={data.daily_series}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                      <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                      <YAxis tick={{ fontSize: 11 }} />
                      <Tooltip />
                      <Bar dataKey="amount" name="Spent ₹" fill="#15803D" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </Card>

              <Card className="p-5 sm:p-6">
                <h2 className="mb-4 text-base font-extrabold text-[#0F3D2E]">Category &amp; 6-Month Trend</h2>
                <div className="grid gap-4 sm:grid-cols-2">
                  <div className="h-56 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <PieChart>
                        <Pie data={data.category_breakdown} dataKey="amount" nameKey="category" innerRadius={38} outerRadius={68}>
                          {data.category_breakdown.map((_, idx) => (
                            <Cell key={idx} fill={PIE_COLORS[idx % PIE_COLORS.length]} />
                          ))}
                        </Pie>
                        <Tooltip />
                      </PieChart>
                    </ResponsiveContainer>
                  </div>
                  <div className="h-56 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={data.monthly_trend}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                        <XAxis dataKey="month" tick={{ fontSize: 10 }} />
                        <YAxis tick={{ fontSize: 10 }} />
                        <Tooltip />
                        <Bar dataKey="amount" name="Monthly Spend ₹" fill="#0F3D2E" radius={[4, 4, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              </Card>
            </div>

            <Card className="p-5 sm:p-6">
              <h2 className="mb-3 text-base font-extrabold text-[#0F3D2E]">
                Private Manual Food Log ({data.manual_expenses.length})
              </h2>
              {data.manual_expenses.length === 0 ? (
                <p className="text-sm text-slate-500">No outside/manual food entries logged for {month}.</p>
              ) : (
                <div className="divide-y divide-slate-200">
                  {data.manual_expenses.map((item) => (
                    <div key={item.id} className="flex items-center justify-between gap-3 py-3">
                      <div className="min-w-0">
                        <p className="truncate font-bold text-slate-900">{item.title}</p>
                        <p className="text-xs text-slate-500">
                          {item.expense_date} • {item.category.replace('_', ' ')}
                        </p>
                      </div>
                      <div className="flex items-center gap-3">
                        <span className="font-extrabold text-[#0F3D2E] tabular-nums">₹{item.amount.toFixed(0)}</span>
                        <button
                          type="button"
                          onClick={() => deleteExpense(item.id)}
                          aria-label={`Delete ${item.title}`}
                          className="flex min-h-[44px] min-w-[44px] items-center justify-center rounded-xl text-slate-500 hover:bg-red-50 hover:text-red-700"
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </Card>
          </>
        )}
      </div>
    </PublicLayout>
  );
}
