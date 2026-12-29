from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class IndividualConfigPublicOut(BaseModel):
    slot: str
    is_enabled: bool
    price: Decimal
    daily_limit: Optional[int] = None
    remaining_today: Optional[int] = None
    cutoff_time: Optional[str] = None
    is_cutoff_passed_today: bool = False


class MealSchedulePublicOut(BaseModel):
    slot: str
    is_served: bool
    start_time: str
    end_time: str


class DailyMenuPublicOut(BaseModel):
    id: UUID
    menu_date: date
    slot: str
    session_type: Optional[str] = None
    title: str
    items_summary: str
    dishes_text: Optional[str] = None
    opening_time: Optional[str] = None
    closing_time: Optional[str] = None
    photo_url: Optional[str] = None
    menu_status: str = "PUBLISHED"
    meal_price: Optional[Decimal] = None
    max_plates: Optional[int] = None
    booked_plates: int = 0
    remaining_plates: Optional[int] = None
    instructions: Optional[str] = None
    is_closed_now: bool = False
    is_active: bool = True
    updated_at: Optional[datetime] = None


class MenuItemPublicOut(BaseModel):
    id: UUID
    name: str
    description: Optional[str] = None
    price: Decimal
    slot: str
    diet_type: str
    image_url: Optional[str] = None
    is_available: bool


class MarketplaceMessCard(BaseModel):
    id: UUID
    name: str
    slug: str
    category: str
    area: str
    city: str
    description: Optional[str] = None
    is_open: bool
    bookings_paused: bool = False
    is_sold_out_today: bool = False
    holiday_mode: bool = False
    holiday_note: Optional[str] = None
    live_kitchen_status: str = "PREPARING"
    live_kitchen_label: str = "Preparing Today's Meals"
    is_pro: bool = False
    plan_tier: str = "FREE"
    available_slots: List[str]
    rating_avg: Decimal
    rating_count: int
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    distance_km: Optional[float] = None
    diet_summary: Optional[str] = None
    trust_score: Optional[float] = None
    trust_tier: Optional[str] = None
    trust_status_label: Optional[str] = None
    cover_photo_url: Optional[str] = None
    has_individual_meals: bool
    min_individual_price: Optional[Decimal] = None
    has_subscriptions: bool
    min_subscription_price: Optional[Decimal] = None
    today_menu_preview: List[str] = Field(default_factory=list)


class MarketplaceMessDetail(BaseModel):
    id: UUID
    name: str
    slug: str
    category: str
    registered_address: str
    area: str
    city: str
    pincode: str
    description: Optional[str] = None
    contact_phone: str
    is_open: bool
    bookings_paused: bool = False
    is_sold_out_today: bool = False
    holiday_mode: bool = False
    holiday_note: Optional[str] = None
    live_kitchen_status: str = "PREPARING"
    live_kitchen_label: str = "Preparing Today's Meals"
    is_pro: bool = False
    plan_tier: str = "FREE"
    available_slots: List[str]
    rating_avg: Decimal
    rating_count: int
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    distance_km: Optional[float] = None
    diet_summary: Optional[str] = None
    trust_score: Optional[float] = None
    trust_tier: Optional[str] = None
    trust_status_label: Optional[str] = None
    photos: List[Dict[str, Any]]
    schedules: List[MealSchedulePublicOut]
    today_menus: List[DailyMenuPublicOut]
    menu_items: List[MenuItemPublicOut]
    individual_meal_configs: List[IndividualConfigPublicOut]
    subscription_plans: List[Dict[str, Any]]
    individual_meal_policy: Optional[Dict[str, Any]] = None
    subscription_policy: Optional[Dict[str, Any]] = None


class MessCompareItem(BaseModel):
    id: UUID
    name: str
    slug: str
    category: str
    area: str
    city: str
    is_open: bool
    is_pro: bool = False
    plan_tier: str = "FREE"
    available_slots: List[str]
    rating_avg: Optional[float] = None
    rating_count: int
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    distance_km: Optional[float] = None
    diet_summary: Optional[str] = None
    trust_score: Optional[float] = None
    trust_tier: Optional[str] = None
    trust_status_label: Optional[str] = None
    cover_photo_url: Optional[str] = None
    min_individual_price: Optional[float] = None
    min_subscription_price: Optional[float] = None
    schedules: List[MealSchedulePublicOut]
    subscription_plans: List[Dict[str, Any]]
    pause_allowed: Optional[bool] = None
    cancellation_policy_summary: Optional[str] = None


class IndividualMealOrderCreateRequest(BaseModel):
    mess_id: UUID
    meal_date: date
    slot: str = Field(..., pattern="^(BREAKFAST|LUNCH|DINNER)$")
    quantity: int = Field(default=1, ge=1, le=20)
    policy_accepted: bool = Field(...)
    notes: Optional[str] = Field(default=None, max_length=500)


class PolicyAcceptanceOut(BaseModel):
    id: UUID
    policy_id: UUID
    policy_type: str
    policy_version: int
    policy_snapshot: Dict[str, Any]
    accepted_at: datetime


class IndividualMealOrderOut(BaseModel):
    id: UUID
    order_code: str
    mess_id: UUID
    mess_name: str
    mess_area: str
    student_id: UUID
    meal_date: date
    slot: str
    quantity: int
    unit_price: Decimal
    total_amount: Decimal
    payment_status: str
    order_status: str
    daily_menu_id: Optional[UUID] = None
    booked_session_type: Optional[str] = None
    booked_dishes_text: Optional[str] = None
    booked_title: Optional[str] = None
    notes: Optional[str] = None
    policy_acceptance: PolicyAcceptanceOut
    created_at: datetime
