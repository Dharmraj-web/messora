from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


# --- Phase 4: Subscriptions & Payments ---


class SubscriptionRequestCreate(BaseModel):
    mess_id: UUID
    plan_id: UUID
    preferred_start_date: Optional[date] = None
    policy_accepted: bool


class SubscriptionCancelRequest(BaseModel):
    reason: Optional[str] = Field(default=None, max_length=500)


class OwnerSubscriptionRejectRequest(BaseModel):
    rejection_reason: str = Field(..., min_length=3, max_length=1000)


class OnlinePaymentInitiateRequest(BaseModel):
    target_type: str = Field(..., pattern="^(SUBSCRIPTION|INDIVIDUAL_MEAL)$")
    target_id: UUID


class OnlinePaymentVerifyRequest(BaseModel):
    razorpay_order_id: str = Field(..., min_length=3, max_length=120)
    razorpay_payment_id: str = Field(..., min_length=3, max_length=120)
    razorpay_signature: str = Field(..., min_length=10, max_length=256)


class CashPaymentSelectRequest(BaseModel):
    target_type: str = Field(..., pattern="^(SUBSCRIPTION|INDIVIDUAL_MEAL)$")
    target_id: UUID


class PaymentInitiateRequest(BaseModel):
    target_type: str = Field(..., pattern="^(SUBSCRIPTION|INDIVIDUAL_MEAL)$")
    target_id: UUID
    payment_method: str = Field(..., pattern="^(CASH|UPI_DIRECT|RAZORPAY_UPI)$")


class SubmitUtrRequest(BaseModel):
    utr_number: str = Field(default="", max_length=64)
    note: Optional[str] = Field(default=None, max_length=300)


class OwnerPaymentDenyRequest(BaseModel):
    reason: Optional[str] = Field(default=None, max_length=255)


# --- Phase 5: Digital Meal Passes ---


class MealPassClaimRequest(BaseModel):
    subscription_id: UUID
    meal_date: Optional[date] = None
    meal_slot: str = Field(..., pattern="^(BREAKFAST|LUNCH|DINNER)$")


class MealPassVerifyRequest(BaseModel):
    qr_payload: Optional[str] = None
    fallback_code: Optional[str] = Field(default=None, min_length=6, max_length=6)
    meal_slot: Optional[str] = Field(default=None, pattern="^(BREAKFAST|LUNCH|DINNER)$")


class MealPassCancelRequest(BaseModel):
    reason: Optional[str] = Field(default=None, max_length=300)


# --- Phase 6: Reviews, Complaints & Notifications ---


class ReviewCreateRequest(BaseModel):
    overall_rating: Decimal = Field(..., ge=1, le=5)
    food_quality: int = Field(..., ge=1, le=5)
    cleanliness: int = Field(..., ge=1, le=5)
    service: int = Field(..., ge=1, le=5)
    value_for_money: int = Field(..., ge=1, le=5)
    comment: str = Field(..., min_length=5, max_length=2000)
    suggestions: Optional[str] = Field(default=None, max_length=1000)
    photo_urls: List[str] = Field(default_factory=list)


class ReviewUpdateRequest(ReviewCreateRequest):
    update_explanation: str = Field(..., min_length=15, max_length=1000)

    @field_validator("update_explanation")
    @classmethod
    def check_trimmed_explanation(cls, v: str) -> str:
        trimmed = v.strip()
        if len(trimmed) < 15:
            raise ValueError("Update explanation must be at least 15 characters")
        return trimmed


class OwnerReviewReplyRequest(BaseModel):
    owner_reply: str = Field(..., min_length=2, max_length=1500)


class AdminReviewModerateRequest(BaseModel):
    hide: bool
    moderation_reason: str = Field(..., min_length=5, max_length=1000)


class ComplaintCreateRequest(BaseModel):
    mess_id: UUID
    subject: str = Field(..., min_length=3, max_length=200)
    description: str = Field(..., min_length=10, max_length=3000)


class OwnerComplaintRespondRequest(BaseModel):
    status: str = Field(..., pattern="^(UNDER_REVIEW|RESOLVED|CLOSED)$")
    owner_response: str = Field(..., min_length=2, max_length=2000)


class PushSubscribeRequest(BaseModel):
    endpoint: str = Field(..., min_length=10)
    p256dh: str = Field(..., min_length=5)
    auth: str = Field(..., min_length=5)
    user_agent: Optional[str] = Field(default=None, max_length=255)


class PushUnsubscribeRequest(BaseModel):
    endpoint: str = Field(..., min_length=10)
