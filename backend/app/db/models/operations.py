import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class MealSchedule(Base):
    __tablename__ = "meal_schedules"
    __table_args__ = (UniqueConstraint("mess_id", "slot", name="uq_meal_schedule_mess_slot"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    mess_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("messes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    slot: Mapped[str] = mapped_column(String(20), nullable=False)
    is_served: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    start_time: Mapped[str] = mapped_column(String(10), nullable=False, default="12:00")
    end_time: Mapped[str] = mapped_column(String(10), nullable=False, default="14:30")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    mess = relationship("Mess", back_populates="schedules")


class MenuItem(Base):
    __tablename__ = "menu_items"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    mess_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("messes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    slot: Mapped[str] = mapped_column(String(20), nullable=False, default="LUNCH")
    diet_type: Mapped[str] = mapped_column(String(16), nullable=False, default="VEG")
    image_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    mess = relationship("Mess", back_populates="menu_items")


class DailyMenu(Base):
    __tablename__ = "daily_menus"
    __table_args__ = (
        UniqueConstraint("mess_id", "menu_date", "slot", name="uq_daily_menu_mess_date_slot"),
        Index(
            "uq_daily_menu_mess_date_session",
            "mess_id",
            "menu_date",
            "session_type",
            unique=True,
            postgresql_where=text("session_type IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    mess_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("messes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    menu_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    slot: Mapped[str] = mapped_column(String(20), nullable=False)
    session_type: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)  # MORNING | AFTERNOON | EVENING
    title: Mapped[str] = mapped_column(String(140), nullable=False)
    items_summary: Mapped[str] = mapped_column(Text, nullable=False)
    dishes_text: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    opening_time: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    closing_time: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    photo_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    menu_status: Mapped[str] = mapped_column(String(16), nullable=False, default="PUBLISHED", server_default="PUBLISHED")
    meal_price: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 2), nullable=True)
    max_plates: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    booked_plates: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    instructions: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    closed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    item_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    is_published: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    updated_by_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class IndividualMealConfig(Base):
    __tablename__ = "individual_meal_configs"
    __table_args__ = (UniqueConstraint("mess_id", "slot", name="uq_ind_meal_cfg_mess_slot"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    mess_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("messes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    slot: Mapped[str] = mapped_column(String(20), nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False, default=Decimal("0.00"))
    daily_limit: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    cutoff_time: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    mess = relationship("Mess", back_populates="individual_configs")


class SubscriptionPlan(Base):
    __tablename__ = "subscription_plans"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    mess_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("messes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    plan_type: Mapped[str] = mapped_column(String(24), nullable=False, default="CALENDAR")
    duration_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    total_meals: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    included_slots: Mapped[list] = mapped_column(JSONB, nullable=False, default=lambda: ["LUNCH", "DINNER"])
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    mess = relationship("Mess", back_populates="subscription_plans")


class MessPolicy(Base):
    __tablename__ = "mess_policies"
    __table_args__ = (
        UniqueConstraint("mess_id", "policy_type", "version_number", name="uq_mess_policy_version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    mess_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("messes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    policy_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    cancellation_allowed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    cancellation_deadline_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    refund_rule: Mapped[str] = mapped_column(String(32), nullable=False, default="FULL_REFUND")
    refund_percentage: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    carry_forward_allowed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    pause_allowed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    extension_allowed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    custom_terms: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    mess = relationship("Mess", back_populates="policies")


class MessStudent(Base):
    __tablename__ = "mess_students"
    __table_args__ = (
        UniqueConstraint("mess_id", "mobile_number", name="uq_mess_student_mobile"),
        Index("ix_mess_students_mess_email", "mess_id", "email"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    mess_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("messes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    mobile_number: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    plan_notes: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    enrollment_source: Mapped[str] = mapped_column(String(24), nullable=False, default="OFFLINE_ADDED")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="ACTIVE")
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    added_by_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
