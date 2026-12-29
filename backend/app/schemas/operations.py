from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field


class OwnerProfilePatchRequest(BaseModel):
    description: Optional[str] = Field(default=None, max_length=2000)
    area: Optional[str] = Field(default=None, min_length=2, max_length=120)
    city: Optional[str] = Field(default=None, min_length=2, max_length=80)
    pincode: Optional[str] = Field(default=None, min_length=4, max_length=12)
    category: Optional[str] = None
    is_open: Optional[bool] = None
    is_listed: Optional[bool] = None
    available_slots: Optional[List[str]] = None
    upi_id: Optional[str] = Field(default=None, max_length=100)
    upi_display_name: Optional[str] = Field(default=None, max_length=120)
    latitude: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(default=None, ge=-180.0, le=180.0)
    diet_summary: Optional[str] = Field(default=None, max_length=40)
    # Reject sensitive fields if passed directly
    name: Optional[str] = None
    registered_address: Optional[str] = None
    ownership_info: Optional[Dict[str, Any]] = None


class OwnerPaymentDetailsRequest(BaseModel):
    upi_id: Optional[str] = Field(default=None, max_length=100)
    bank_account_holder: Optional[str] = Field(default=None, max_length=120)
    bank_name: Optional[str] = Field(default=None, max_length=120)
    bank_account_number: Optional[str] = Field(default=None, max_length=64)
    bank_ifsc: Optional[str] = Field(default=None, max_length=20)


class MessPhotoAddRequest(BaseModel):
    photo_url: str = Field(..., min_length=1)
    is_cover: bool = False
    caption: Optional[str] = Field(default=None, max_length=200)


class MessChangeRequestCreate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=160)
    registered_address: Optional[str] = Field(default=None, min_length=5, max_length=500)
    ownership_info: Optional[Dict[str, Any]] = None
    reason: Optional[str] = Field(default=None, max_length=500)


class PhoneOtpRequest(BaseModel):
    new_phone: str = Field(..., min_length=10, max_length=20)


class PhoneOtpVerifyRequest(BaseModel):
    new_phone: str = Field(..., min_length=10, max_length=20)
    otp_code: str = Field(..., min_length=4, max_length=10)


class MealScheduleItem(BaseModel):
    slot: str = Field(..., pattern="^(BREAKFAST|LUNCH|DINNER)$")
    is_served: bool = True
    start_time: str = Field(..., min_length=4, max_length=10)
    end_time: str = Field(..., min_length=4, max_length=10)


class MealSchedulesUpdateRequest(BaseModel):
    schedules: List[MealScheduleItem]


class MenuItemCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    description: Optional[str] = Field(default=None, max_length=500)
    price: Decimal = Field(..., ge=0, le=50000)
    slot: str = Field(default="LUNCH", pattern="^(BREAKFAST|LUNCH|DINNER|ALL)$")
    diet_type: str = Field(default="VEG", pattern="^(VEG|NON_VEG|BOTH)$")
    image_url: Optional[str] = None
    is_available: bool = True


class MenuItemUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    description: Optional[str] = Field(default=None, max_length=500)
    price: Optional[Decimal] = Field(default=None, ge=0, le=50000)
    slot: Optional[str] = Field(default=None, pattern="^(BREAKFAST|LUNCH|DINNER|ALL)$")
    diet_type: Optional[str] = Field(default=None, pattern="^(VEG|NON_VEG|BOTH)$")
    image_url: Optional[str] = None
    is_available: Optional[bool] = None


class MenuItemOut(BaseModel):
    id: UUID
    mess_id: UUID
    name: str
    description: Optional[str] = None
    price: Decimal
    slot: str
    diet_type: str
    image_url: Optional[str] = None
    is_available: bool
    updated_at: datetime


class DailyMenuUpsertRequest(BaseModel):
    menu_date: date
    slot: str = Field(..., pattern="^(BREAKFAST|LUNCH|DINNER)$")
    title: str = Field(..., min_length=2, max_length=140)
    items_summary: str = Field(..., min_length=2, max_length=2000)
    item_ids: List[UUID] = Field(default_factory=list)
    is_published: bool = True


class DailyMenuOut(BaseModel):
    id: UUID
    mess_id: UUID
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
    item_ids: List[str]
    is_published: bool
    is_active: bool = True
    updated_at: datetime


class DailyMenuSessionOut(BaseModel):
    id: UUID
    mess_id: UUID
    menu_date: date
    session_type: str
    title: Optional[str] = None
    dishes_text: str
    opening_time: str
    closing_time: str
    photo_url: Optional[str] = None
    menu_status: str = "PUBLISHED"
    meal_price: Optional[Decimal] = None
    max_plates: Optional[int] = None
    booked_plates: int = 0
    remaining_plates: Optional[int] = None
    instructions: Optional[str] = None
    is_closed_now: bool = False
    is_active: bool = True
    updated_at: datetime


class DailyMenuTodayResponse(BaseModel):
    mess_id: UUID
    menu_date: date
    morning: Optional[DailyMenuSessionOut] = None
    afternoon: Optional[DailyMenuSessionOut] = None
    evening: Optional[DailyMenuSessionOut] = None
    menus: List[DailyMenuSessionOut] = Field(default_factory=list)
    live_kitchen_status: str = "PREPARING"
    live_kitchen_label: str = "Preparing Today's Meals"
    regular_hours: List[Dict[str, Any]] = Field(default_factory=list)
    last_published_date: Optional[date] = None
    empty_state_title: str = "What's Cooking Today? The kitchen is getting ready!"
    empty_state_subtitle: str = "Today's menu hasn't been published yet."


class IndividualMealConfigItem(BaseModel):
    slot: str = Field(..., pattern="^(BREAKFAST|LUNCH|DINNER)$")
    is_enabled: bool
    price: Decimal = Field(..., ge=0, le=10000)
    daily_limit: Optional[int] = Field(default=None, ge=1, le=5000)
    cutoff_time: Optional[str] = Field(default=None, max_length=10)


class IndividualMealConfigsUpdateRequest(BaseModel):
    configs: List[IndividualMealConfigItem]


class SubscriptionPlanCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    description: Optional[str] = Field(default=None, max_length=1000)
    plan_type: str = Field(..., pattern="^(CALENDAR|MEAL_COUNT)$")
    duration_days: int = Field(..., ge=1, le=365)
    total_meals: Optional[int] = Field(default=None, ge=1, le=1000)
    included_slots: List[str] = Field(default_factory=lambda: ["LUNCH", "DINNER"])
    price: Decimal = Field(..., gt=0, le=100000)
    is_active: bool = True


class SubscriptionPlanUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    description: Optional[str] = Field(default=None, max_length=1000)
    plan_type: Optional[str] = Field(default=None, pattern="^(CALENDAR|MEAL_COUNT)$")
    duration_days: Optional[int] = Field(default=None, ge=1, le=365)
    total_meals: Optional[int] = Field(default=None, ge=1, le=1000)
    included_slots: Optional[List[str]] = None
    price: Optional[Decimal] = Field(default=None, gt=0, le=100000)
    is_active: Optional[bool] = None


class SubscriptionPlanOut(BaseModel):
    id: UUID
    mess_id: UUID
    name: str
    description: Optional[str] = None
    plan_type: str
    duration_days: int
    total_meals: Optional[int] = None
    included_slots: List[str]
    price: Decimal
    is_active: bool
    created_at: datetime


class MessPolicyCreateRequest(BaseModel):
    policy_type: str = Field(..., pattern="^(SUBSCRIPTION|INDIVIDUAL_MEAL)$")
    cancellation_allowed: bool = True
    cancellation_deadline_hours: int = Field(default=2, ge=0, le=720)
    refund_rule: str = Field(default="FULL_REFUND", pattern="^(FULL_REFUND|PARTIAL_REFUND|NO_REFUND|PRO_RATA)$")
    refund_percentage: int = Field(default=100, ge=0, le=100)
    carry_forward_allowed: bool = False
    pause_allowed: bool = False
    extension_allowed: bool = False
    custom_terms: Optional[str] = Field(default=None, max_length=2000)


class MessPolicyOut(BaseModel):
    id: UUID
    mess_id: UUID
    policy_type: str
    version_number: int
    is_current: bool
    cancellation_allowed: bool
    cancellation_deadline_hours: int
    refund_rule: str
    refund_percentage: int
    carry_forward_allowed: bool
    pause_allowed: bool
    extension_allowed: bool
    custom_terms: Optional[str] = None
    created_at: datetime


class MessStudentCreateRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    mobile_number: str = Field(..., min_length=10, max_length=20)
    email: Optional[EmailStr] = None
    plan_notes: Optional[str] = Field(default=None, max_length=255)
    notes: Optional[str] = Field(default=None, max_length=1000)


class MessStudentUpdateRequest(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    plan_notes: Optional[str] = Field(default=None, max_length=255)
    status: Optional[str] = Field(default=None, pattern="^(ACTIVE|INACTIVE)$")
    notes: Optional[str] = Field(default=None, max_length=1000)


class MessStudentOut(BaseModel):
    id: UUID
    mess_id: UUID
    user_id: Optional[UUID] = None
    full_name: str
    mobile_number: str
    email: Optional[str] = None
    plan_notes: Optional[str] = None
    enrollment_source: str
    status: str
    notes: Optional[str] = None
    linked_account: bool = False
    created_at: datetime
    subscription_status: Optional[str] = None
    active_plan_name: Optional[str] = None
    subscription_end_date: Optional[date] = None
    expires_in_days: Optional[int] = None
    has_pending_payment: bool = False
    pause_allowed: Optional[bool] = None


class OwnerSubscriptionActionRequest(BaseModel):
    action: str = Field(..., pattern="^(PAUSE|RESUME|RENEW)$")
    plan_id: Optional[UUID] = None
    reason: Optional[str] = Field(default=None, max_length=500)
