from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field

VALID_CATEGORIES = {"COLLEGE", "PRIVATE_STUDENT", "HOSTEL", "PG", "TRADITIONAL", "OTHER"}
VALID_SLOTS = {"BREAKFAST", "LUNCH", "DINNER"}
VALID_PERMISSIONS = {
    "MANAGE_MEAL_PASSES",
    "MANAGE_STUDENTS",
    "MANAGE_MENU",
    "MANAGE_PAYMENTS",
    "VIEW_REPORTS",
    "MANAGE_COMPLAINTS",
    "scan_qr",
    "manage_attendance",
    "view_bookings",
    "manage_menus",
    "view_students",
}


class EmployeeDraftInput(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    mobile_number: str = Field(..., min_length=10, max_length=20)
    email: Optional[EmailStr] = None
    username: str = Field(..., min_length=3, max_length=80)
    password: str = Field(..., min_length=6, max_length=128)
    permissions: List[str] = Field(default_factory=list)
    notes: Optional[str] = Field(default=None, max_length=255)


class MessPhotoInput(BaseModel):
    photo_url: str = Field(..., min_length=1)
    is_cover: bool = False
    caption: Optional[str] = Field(default=None, max_length=200)


class MessDocumentInput(BaseModel):
    doc_type: str = Field(default="VERIFICATION", max_length=48)
    file_name: str = Field(..., min_length=1, max_length=255)
    file_url: str = Field(..., min_length=1)


class MessRegisterRequest(BaseModel):
    # Step 1: Owner account (requires Email OTP verification token)
    owner_full_name: str = Field(..., min_length=2, max_length=120)
    owner_mobile: str = Field(..., min_length=10, max_length=20)
    owner_email: EmailStr
    email_verification_token: str = Field(..., min_length=10)
    owner_password: str = Field(..., min_length=6, max_length=128)

    # Step 2: Mess information
    mess_name: str = Field(..., min_length=2, max_length=160)
    category: str = Field(default="PRIVATE_STUDENT")
    registered_address: str = Field(..., min_length=5, max_length=500)
    area: str = Field(..., min_length=2, max_length=120)
    city: str = Field(default="Shirpur", min_length=2, max_length=80)
    pincode: str = Field(..., min_length=4, max_length=12)
    description: Optional[str] = Field(default=None, max_length=2000)
    contact_phone: str = Field(..., min_length=10, max_length=20)
    upi_id: Optional[str] = Field(default=None, max_length=100)
    upi_display_name: Optional[str] = Field(default=None, max_length=120)
    available_slots: List[str] = Field(default_factory=lambda: ["BREAKFAST", "LUNCH", "DINNER"])
    ownership_info: Dict[str, Any] = Field(default_factory=dict)
    photos: List[MessPhotoInput] = Field(default_factory=list)
    documents: List[MessDocumentInput] = Field(default_factory=list)

    # Step 3: Optional employees
    add_employees: bool = False
    employees: List[EmployeeDraftInput] = Field(default_factory=list)


class MessResubmitRequest(BaseModel):
    mess_name: Optional[str] = Field(default=None, min_length=2, max_length=160)
    category: Optional[str] = None
    registered_address: Optional[str] = Field(default=None, min_length=5, max_length=500)
    area: Optional[str] = Field(default=None, min_length=2, max_length=120)
    city: Optional[str] = Field(default=None, min_length=2, max_length=80)
    pincode: Optional[str] = Field(default=None, min_length=4, max_length=12)
    description: Optional[str] = Field(default=None, max_length=2000)
    contact_phone: Optional[str] = Field(default=None, min_length=10, max_length=20)
    available_slots: Optional[List[str]] = None
    ownership_info: Optional[Dict[str, Any]] = None


class MessPhotoOut(BaseModel):
    id: UUID
    photo_url: str
    is_cover: bool
    caption: Optional[str] = None
    sort_order: int


class MessDocumentOut(BaseModel):
    id: UUID
    doc_type: str
    file_name: str
    file_url: str
    created_at: datetime


class AdminMessActionRequest(BaseModel):
    note: Optional[str] = Field(default=None, max_length=1000)


class AdminChangeRequestAction(BaseModel):
    review_note: Optional[str] = Field(default=None, max_length=1000)


class EmployeeCreateRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    mobile_number: str = Field(..., min_length=10, max_length=20)
    email: Optional[EmailStr] = None
    username: str = Field(..., min_length=3, max_length=80)
    password: str = Field(..., min_length=6, max_length=128)
    permissions: List[str] = Field(default_factory=list)
    notes: Optional[str] = Field(default=None, max_length=255)


class EmployeePermissionsUpdateRequest(BaseModel):
    permissions: List[str] = Field(default_factory=list)


class EmployeePasswordResetRequest(BaseModel):
    new_password: str = Field(..., min_length=6, max_length=128)


class EmployeeStatusUpdateRequest(BaseModel):
    is_active: bool


class EmployeeOut(BaseModel):
    id: UUID
    user_id: UUID
    mess_id: UUID
    full_name: str
    mobile_number: Optional[str] = None
    email: Optional[str] = None
    username: Optional[str] = None
    is_active: bool
    notes: Optional[str] = None
    permissions: List[str]
    created_at: datetime


class AuditLogOut(BaseModel):
    id: UUID
    mess_id: Optional[UUID] = None
    actor_id: Optional[UUID] = None
    actor_role: str
    actor_name: str
    action: str
    entity_type: str
    entity_id: Optional[str] = None
    summary: str
    before_data: Optional[Dict[str, Any]] = None
    after_data: Optional[Dict[str, Any]] = None
    created_at: datetime


class ChangeRequestOut(BaseModel):
    id: UUID
    mess_id: UUID
    mess_name: Optional[str] = None
    status: str
    old_values: Dict[str, Any]
    new_values: Dict[str, Any]
    reason: Optional[str] = None
    review_note: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    created_at: datetime


class MessAdminOut(BaseModel):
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
    ownership_info: Dict[str, Any]
    payout_mode: str = "LEDGER_MANUAL"
    razorpay_account_id: Optional[str] = None
    payout_status: str = "PENDING_SETUP"
    settlement_bank_ref: Optional[str] = None
    status: str
    is_open: bool
    is_listed: bool
    available_slots: List[str]
    rating_avg: Decimal
    rating_count: int
    plan_tier: str = "FREE"
    is_pro: bool = False
    billing_cycle: Optional[str] = None
    plan_expires_at: Optional[datetime] = None
    admin_review_note: Optional[str] = None
    owner_name: str
    owner_email: Optional[str] = None
    owner_mobile: Optional[str] = None
    photos: List[MessPhotoOut] = Field(default_factory=list)
    documents: List[MessDocumentOut] = Field(default_factory=list)
    employee_count: int = 0
    created_at: datetime


class AdminMessPayoutUpdateRequest(BaseModel):
    payout_mode: str = Field(..., pattern="^(LEDGER_MANUAL|ROUTE_LINKED|CASH_ONLY)$")
    payout_status: str = Field(..., pattern="^(PENDING_SETUP|VERIFIED|SUSPENDED)$")
    razorpay_account_id: Optional[str] = Field(default=None, max_length=64)
    settlement_bank_ref: Optional[str] = Field(default=None, max_length=120)
