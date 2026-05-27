"""dynamic rbac categories and analytics

Revision ID: 0002_dynamic_rbac_categories
Revises: 0001_initial
Create Date: 2026-05-21
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0002_dynamic_rbac_categories"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def _add_column_if_missing(table: str, column: sa.Column) -> None:
    bind = op.get_bind()
    exists = bind.execute(
        sa.text(
            "select 1 from information_schema.columns "
            "where table_name=:table and column_name=:column"
        ),
        {"table": table, "column": column.name},
    ).scalar()
    if not exists:
        op.add_column(table, column)


def _table_exists(table: str) -> bool:
    bind = op.get_bind()
    return bool(
        bind.execute(
            sa.text("select 1 from information_schema.tables where table_name=:table"),
            {"table": table},
        ).scalar()
    )


def upgrade() -> None:
    if _table_exists("categories") and _table_exists("roles") and _table_exists("analytics_aggregates"):
        return
    op.create_table(
        "categories",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("slug", sa.String(64), nullable=False, unique=True),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("theme", sa.String(64), nullable=False, server_default="custom"),
        sa.Column("theme_color", sa.String(32), nullable=False, server_default="#fbbf24"),
        sa.Column("banner_path", sa.String(500)),
        sa.Column("welcome_message", sa.Text(), nullable=False, server_default=""),
        sa.Column("animation_text", sa.String(255), nullable=False, server_default=""),
        sa.Column("demo_bot_url", sa.String(500)),
        sa.Column("channel_id", sa.BigInteger()),
        sa.Column("is_visible", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="100"),
        sa.Column("settings_json", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("deleted_at", sa.DateTime(timezone=False)),
        sa.Column("created_at", sa.DateTime(timezone=False), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=False), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_categories_slug", "categories", ["slug"])
    op.create_index("ix_categories_deleted_at", "categories", ["deleted_at"])

    for slug, name, theme, color, demo in [
        ("noir", "Noir Society", "luxury", "#d4af37", "https://t.me/NoirPreviewBot"),
        ("sinwave", "Sin Wave", "cyberpunk", "#ff3bd4", "https://t.me/SinWaveDemoBot"),
        ("gareeb", "Bhabhi Culture", "meme_premium", "#22c55e", "https://t.me/GareebTrialBot"),
    ]:
        op.execute(
            sa.text(
                "insert into categories (slug,name,theme,theme_color,demo_bot_url,welcome_message,animation_text,created_at,updated_at) "
                "values (:slug,:name,:theme,:color,:demo,:welcome,:animation,now(),now()) "
                "on conflict (slug) do nothing"
            ).bindparams(slug=slug, name=name, theme=theme, color=color, demo=demo, welcome=f"Welcome to {name}.", animation=f"Loading {name}...")
        )

    for table in ["users", "plans", "payments", "subscriptions", "invoices", "demo_categories", "access_codes", "coupons"]:
        _add_column_if_missing(table, sa.Column("category_id", sa.Integer(), sa.ForeignKey("categories.id", ondelete="SET NULL")))
        _add_column_if_missing(table, sa.Column("deleted_at", sa.DateTime(timezone=False)))

    for table in ["users", "plans", "payments", "subscriptions", "invoices", "logs", "demo_categories", "access_codes", "analytics", "coupons"]:
        op.execute(f"alter table {table} alter column category_slug type varchar(64) using lower(category_slug::text)")

    _add_column_if_missing("plans", sa.Column("label", sa.String(160), nullable=False, server_default=""))
    _add_column_if_missing("plans", sa.Column("discount_percent", sa.Integer(), nullable=False, server_default="0"))
    _add_column_if_missing("payments", sa.Column("original_image_path", sa.String(500)))
    _add_column_if_missing("payments", sa.Column("screenshot_uploaded_at", sa.DateTime(timezone=False)))
    _add_column_if_missing("payments", sa.Column("screenshot_ip", postgresql.INET()))
    _add_column_if_missing("payments", sa.Column("device_fingerprint_hash", sa.String(128)))
    _add_column_if_missing("payments", sa.Column("ocr_text", sa.Text()))
    _add_column_if_missing("payments", sa.Column("fraud_score", sa.Integer(), nullable=False, server_default="0"))
    _add_column_if_missing("admins", sa.Column("failed_login_count", sa.Integer(), nullable=False, server_default="0"))
    _add_column_if_missing("admins", sa.Column("locked_until", sa.DateTime(timezone=False)))
    _add_column_if_missing("admins", sa.Column("deleted_at", sa.DateTime(timezone=False)))
    op.drop_column("admins", "twofa_secret")
    op.drop_column("admins", "role")

    op.create_table(
        "permissions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(128), nullable=False, unique=True),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("group_name", sa.String(64), nullable=False, server_default="general"),
        sa.Column("created_at", sa.DateTime(timezone=False), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=False), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "roles",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(160), nullable=False, unique=True),
        sa.Column("slug", sa.String(80), nullable=False, unique=True),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("is_system", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("deleted_at", sa.DateTime(timezone=False)),
        sa.Column("created_at", sa.DateTime(timezone=False), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=False), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "role_permissions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("role_id", sa.Integer(), sa.ForeignKey("roles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("permission_id", sa.Integer(), sa.ForeignKey("permissions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=False), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=False), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("role_id", "permission_id", name="uq_role_permission"),
    )
    op.create_table(
        "admin_roles",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("admin_id", sa.Integer(), sa.ForeignKey("admins.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role_id", sa.Integer(), sa.ForeignKey("roles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=False), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=False), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("admin_id", "role_id", name="uq_admin_role"),
    )
    aggregation_period = postgresql.ENUM("DAILY", "WEEKLY", "MONTHLY", "YEARLY", name="aggregation_period")
    aggregation_period.create(op.get_bind(), checkfirst=True)
    op.create_table(
        "analytics_aggregates",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("period", aggregation_period, nullable=False),
        sa.Column("bucket_start", sa.DateTime(timezone=False), nullable=False),
        sa.Column("bucket_end", sa.DateTime(timezone=False), nullable=False),
        sa.Column("category_slug", sa.String(64)),
        sa.Column("revenue_paise", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("approvals", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed_payments", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("fraud_attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("new_users", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("renewals", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("active_subscriptions", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("refunds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("metadata_json", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=False), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=False), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("period", "bucket_start", "category_slug", name="uq_analytics_aggregate_bucket"),
    )


def downgrade() -> None:
    op.drop_table("analytics_aggregates")
    op.drop_table("admin_roles")
    op.drop_table("role_permissions")
    op.drop_table("roles")
    op.drop_table("permissions")
    op.add_column("admins", sa.Column("twofa_secret", sa.String(64)))
    op.add_column("admins", sa.Column("role", sa.String(32)))
    op.drop_table("categories")
