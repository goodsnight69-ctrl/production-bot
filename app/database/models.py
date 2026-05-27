from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, Enum, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import INET, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, JSONDict, TimestampMixin


class PaymentStatus(str, enum.Enum):
    PENDING = "pending"
    UNDER_REVIEW = "under_review"
    APPROVED_PENDING_DELIVERY = "approved_pending_delivery"
    DELIVERED = "delivered"
    REJECTED = "rejected"
    REFUNDED = "refunded"
    PENDING_SCREENSHOT = "pending"
    VERIFYING = "under_review"
    VERIFIED = "approved_pending_delivery"
    FLAGGED = "under_review"


class SubscriptionStatus(str, enum.Enum):
    ACTIVE = "active"
    EXPIRED = "expired"
    CANCELLED = "cancelled"
    TRIAL = "trial"


class RiskLevel(str, enum.Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class AggregationPeriod(str, enum.Enum):
    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"
    YEARLY = "yearly"


class TicketStatus(str, enum.Enum):
    OPEN = "open"
    PENDING = "pending"
    ESCALATED = "escalated"
    RESOLVED = "resolved"
    CLOSED = "closed"


class TicketMessageKind(str, enum.Enum):
    USER = "user"
    ADMIN = "admin"
    INTERNAL_NOTE = "internal_note"
    SYSTEM = "system"


class BroadcastStatus(str, enum.Enum):
    DRAFT = "draft"
    SCHEDULED = "scheduled"
    SENDING = "sending"
    SENT = "sent"
    CANCELLED = "cancelled"


class SoftDeleteMixin:
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False), index=True)


class Category(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    category_slug: Mapped[str | None] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(160))
    landing_title: Mapped[str | None] = mapped_column(String(200))
    landing_description: Mapped[str | None] = mapped_column(Text)
    onboarding_message: Mapped[str | None] = mapped_column(Text)
    theme: Mapped[str] = mapped_column(String(64), default="custom", nullable=False)
    theme_color: Mapped[str] = mapped_column(String(32), default="#fbbf24", nullable=False)
    welcome_banner: Mapped[str | None] = mapped_column(String(500))
    banner_path: Mapped[str | None] = mapped_column(String(500))
    logo_path: Mapped[str | None] = mapped_column(String(500))
    welcome_message: Mapped[str] = mapped_column(Text, default="", nullable=False)
    animation_text: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    custom_button_text: Mapped[str | None] = mapped_column(String(80))
    demo_bot_url: Mapped[str | None] = mapped_column(String(500))
    demo_bot_link: Mapped[str | None] = mapped_column(String(500))
    special_start_param: Mapped[str | None] = mapped_column(String(64), unique=True, index=True)
    channel_id: Mapped[int | None] = mapped_column(BigInteger)
    is_visible: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=100, nullable=False)
    settings_json: Mapped[JSONDict] = mapped_column(JSONB, default=dict, nullable=False)

    plans: Mapped[list[Plan]] = relationship(back_populates="category")


class User(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, unique=True, index=True, nullable=False)
    username: Mapped[str | None] = mapped_column(String(128), index=True)
    full_name: Mapped[str | None] = mapped_column(String(255))
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"), index=True)
    category_slug: Mapped[str | None] = mapped_column(String(64), index=True)
    language_code: Mapped[str | None] = mapped_column(String(16))
    trust_score: Mapped[int] = mapped_column(Integer, default=70, nullable=False)
    risk_score: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_blocked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
    profile: Mapped[JSONDict] = mapped_column(JSONB, default=dict, nullable=False)

    category: Mapped[Category | None] = relationship()
    payments: Mapped[list[Payment]] = relationship(back_populates="user")
    subscriptions: Mapped[list[Subscription]] = relationship(back_populates="user")


class Plan(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "plans"
    __table_args__ = (
        UniqueConstraint("category_id", "code", name="uq_plan_category_code"),
        Index("ix_plans_category_active_sort", "category_id", "is_active", "sort_order"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id", ondelete="CASCADE"), index=True)
    category_slug: Mapped[str] = mapped_column(String(64), index=True)
    code: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(128))
    label: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    amount_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_days: Mapped[int | None] = mapped_column(Integer)
    discount_percent: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    features: Mapped[JSONDict] = mapped_column(JSONB, default=dict, nullable=False)
    metadata_json: Mapped[JSONDict] = mapped_column(JSONB, default=dict, nullable=False)
    is_most_popular: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=100, nullable=False)

    category: Mapped[Category] = relationship(back_populates="plans")
    payments: Mapped[list[Payment]] = relationship(back_populates="plan")
    demo_links: Mapped[list[PlanDemoLink]] = relationship(back_populates="plan", cascade="all, delete-orphan")


class PlanDemoLink(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "plan_demo_links"
    __table_args__ = (Index("ix_plan_demo_links_plan_sort", "plan_id", "sort_order"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("plans.id", ondelete="CASCADE"), index=True)
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"), index=True)
    title: Mapped[str] = mapped_column(String(160))
    url: Mapped[str] = mapped_column(String(500))
    media_type: Mapped[str] = mapped_column(String(32), default="link", nullable=False)
    preview_video_url: Mapped[str | None] = mapped_column(String(500))
    instructions: Mapped[str | None] = mapped_column(Text)
    media_gallery: Mapped[JSONDict] = mapped_column(JSONB, default=dict, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=100, nullable=False)

    plan: Mapped[Plan] = relationship(back_populates="demo_links")


class Payment(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "payments"
    __table_args__ = (
        Index("ix_payments_status_category", "status", "category_slug"),
        Index("ix_payments_reference", "reference_id"),
        Index("ix_payments_user_status", "user_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    plan_id: Mapped[int | None] = mapped_column(ForeignKey("plans.id", ondelete="SET NULL"))
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"), index=True)
    category_slug: Mapped[str] = mapped_column(String(64), index=True)
    amount_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(8), default="INR", nullable=False)
    status: Mapped[PaymentStatus] = mapped_column(Enum(PaymentStatus, name="payment_status"), default=PaymentStatus.PENDING)
    upi_id_expected: Mapped[str] = mapped_column(String(255))
    reference_id: Mapped[str | None] = mapped_column(String(128), index=True)
    screenshot_path: Mapped[str | None] = mapped_column(String(500))
    original_image_path: Mapped[str | None] = mapped_column(String(500))
    screenshot_uploaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
    screenshot_ip: Mapped[str | None] = mapped_column(INET)
    device_fingerprint_hash: Mapped[str | None] = mapped_column(String(128), index=True)
    image_hash: Mapped[str | None] = mapped_column(String(128), index=True)
    ocr_text: Mapped[str | None] = mapped_column(Text)
    extracted_data: Mapped[JSONDict] = mapped_column(JSONB, default=dict, nullable=False)
    verification_report: Mapped[JSONDict] = mapped_column(JSONB, default=dict, nullable=False)
    ai_confidence: Mapped[float] = mapped_column(Numeric(5, 4), default=0)
    fraud_score: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    risk_level: Mapped[RiskLevel] = mapped_column(Enum(RiskLevel, name="risk_level"), default=RiskLevel.LOW)
    reviewed_by_admin_id: Mapped[int | None] = mapped_column(ForeignKey("admins.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
    approved_by_admin_id: Mapped[int | None] = mapped_column(ForeignKey("admins.id", ondelete="SET NULL"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
    delivered_by_admin_id: Mapped[int | None] = mapped_column(ForeignKey("admins.id", ondelete="SET NULL"))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
    revoked_by_admin_id: Mapped[int | None] = mapped_column(ForeignKey("admins.id", ondelete="SET NULL"))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
    delivery_note: Mapped[str | None] = mapped_column(Text)
    coupon_id: Mapped[int | None] = mapped_column(ForeignKey("coupons.id", ondelete="SET NULL"), index=True)
    coupon_code: Mapped[str | None] = mapped_column(String(64), index=True)
    discount_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    original_amount_paise: Mapped[int | None] = mapped_column(Integer)

    user: Mapped[User] = relationship(back_populates="payments")
    plan: Mapped[Plan | None] = relationship(back_populates="payments")
    category: Mapped[Category | None] = relationship()
    invoice: Mapped[Invoice | None] = relationship(back_populates="payment")
    review_notes: Mapped[list[PaymentReviewNote]] = relationship(back_populates="payment", cascade="all, delete-orphan")


class Subscription(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "subscriptions"
    __table_args__ = (Index("ix_subscriptions_expiry_status", "expires_at", "status"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    payment_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("payments.id", ondelete="SET NULL"))
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"), index=True)
    category_slug: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[SubscriptionStatus] = mapped_column(Enum(SubscriptionStatus, name="subscription_status"), default=SubscriptionStatus.ACTIVE)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=False))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
    channel_id: Mapped[int | None] = mapped_column(BigInteger)
    invite_link: Mapped[str | None] = mapped_column(String(500))
    renewal_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    user: Mapped[User] = relationship(back_populates="subscriptions")
    category: Mapped[Category | None] = relationship()


class SubscriptionInstance(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "subscription_instances"
    __table_args__ = (
        Index("ix_subscription_instances_user_plan_status", "user_id", "plan_id", "status"),
        Index("ix_subscription_instances_expiry_status", "expires_at", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    payment_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("payments.id", ondelete="SET NULL"), index=True)
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"), index=True)
    category_slug: Mapped[str] = mapped_column(String(64), index=True)
    plan_id: Mapped[int | None] = mapped_column(ForeignKey("plans.id", ondelete="SET NULL"), index=True)
    plan_code: Mapped[str | None] = mapped_column(String(64), index=True)
    status: Mapped[SubscriptionStatus] = mapped_column(Enum(SubscriptionStatus, name="subscription_status"), default=SubscriptionStatus.ACTIVE)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=False))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
    channel_id: Mapped[int | None] = mapped_column(BigInteger)
    invite_link: Mapped[str | None] = mapped_column(String(500))
    delivery_metadata: Mapped[JSONDict] = mapped_column(JSONB, default=dict, nullable=False)

    user: Mapped[User] = relationship()
    plan: Mapped[Plan | None] = relationship()
    category: Mapped[Category | None] = relationship()


class Invoice(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "invoices"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    invoice_no: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    payment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("payments.id", ondelete="CASCADE"), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"), index=True)
    category_slug: Mapped[str] = mapped_column(String(64), index=True)
    amount_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    pdf_path: Mapped[str] = mapped_column(String(500))
    metadata_json: Mapped[JSONDict] = mapped_column(JSONB, default=dict, nullable=False)

    payment: Mapped[Payment] = relationship(back_populates="invoice")


class LogEntry(Base, TimestampMixin):
    __tablename__ = "logs"
    __table_args__ = (Index("ix_logs_type_category", "event_type", "category_slug"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    event_type: Mapped[str] = mapped_column(String(128), index=True)
    category_slug: Mapped[str | None] = mapped_column(String(64), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    admin_id: Mapped[int | None] = mapped_column(ForeignKey("admins.id", ondelete="SET NULL"))
    message: Mapped[str] = mapped_column(Text)
    payload: Mapped[JSONDict] = mapped_column(JSONB, default=dict, nullable=False)


class DemoCategory(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "demo_categories"

    id: Mapped[int] = mapped_column(primary_key=True)
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id", ondelete="CASCADE"), index=True)
    category_slug: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(Text)
    preview_url: Mapped[str] = mapped_column(String(500))
    demo_bot_url: Mapped[str] = mapped_column(String(500))
    locked_teaser: Mapped[str] = mapped_column(Text)
    click_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    conversion_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class AccessCode(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "access_codes"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    payment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("payments.id", ondelete="CASCADE"))
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"), index=True)
    category_slug: Mapped[str] = mapped_column(String(64), index=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))


class FlaggedPayment(Base, TimestampMixin):
    __tablename__ = "flagged_payments"

    id: Mapped[int] = mapped_column(primary_key=True)
    payment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("payments.id", ondelete="CASCADE"), unique=True)
    reasons: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    risk_level: Mapped[RiskLevel] = mapped_column(Enum(RiskLevel, name="risk_level"))
    resolved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    resolution_note: Mapped[str | None] = mapped_column(Text)


class PaymentReviewNote(Base, TimestampMixin):
    __tablename__ = "payment_review_notes"

    id: Mapped[int] = mapped_column(primary_key=True)
    payment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("payments.id", ondelete="CASCADE"), index=True)
    admin_id: Mapped[int | None] = mapped_column(ForeignKey("admins.id", ondelete="SET NULL"), index=True)
    note: Mapped[str] = mapped_column(Text)
    is_internal: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    payment: Mapped[Payment] = relationship(back_populates="review_notes")


class Permission(Base, TimestampMixin):
    __tablename__ = "permissions"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    group_name: Mapped[str] = mapped_column(String(64), default="general", nullable=False)


class Role(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    slug: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    is_system: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    permissions: Mapped[list[RolePermission]] = relationship(back_populates="role", cascade="all, delete-orphan")
    admins: Mapped[list[AdminRoleAssignment]] = relationship(back_populates="role", cascade="all, delete-orphan")


class RolePermission(Base, TimestampMixin):
    __tablename__ = "role_permissions"
    __table_args__ = (UniqueConstraint("role_id", "permission_id", name="uq_role_permission"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id", ondelete="CASCADE"), index=True)
    permission_id: Mapped[int] = mapped_column(ForeignKey("permissions.id", ondelete="CASCADE"), index=True)

    role: Mapped[Role] = relationship(back_populates="permissions")
    permission: Mapped[Permission] = relationship()


class AdminRoleAssignment(Base, TimestampMixin):
    __tablename__ = "admin_roles"
    __table_args__ = (UniqueConstraint("admin_id", "role_id", name="uq_admin_role"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    admin_id: Mapped[int] = mapped_column(ForeignKey("admins.id", ondelete="CASCADE"), index=True)
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id", ondelete="CASCADE"), index=True)

    admin: Mapped[Admin] = relationship(back_populates="roles")
    role: Mapped[Role] = relationship(back_populates="admins")


class Admin(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "admins"

    id: Mapped[int] = mapped_column(primary_key=True)
    telegram_id: Mapped[int | None] = mapped_column(BigInteger, unique=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
    failed_login_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))

    roles: Mapped[list[AdminRoleAssignment]] = relationship(back_populates="admin", cascade="all, delete-orphan")


class SupportTicket(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "support_tickets"
    __table_args__ = (
        Index("ix_support_tickets_status_assignee", "status", "assigned_admin_id"),
        Index("ix_support_tickets_user_status", "user_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"), index=True)
    category_slug: Mapped[str | None] = mapped_column(String(64), index=True)
    subject: Mapped[str] = mapped_column(String(200))
    status: Mapped[TicketStatus] = mapped_column(Enum(TicketStatus, name="ticket_status"), default=TicketStatus.OPEN, index=True)
    assigned_admin_id: Mapped[int | None] = mapped_column(ForeignKey("admins.id", ondelete="SET NULL"), index=True)
    priority: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    last_user_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
    last_admin_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))

    user: Mapped[User] = relationship()
    assigned_admin: Mapped[Admin | None] = relationship()
    messages: Mapped[list[TicketMessage]] = relationship(back_populates="ticket", cascade="all, delete-orphan")


class TicketMessage(Base, TimestampMixin):
    __tablename__ = "ticket_messages"
    __table_args__ = (Index("ix_ticket_messages_ticket_created", "ticket_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    ticket_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("support_tickets.id", ondelete="CASCADE"), index=True)
    kind: Mapped[TicketMessageKind] = mapped_column(Enum(TicketMessageKind, name="ticket_message_kind"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    admin_id: Mapped[int | None] = mapped_column(ForeignKey("admins.id", ondelete="SET NULL"), index=True)
    body: Mapped[str] = mapped_column(Text)
    attachment_path: Mapped[str | None] = mapped_column(String(500))
    telegram_file_id: Mapped[str | None] = mapped_column(String(255))
    metadata_json: Mapped[JSONDict] = mapped_column(JSONB, default=dict, nullable=False)

    ticket: Mapped[SupportTicket] = relationship(back_populates="messages")


class DeviceFingerprint(Base, TimestampMixin):
    __tablename__ = "device_fingerprints"
    __table_args__ = (Index("ix_fingerprint_user_hash", "user_id", "fingerprint_hash"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    admin_id: Mapped[int | None] = mapped_column(ForeignKey("admins.id", ondelete="CASCADE"), index=True)
    fingerprint_hash: Mapped[str] = mapped_column(String(128), index=True)
    ip_address: Mapped[str | None] = mapped_column(INET)
    user_agent: Mapped[str | None] = mapped_column(Text)
    timezone: Mapped[str | None] = mapped_column(String(64))
    metadata_json: Mapped[JSONDict] = mapped_column(JSONB, default=dict, nullable=False)


class AnalyticsEvent(Base, TimestampMixin):
    __tablename__ = "analytics"
    __table_args__ = (Index("ix_analytics_event_category", "event_name", "category_slug"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    event_name: Mapped[str] = mapped_column(String(128), index=True)
    category_slug: Mapped[str | None] = mapped_column(String(64), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    amount_paise: Mapped[int | None] = mapped_column(Integer)
    payload: Mapped[JSONDict] = mapped_column(JSONB, default=dict, nullable=False)


class AnalyticsAggregate(Base, TimestampMixin):
    __tablename__ = "analytics_aggregates"
    __table_args__ = (
        UniqueConstraint("period", "bucket_start", "category_slug", name="uq_analytics_aggregate_bucket"),
        Index("ix_analytics_aggregates_period_bucket", "period", "bucket_start"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    period: Mapped[AggregationPeriod] = mapped_column(Enum(AggregationPeriod, name="aggregation_period"), index=True)
    bucket_start: Mapped[datetime] = mapped_column(DateTime(timezone=False), index=True)
    bucket_end: Mapped[datetime] = mapped_column(DateTime(timezone=False), index=True)
    category_slug: Mapped[str | None] = mapped_column(String(64), index=True)
    revenue_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    approvals: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_payments: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    fraud_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    new_users: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    renewals: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    active_subscriptions: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    refunds: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    metadata_json: Mapped[JSONDict] = mapped_column(JSONB, default=dict, nullable=False)


class Referral(Base, TimestampMixin):
    __tablename__ = "referrals"

    id: Mapped[int] = mapped_column(primary_key=True)
    referrer_user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    referred_user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    reward_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    converted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))


class Coupon(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "coupons"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"), index=True)
    category_slug: Mapped[str | None] = mapped_column(String(64), index=True)
    plan_id: Mapped[int | None] = mapped_column(ForeignKey("plans.id", ondelete="SET NULL"), index=True)
    discount_percent: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    flat_discount_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    min_purchase_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    per_user_limit: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    max_uses: Mapped[int | None] = mapped_column(Integer)
    used_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class CouponRedemption(Base, TimestampMixin):
    __tablename__ = "coupon_redemptions"
    __table_args__ = (
        Index("ix_coupon_redemptions_coupon_user", "coupon_id", "user_id"),
        Index("ix_coupon_redemptions_payment", "payment_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    coupon_id: Mapped[int] = mapped_column(ForeignKey("coupons.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    payment_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("payments.id", ondelete="SET NULL"), index=True)
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"))
    plan_id: Mapped[int | None] = mapped_column(ForeignKey("plans.id", ondelete="SET NULL"))
    code: Mapped[str] = mapped_column(String(64), index=True)
    original_amount_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    discount_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    final_amount_paise: Mapped[int] = mapped_column(Integer, nullable=False)


class ScheduledBroadcast(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "scheduled_broadcasts"
    __table_args__ = (Index("ix_broadcast_status_scheduled", "status", "scheduled_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    created_by_admin_id: Mapped[int | None] = mapped_column(ForeignKey("admins.id", ondelete="SET NULL"), index=True)
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"), index=True)
    category_slug: Mapped[str | None] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text)
    status: Mapped[BroadcastStatus] = mapped_column(Enum(BroadcastStatus, name="broadcast_status"), default=BroadcastStatus.DRAFT, index=True)
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
    sent_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class WalletLedger(Base, TimestampMixin):
    __tablename__ = "wallet_ledger"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    amount_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(String(160))
    balance_after_paise: Mapped[int] = mapped_column(Integer, nullable=False)
