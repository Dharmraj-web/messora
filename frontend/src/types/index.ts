export type UserRole = 'SUPER_ADMIN' | 'MESS_OWNER' | 'MESS_EMPLOYEE' | 'STUDENT';

export type EmployeePermissionKey =
  | 'MANAGE_MEAL_PASSES'
  | 'MANAGE_STUDENTS'
  | 'MANAGE_MENU'
  | 'MANAGE_PAYMENTS'
  | 'VIEW_REPORTS'
  | 'MANAGE_COMPLAINTS'
  | 'scan_qr'
  | 'manage_attendance'
  | 'view_bookings'
  | 'manage_menus'
  | 'view_students';

export interface UserSummary {
  id: string;
  role: UserRole;
  full_name: string;
  email?: string | null;
  mobile_number?: string | null;
  username?: string | null;
  city?: string | null;
  college_name?: string | null;
  is_active: boolean;
  is_mobile_verified: boolean;
  is_email_verified?: boolean;
  mess_id?: string | null;
  mess_name?: string | null;
  mess_status?: string | null;
  permissions: EmployeePermissionKey[];
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: UserSummary;
}

export interface MessPhoto {
  id: string;
  photo_url: string;
  is_cover: boolean;
  caption?: string | null;
  sort_order?: number;
}

export interface MessDocument {
  id: string;
  doc_type: string;
  file_name: string;
  file_url: string;
  created_at: string;
}

export interface MealSchedule {
  id?: string;
  slot: 'BREAKFAST' | 'LUNCH' | 'DINNER';
  is_served: boolean;
  start_time: string;
  end_time: string;
}

export interface MenuItem {
  id: string;
  mess_id: string;
  name: string;
  description?: string | null;
  price: number;
  slot: string;
  diet_type: 'VEG' | 'NON_VEG' | 'BOTH';
  image_url?: string | null;
  is_available: boolean;
  updated_at?: string;
}

export interface DailyMenu {
  id: string;
  mess_id?: string;
  menu_date: string;
  slot: 'BREAKFAST' | 'LUNCH' | 'DINNER';
  session_type?: 'MORNING' | 'AFTERNOON' | 'EVENING' | null;
  title: string;
  items_summary: string;
  dishes_text?: string | null;
  opening_time?: string | null;
  closing_time?: string | null;
  photo_url?: string | null;
  menu_status?: 'DRAFT' | 'PUBLISHED' | 'CLOSED';
  meal_price?: number | null;
  max_plates?: number | null;
  booked_plates?: number;
  remaining_plates?: number | null;
  instructions?: string | null;
  is_closed_now?: boolean;
  item_ids?: string[];
  is_published?: boolean;
  is_active?: boolean;
  updated_at?: string;
}

export interface IndividualMealConfig {
  id?: string;
  slot: 'BREAKFAST' | 'LUNCH' | 'DINNER';
  is_enabled: boolean;
  price: number;
  daily_limit?: number | null;
  remaining_today?: number | null;
  cutoff_time?: string | null;
  is_cutoff_passed_today?: boolean;
}

export interface SubscriptionPlan {
  id: string;
  mess_id?: string;
  name: string;
  description?: string | null;
  plan_type: 'CALENDAR' | 'MEAL_COUNT';
  duration_days: number;
  total_meals?: number | null;
  included_slots: string[];
  price: number;
  is_active?: boolean;
  created_at?: string;
}

export interface MessPolicy {
  id: string;
  mess_id: string;
  policy_type: 'SUBSCRIPTION' | 'INDIVIDUAL_MEAL';
  version_number: number;
  is_current: boolean;
  cancellation_allowed: boolean;
  cancellation_deadline_hours: number;
  refund_rule: 'FULL_REFUND' | 'PARTIAL_REFUND' | 'NO_REFUND' | 'PRO_RATA';
  refund_percentage: number;
  carry_forward_allowed: boolean;
  pause_allowed: boolean;
  extension_allowed: boolean;
  custom_terms?: string | null;
  mess_name?: string;
  created_at?: string;
}

export interface MarketplaceMessCard {
  id: string;
  name: string;
  slug: string;
  category: string;
  area: string;
  city: string;
  description?: string | null;
  is_open: boolean;
  bookings_paused?: boolean;
  is_sold_out_today?: boolean;
  holiday_mode?: boolean;
  holiday_note?: string | null;
  live_kitchen_status?: string;
  live_kitchen_label?: string;
  is_pro?: boolean;
  plan_tier?: 'FREE' | 'PRO';
  available_slots: string[];
  rating_avg: number;
  rating_count: number;
  latitude?: number | null;
  longitude?: number | null;
  distance_km?: number | null;
  diet_summary?: string | null;
  trust_score?: number | null;
  trust_tier?: string | null;
  trust_status_label?: string | null;
  cover_photo_url?: string | null;
  has_individual_meals: boolean;
  min_individual_price?: number | null;
  has_subscriptions: boolean;
  min_subscription_price?: number | null;
  today_menu_preview: string[];
}

export interface MarketplaceMessDetail {
  id: string;
  name: string;
  slug: string;
  category: string;
  registered_address: string;
  area: string;
  city: string;
  pincode: string;
  description?: string | null;
  contact_phone: string;
  is_open: boolean;
  bookings_paused?: boolean;
  is_sold_out_today?: boolean;
  holiday_mode?: boolean;
  holiday_note?: string | null;
  live_kitchen_status?: string;
  live_kitchen_label?: string;
  is_pro?: boolean;
  plan_tier?: 'FREE' | 'PRO';
  available_slots: string[];
  rating_avg: number;
  rating_count: number;
  latitude?: number | null;
  longitude?: number | null;
  distance_km?: number | null;
  diet_summary?: string | null;
  trust_score?: number | null;
  trust_tier?: string | null;
  trust_status_label?: string | null;
  photos: MessPhoto[];
  schedules: MealSchedule[];
  today_menus: DailyMenu[];
  menu_items: MenuItem[];
  individual_meal_configs: IndividualMealConfig[];
  subscription_plans: SubscriptionPlan[];
  individual_meal_policy?: MessPolicy | null;
  subscription_policy?: MessPolicy | null;
}

export interface MessCompareItem {
  id: string;
  name: string;
  slug: string;
  category: string;
  area: string;
  city: string;
  is_open: boolean;
  is_pro?: boolean;
  plan_tier?: 'FREE' | 'PRO';
  available_slots: string[];
  rating_avg?: number | null;
  rating_count: number;
  latitude?: number | null;
  longitude?: number | null;
  distance_km?: number | null;
  diet_summary?: string | null;
  trust_score?: number | null;
  trust_tier?: string | null;
  trust_status_label?: string | null;
  cover_photo_url?: string | null;
  min_individual_price?: number | null;
  min_subscription_price?: number | null;
  schedules: MealSchedule[];
  subscription_plans: SubscriptionPlan[];
  pause_allowed?: boolean | null;
  cancellation_policy_summary?: string | null;
}

export interface MessTrustProfile {
  mess_id: string;
  mess_name: string;
  status: 'INSUFFICIENT_DATA' | 'SCORED';
  label: string;
  score: number | null;
  tier: string;
  components: Array<{
    key: string;
    label: string;
    max: number;
    score: number;
  }>;
  signals: Record<string, number | boolean>;
  requirements_note?: string | null;
  transparency_note: string;
}

export interface TrustDisputeItem {
  id: string;
  mess_id?: string;
  mess_name?: string;
  reason: string;
  status: 'OPEN' | 'UNDER_REVIEW' | 'RESOLVED' | 'DISMISSED';
  admin_note?: string | null;
  trust_score?: number | null;
  trust_tier?: string | null;
  created_at: string;
  resolved_at?: string | null;
}

export interface PolicyAcceptance {
  id: string;
  policy_id: string;
  policy_type: string;
  policy_version: number;
  policy_snapshot: Record<string, unknown>;
  accepted_at: string;
}

export interface IndividualMealOrder {
  id: string;
  order_code: string;
  mess_id: string;
  mess_name: string;
  mess_area: string;
  student_id: string;
  meal_date: string;
  slot: 'BREAKFAST' | 'LUNCH' | 'DINNER';
  quantity: number;
  unit_price: number;
  total_amount: number;
  payment_status: string;
  order_status: string;
  daily_menu_id?: string | null;
  booked_session_type?: string | null;
  booked_dishes_text?: string | null;
  booked_title?: string | null;
  notes?: string | null;
  policy_acceptance: PolicyAcceptance;
  created_at: string;
}

export interface AuditLog {
  id: string;
  mess_id?: string | null;
  actor_id?: string | null;
  actor_role: string;
  actor_name: string;
  action: string;
  entity_type: string;
  entity_id?: string | null;
  summary: string;
  before_data?: Record<string, unknown> | null;
  after_data?: Record<string, unknown> | null;
  created_at: string;
}

export interface MessChangeRequest {
  id: string;
  mess_id: string;
  mess_name?: string | null;
  status: 'PENDING' | 'APPROVED' | 'REJECTED';
  old_values: Record<string, unknown>;
  new_values: Record<string, unknown>;
  reason?: string | null;
  review_note?: string | null;
  reviewed_at?: string | null;
  created_at: string;
}

export interface MessAdminOut {
  id: string;
  name: string;
  slug: string;
  category: string;
  registered_address: string;
  area: string;
  city: string;
  pincode: string;
  description?: string | null;
  contact_phone: string;
  ownership_info: Record<string, unknown>;
  payout_mode?: 'LEDGER_MANUAL' | 'ROUTE_LINKED' | 'CASH_ONLY';
  razorpay_account_id?: string | null;
  payout_status?: 'PENDING_SETUP' | 'VERIFIED' | 'SUSPENDED';
  settlement_bank_ref?: string | null;
  status: 'PENDING' | 'APPROVED' | 'RESUBMISSION_REQUIRED' | 'REJECTED' | 'SUSPENDED';
  is_open: boolean;
  is_listed: boolean;
  available_slots: string[];
  rating_avg: number;
  rating_count: number;
  plan_tier?: 'FREE' | 'PRO';
  is_pro?: boolean;
  billing_cycle?: string | null;
  plan_expires_at?: string | null;
  admin_review_note?: string | null;
  owner_name: string;
  owner_email?: string | null;
  owner_mobile?: string | null;
  photos: MessPhoto[];
  documents: MessDocument[];
  employee_count: number;
  created_at: string;
}

export interface MessEmployeeOut {
  id: string;
  user_id: string;
  mess_id: string;
  full_name: string;
  mobile_number?: string | null;
  email?: string | null;
  username?: string | null;
  is_active: boolean;
  notes?: string | null;
  permissions: EmployeePermissionKey[];
  created_at: string;
}

export interface MessStudentOut {
  id: string;
  mess_id: string;
  user_id?: string | null;
  full_name: string;
  mobile_number: string;
  email?: string | null;
  plan_notes?: string | null;
  enrollment_source: string;
  status: 'ACTIVE' | 'INACTIVE';
  notes?: string | null;
  linked_account: boolean;
  created_at: string;
  subscription_status?: string | null;
  active_plan_name?: string | null;
  subscription_end_date?: string | null;
  expires_in_days?: number | null;
  has_pending_payment?: boolean;
  pause_allowed?: boolean | null;
}

export interface SubscriptionItem {
  id: string;
  mess_id: string;
  mess_name: string;
  mess_slug: string;
  mess_area: string;
  student_id: string;
  student_name: string;
  student_mobile?: string | null;
  plan_id: string;
  plan_name: string;
  plan_duration_days: number;
  request_status: 'PENDING_APPROVAL' | 'APPROVED' | 'REJECTED';
  payment_status: 'UNPAID' | 'PAYMENT_PENDING' | 'PAID' | 'REFUNDED';
  subscription_status: 'INACTIVE' | 'ACTIVE' | 'PAUSED' | 'EXPIRED' | 'CANCELLED';
  payment_method_choice?: 'ONLINE' | 'CASH' | 'UPI_DIRECT' | 'RAZORPAY_UPI' | null;
  plan_type: 'CALENDAR' | 'MEAL_COUNT';
  included_slots: string[];
  amount_paise: number;
  amount_inr: number;
  preferred_start_date?: string | null;
  start_date?: string | null;
  end_date?: string | null;
  days_remaining?: number | null;
  total_meals?: number | null;
  remaining_meals?: number | null;
  rejection_reason?: string | null;
  cancellation_reason?: string | null;
  refund_amount_paise: number;
  policy_snapshot: Record<string, unknown>;
  policy_version: number;
  latest_payment?: {
    id: string;
    method: 'ONLINE' | 'CASH' | 'UPI_DIRECT' | 'RAZORPAY_UPI';
    status: string;
    receipt_number?: string | null;
    messora_txn_ref?: string | null;
    utr_number?: string | null;
    rejection_reason?: string | null;
  } | null;
  created_at: string;
}

export interface PaymentItem {
  id: string;
  mess_id: string;
  mess_name: string;
  student_id: string;
  student_name: string;
  student_mobile?: string | null;
  target_type: 'SUBSCRIPTION' | 'INDIVIDUAL_MEAL';
  target_id: string;
  amount_paise: number;
  amount_inr: number;
  method: 'ONLINE' | 'CASH' | 'UPI_DIRECT' | 'RAZORPAY_UPI';
  status:
    | 'INITIATED'
    | 'VERIFIED'
    | 'FAILED'
    | 'REFUNDED'
    | 'PENDING_ORDER'
    | 'PENDING_UPI_SUBMISSION'
    | 'PENDING_OWNER_APPROVAL'
    | 'APPROVED'
    | 'REJECTED'
    | 'CANCELLED';
  messora_txn_ref?: string | null;
  utr_number?: string | null;
  student_note?: string | null;
  owner_message?: string | null;
  mess_upi_id?: string | null;
  mess_upi_qr_url?: string | null;
  upi_uri?: string | null;
  gateway_provider: string;
  gateway_order_id?: string | null;
  gateway_payment_id?: string | null;
  razorpay_order_id?: string | null;
  razorpay_payment_id?: string | null;
  razorpay_transfer_id?: string | null;
  platform_fee_paise?: number;
  mess_share_paise?: number;
  confirmed_by_role?: string | null;
  reviewed_at?: string | null;
  rejection_reason?: string | null;
  receipt_number?: string | null;
  receipt_metadata: Record<string, unknown>;
  verified_at?: string | null;
  created_at: string;
}

export interface MealPassItem {
  id: string;
  mess_id: string;
  mess_name: string;
  mess_area: string;
  mess_slug: string;
  student_id: string;
  student_name: string;
  student_mobile_masked: string;
  entitlement_type: 'SUBSCRIPTION' | 'INDIVIDUAL_MEAL';
  subscription_id?: string | null;
  individual_order_id?: string | null;
  plan_or_order_label: string;
  meal_date: string;
  meal_slot: 'BREAKFAST' | 'LUNCH' | 'DINNER';
  slot_end_time: string;
  status: 'RESERVED' | 'VERIFIED' | 'SERVED' | 'CANCELLED' | 'EXPIRED';
  fallback_code: string;
  verified_at?: string | null;
  served_at?: string | null;
  expires_at: string;
  created_at: string;
}

export interface LivePassToken {
  qr_payload: string;
  expires_in_seconds: number;
  fallback_code: string;
  pass_details: MealPassItem;
}

export interface ReviewAggregates {
  overall: number;
  food_quality: number;
  cleanliness: number;
  service: number;
  value_for_money: number;
  verified_review_count: number;
}

export interface ReviewHistoryItem {
  id: string;
  previous_ratings: Record<string, number>;
  new_ratings: Record<string, number>;
  update_explanation: string;
  changed_at: string;
}

export interface ReviewItem {
  id: string;
  mess_id: string;
  mess_name?: string;
  mess_slug?: string;
  student_name: string;
  overall_rating: number;
  food_quality: number;
  cleanliness: number;
  service: number;
  value_for_money: number;
  comment: string;
  suggestions?: string | null;
  photo_urls: string[];
  owner_reply?: string | null;
  owner_replied_at?: string | null;
  is_moderated_hidden: boolean;
  moderation_reason?: string | null;
  is_edited: boolean;
  rating_history: ReviewHistoryItem[];
  created_at: string;
  updated_at: string;
}

export interface ComplaintItem {
  id: string;
  mess_id: string;
  mess_name: string;
  student_id: string;
  student_name: string;
  subject: string;
  description: string;
  status: 'SUBMITTED' | 'UNDER_REVIEW' | 'RESOLVED' | 'CLOSED';
  owner_response?: string | null;
  responded_at?: string | null;
  created_at: string;
  updated_at: string;
}

export interface NotificationItem {
  id: string;
  mess_id?: string | null;
  event_type: string;
  title: string;
  body: string;
  action_url?: string | null;
  metadata: Record<string, unknown>;
  is_read: boolean;
  read_at?: string | null;
  created_at: string;
}

export interface NotificationPreferences {
  in_app_enabled: boolean;
  push_enabled: boolean;
  email_enabled: boolean;
  expiry_reminders_enabled: boolean;
}

export interface ManualExpenseItem {
  id: string;
  expense_date: string;
  category: 'EXTERNAL_MEAL' | 'SNACKS' | 'TIFFIN' | 'OTHER';
  title: string;
  amount: number;
  notes?: string | null;
  created_at: string;
}

export interface StudentBudgetSummary {
  month_key: string;
  budget_amount: number;
  alert_threshold_pct: number;
  has_budget: boolean;
  subscription_spent: number;
  individual_meal_spent: number;
  manual_spent: number;
  total_spent: number;
  remaining: number;
  percent_used: number;
  warning_state: 'NONE' | 'NEAR_LIMIT' | 'OVER_BUDGET';
  daily_series: Array<{ date: string; amount: number }>;
  weekly_series: Array<{ week: string; amount: number }>;
  category_breakdown: Array<{ category: string; amount: number }>;
  monthly_trend: Array<{ month: string; amount: number }>;
  manual_expenses: ManualExpenseItem[];
}

export interface ProUpgradeRequestItem {
  id: string;
  mess_id: string;
  mess_name?: string | null;
  mess_slug?: string | null;
  current_plan_tier?: 'FREE' | 'PRO' | null;
  requested_by_id: string;
  owner_name?: string | null;
  billing_cycle: 'MONTHLY' | 'YEARLY';
  quoted_amount_inr: number;
  status: 'PENDING' | 'APPROVED' | 'REJECTED';
  payment_reference?: string | null;
  owner_note?: string | null;
  admin_note?: string | null;
  reviewed_at?: string | null;
  created_at: string;
}

export interface OwnerPlanSummary {
  mess_id: string;
  mess_name: string;
  plan_tier: 'FREE' | 'PRO';
  raw_plan_tier: 'FREE' | 'PRO';
  is_pro_active: boolean;
  is_expired: boolean;
  billing_cycle?: string | null;
  plan_started_at?: string | null;
  plan_expires_at?: string | null;
  usage: {
    active_students: number;
    max_active_students: number | null;
    employees: number;
    max_employees: number;
    plans: number;
    max_plans: number | null;
  };
  pricing: {
    monthly_inr: number;
    monthly_list_inr: number;
    monthly_savings_inr: number;
    yearly_inr: number;
    yearly_list_inr: number;
    yearly_savings_inr: number;
    yearly_effective_monthly_inr: number;
  };
  latest_request?: ProUpgradeRequestItem | null;
  pro_features: string[];
}
