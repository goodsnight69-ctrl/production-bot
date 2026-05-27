"""delivery queue coupons and multi plan subscriptions

Revision ID: 0004_delivery_coupons_multiplan
Revises: 0003_support_broadcast_review
Create Date: 2026-05-27
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0004_delivery_coupons_multiplan"
down_revision = "0003_support_broadcast_review"
branch_labels = None
depends_on = None


def _table_exists(table: str) -> bool:
    bind = op.get_bind()
    return bool(bind.execute(sa.text("select 1 from information_schema.tables where table_name=:table"), {"table": table}).scalar())


def _column_exists(table: str, column: str) -> bool:
    bind = op.get_bind()
    return bool(
        bind.execute(
            sa.text("select 1 from information_schema.columns where table_name=:table and column_name=:column"),
            {"table": table, "column": column},
        ).scalar()
    )


def _index_exists(index: str) -> bool:
    bind = op.get_bind()
    return bool(bind.execute(sa.text("select 1 from pg_indexes where indexname=:index"), {"index": index}).scalar())


def _add_column_if_missing(table: str, column: sa.Column) -> None:
    if _table_exists(table) and not _column_exists(table, column.name):
        op.add_column(table, column)


def _create_index_if_missing(index: str, table: str, columns: list[str]) -> None:
    if _table_exists(table) and not _index_exists(index):
        op.create_index(index, table, columns)


def upgrade() -> None:
    bind = op.get_bind()
    for value in ["PENDING", "UNDER_REVIEW", "APPROVED_PENDING_DELIVERY", "DELIVERED", "REJECTED", "REFUNDED"]:
        bind.execute(sa.text(f"alter type payment_status add value if not exists '{value}'"))

    _add_column_if_missing("categories", sa.Column("category_slug", sa.String(64)))
    _add_column_if_missing("categories", sa.Column("landing_title", sa.String(200)))
    _add_column_if_missing("categories", sa.Column("landing_description", sa.Text()))
    _add_column_if_missing("categories", sa.Column("onboarding_message", sa.Text()))
    _add_column_if_missing("categories", sa.Column("welcome_banner", sa.String(500)))
    _add_column_if_missing("categories", sa.Column("logo_path", sa.String(500)))
    _add_column_if_missing("categories", sa.Column("custom_button_text", sa.String(80)))
    _add_column_if_missing("categories", sa.Column("demo_bot_link", sa.String(500)))
    _add_column_if_missing("categories", sa.Column("special_start_param", sa.String(64)))
    _create_index_if_missing("ix_categories_category_slug", "categories", ["category_slug"])
    _create_index_if_missing("ix_categories_special_start_param", "categories", ["special_start_param"])

    if _table_exists("categories"):
        bind.execute(sa.text("update categories set category_slug = slug where category_slug is null"))
        bind.execute(sa.text("update categories set special_start_param = slug where special_start_param is null"))
        bind.execute(sa.text("update categories set landing_title = name where landing_title is null"))
        bind.execute(sa.text("update categories set onboarding_message = welcome_message where onboarding_message is null"))

    _add_column_if_missing("plans", sa.Column("metadata_json", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")))

    _add_column_if_missing("payments", sa.Column("approved_by_admin_id", sa.Integer(), sa.ForeignKey("admins.id", ondelete="SET NULL")))
    _add_column_if_missing("payments", sa.Column("approved_at", sa.DateTime(timezone=False)))
    _add_column_if_missing("payments", sa.Column("delivered_by_admin_id", sa.Integer(), sa.ForeignKey("admins.id", ondelete="SET NULL")))
    _add_column_if_missing("payments", sa.Column("delivered_at", sa.DateTime(timezone=False)))
    _add_column_if_missing("payments", sa.Column("revoked_by_admin_id", sa.Integer(), sa.ForeignKey("admins.id", ondelete="SET NULL")))
    _add_column_if_missing("payments", sa.Column("revoked_at", sa.DateTime(timezone=False)))
    _add_column_if_missing("payments", sa.Column("delivery_note", sa.Text()))
    _add_column_if_missing("payments", sa.Column("coupon_id", sa.Integer(), sa.ForeignKey("coupons.id", ondelete="SET NULL")))
    _add_column_if_missing("payments", sa.Column("coupon_code", sa.String(64)))
    _add_column_if_missing("payments", sa.Column("discount_paise", sa.Integer(), nullable=False, server_default="0"))
    _add_column_if_missing("payments", sa.Column("original_amount_paise", sa.Integer()))
    _create_index_if_missing("ix_payments_coupon_id", "payments", ["coupon_id"])
    _create_index_if_missing("ix_payments_coupon_code", "payments", ["coupon_code"])

    _add_column_if_missing("coupons", sa.Column("plan_id", sa.Integer(), sa.ForeignKey("plans.id", ondelete="SET NULL")))
    _add_column_if_missing("coupons", sa.Column("flat_discount_paise", sa.Integer(), nullable=False, server_default="0"))
    _add_column_if_missing("coupons", sa.Column("min_purchase_paise", sa.Integer(), nullable=False, server_default="0"))
    _add_column_if_missing("coupons", sa.Column("per_user_limit", sa.Integer(), nullable=False, server_default="1"))
    _create_index_if_missing("ix_coupons_plan_id", "coupons", ["plan_id"])

    if not _table_exists("plan_demo_links"):
        op.create_table(
            "plan_demo_links",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("plan_id", sa.Integer(), sa.ForeignKey("plans.id", ondelete="CASCADE"), nullable=False),
            sa.Column("category_id", sa.Integer(), sa.ForeignKey("categories.id", ondelete="SET NULL")),
            sa.Column("title", sa.String(160), nullable=False),
            sa.Column("url", sa.String(500), nullable=False),
            sa.Column("media_type", sa.String(32), nullable=False, server_default="link"),
            sa.Column("preview_video_url", sa.String(500)),
            sa.Column("instructions", sa.Text()),
            sa.Column("media_gallery", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
            sa.Column("sort_order", sa.Integer(), nullable=False, server_default="100"),
            sa.Column("deleted_at", sa.DateTime(timezone=False)),
            sa.Column("created_at", sa.DateTime(timezone=False), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=False), nullable=False, server_default=sa.func.now()),
        )
    _create_index_if_missing("ix_plan_demo_links_plan_id", "plan_demo_links", ["plan_id"])
    _create_index_if_missing("ix_plan_demo_links_category_id", "plan_demo_links", ["category_id"])
    _create_index_if_missing("ix_plan_demo_links_plan_sort", "plan_demo_links", ["plan_id", "sort_order"])

    if not _table_exists("subscription_instances"):
        op.create_table(
            "subscription_instances",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("payment_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("payments.id", ondelete="SET NULL")),
            sa.Column("category_id", sa.Integer(), sa.ForeignKey("categories.id", ondelete="SET NULL")),
            sa.Column("category_slug", sa.String(64), nullable=False),
            sa.Column("plan_id", sa.Integer(), sa.ForeignKey("plans.id", ondelete="SET NULL")),
            sa.Column("plan_code", sa.String(64)),
            sa.Column("status", postgresql.ENUM(name="subscription_status", create_type=False), nullable=False),
            sa.Column("starts_at", sa.DateTime(timezone=False), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=False)),
            sa.Column("channel_id", sa.BigInteger()),
            sa.Column("invite_link", sa.String(500)),
            sa.Column("delivery_metadata", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
            sa.Column("deleted_at", sa.DateTime(timezone=False)),
            sa.Column("created_at", sa.DateTime(timezone=False), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=False), nullable=False, server_default=sa.func.now()),
        )
    _create_index_if_missing("ix_subscription_instances_user_id", "subscription_instances", ["user_id"])
    _create_index_if_missing("ix_subscription_instances_payment_id", "subscription_instances", ["payment_id"])
    _create_index_if_missing("ix_subscription_instances_plan_id", "subscription_instances", ["plan_id"])
    _create_index_if_missing("ix_subscription_instances_user_plan_status", "subscription_instances", ["user_id", "plan_id", "status"])
    _create_index_if_missing("ix_subscription_instances_expiry_status", "subscription_instances", ["expires_at", "status"])

    if not _table_exists("coupon_redemptions"):
        op.create_table(
            "coupon_redemptions",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("coupon_id", sa.Integer(), sa.ForeignKey("coupons.id", ondelete="CASCADE"), nullable=False),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("payment_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("payments.id", ondelete="SET NULL")),
            sa.Column("category_id", sa.Integer(), sa.ForeignKey("categories.id", ondelete="SET NULL")),
            sa.Column("plan_id", sa.Integer(), sa.ForeignKey("plans.id", ondelete="SET NULL")),
            sa.Column("code", sa.String(64), nullable=False),
            sa.Column("original_amount_paise", sa.Integer(), nullable=False),
            sa.Column("discount_paise", sa.Integer(), nullable=False),
            sa.Column("final_amount_paise", sa.Integer(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=False), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=False), nullable=False, server_default=sa.func.now()),
        )
    _create_index_if_missing("ix_coupon_redemptions_coupon_id", "coupon_redemptions", ["coupon_id"])
    _create_index_if_missing("ix_coupon_redemptions_user_id", "coupon_redemptions", ["user_id"])
    _create_index_if_missing("ix_coupon_redemptions_coupon_user", "coupon_redemptions", ["coupon_id", "user_id"])
    _create_index_if_missing("ix_coupon_redemptions_payment", "coupon_redemptions", ["payment_id"])


def downgrade() -> None:
    pass
