import re
from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, field_validator

EMAIL_OTP_PURPOSES = "^(STUDENT_SIGNUP|OWNER_REGISTER|EMAIL_VERIFY|PASSWORD_RESET)$"


class EmailOtpSendRequest(BaseModel):
    email: EmailStr
    purpose: str = Field(..., pattern=EMAIL_OTP_PURPOSES)


class EmailOtpVerifyRequest(BaseModel):
    email: EmailStr
    otp: str = Field(..., min_length=6, max_length=6, pattern=r"^\d{6}$")
    purpose: str = Field(..., pattern=EMAIL_OTP_PURPOSES)


class EmailOtpSendResponse(BaseModel):
    sent: bool = True
    message: str = "Verification code sent."
    expires_in_seconds: int = 300
    cooldown_seconds: int = 60
    remaining_this_hour: int = 0


class EmailOtpVerifyResponse(BaseModel):
    verified: bool = True
    email: str
    purpose: str
    email_verification_token: str


class PasswordResetRequest(BaseModel):
    email: EmailStr


class PasswordResetConfirmRequest(BaseModel):
    email: EmailStr
    otp: Optional[str] = Field(default=None, min_length=6, max_length=6, pattern=r"^\d{6}$")
    email_verification_token: Optional[str] = Field(default=None, min_length=10)
    new_password: str = Field(..., min_length=6, max_length=128)


class StudentRegisterRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    mobile_number: str = Field(..., min_length=10, max_length=20)
    email: EmailStr
    email_verification_token: str = Field(..., min_length=10)
    password: str = Field(..., min_length=6, max_length=128)
    city: str = Field(default="Shirpur", min_length=2, max_length=80)
    college_name: Optional[str] = Field(default=None, max_length=160)

    @field_validator("mobile_number")
    @classmethod
    def normalize_mobile(cls, v: str) -> str:
        digits = re.sub(r"[\s\-()]+", "", v.strip())
        if len(digits) < 10:
            raise ValueError("Enter a valid mobile number")
        return digits


class OtpSendRequest(BaseModel):
    mobile_number: str = Field(..., min_length=10, max_length=20)
    purpose: str = Field(default="SIGNUP", pattern="^(SIGNUP|LOGIN|PHONE_CHANGE)$")


class OtpVerifyRequest(BaseModel):
    mobile_number: str = Field(..., min_length=10, max_length=20)
    purpose: str = Field(default="SIGNUP", pattern="^(SIGNUP|LOGIN|PHONE_CHANGE)$")
    otp_code: str = Field(..., min_length=4, max_length=10)


class LoginRequest(BaseModel):
    identifier: str = Field(..., min_length=2, max_length=255, description="Full name, email, mobile number, or username")
    password: str = Field(..., min_length=1, max_length=128)


class UserSummary(BaseModel):
    id: UUID
    role: str
    full_name: str
    email: Optional[str] = None
    mobile_number: Optional[str] = None
    username: Optional[str] = None
    city: Optional[str] = None
    college_name: Optional[str] = None
    is_active: bool
    is_mobile_verified: bool
    is_email_verified: bool = False
    mess_id: Optional[UUID] = None
    mess_name: Optional[str] = None
    mess_status: Optional[str] = None
    permissions: List[str] = Field(default_factory=list)


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserSummary


class MessageResponse(BaseModel):
    message: str


class OtpVerifyResponse(MessageResponse):
    linked_account: bool = False
