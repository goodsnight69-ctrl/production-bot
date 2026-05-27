"""support tickets broadcasts and review notes

Revision ID: 0003_support_broadcast_review
Revises: 0002_dynamic_rbac_categories
Create Date: 2026-05-21
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0003_support_broadcast_review"
down_revision = "0002_dynamic_rbac_categories"
branch_labels = None
depends_on = None


def _table_exists(table: str) -> bool:
    bind = op.get_bind()
    return bool(bind.execute(sa.text("select 1 from information_schema.tables where table_name=:table"), {"table": table}).scalar())


def upgrade() -> None:
    bind = op.get_bind()
    if _table_exists("support_tickets") and _table_exists("payment_review_notes") and _table_exists("scheduled_broadcasts"):
        return

    ticket_status = postgresql.ENUM("OPEN", "PENDING", "ESCALATED", "RESOLVED", "CLOSED", name="ticket_status")
    ticket_kind = postgresql.ENUM("USER", "ADMIN", "INTERNAL_NOTE", "SYSTEM", name="ticket_message_kind")
    broadcast_status = postgresql.ENUM("DRAFT", "SCHEDULED", "SENDING", "SENT", "CANCELLED", name="broadcast_status")
    ticket_status.create(bind, checkfirst=True)
    ticket_kind.create(bind, checkfirst=True)
    broadcast_status.create(bind, checkfirst=True)

    op.create_table(
        "payment_review_notes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("payment_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("payments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("admin_id", sa.Integer(), sa.ForeignKey("admins.id", ondelete="SET NULL")),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("is_internal", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=False), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=False), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_payment_review_notes_payment_id", "payment_review_notes", ["payment_id"])

    op.create_table(
        "support_tickets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("category_id", sa.Integer(), sa.ForeignKey("categories.id", ondelete="SET NULL")),
        sa.Column("category_slug", sa.String(64)),
        sa.Column("subject", sa.String(200), nullable=False),
        sa.Column("status", ticket_status, nullable=False),
        sa.Column("assigned_admin_id", sa.Integer(), sa.ForeignKey("admins.id", ondelete="SET NULL")),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="2"),
        sa.Column("last_user_message_at", sa.DateTime(timezone=False)),
        sa.Column("last_admin_message_at", sa.DateTime(timezone=False)),
        sa.Column("resolved_at", sa.DateTime(timezone=False)),
        sa.Column("deleted_at", sa.DateTime(timezone=False)),
        sa.Column("created_at", sa.DateTime(timezone=False), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=False), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_support_tickets_status_assignee", "support_tickets", ["status", "assigned_admin_id"])
    op.create_index("ix_support_tickets_user_status", "support_tickets", ["user_id", "status"])

    op.create_table(
        "ticket_messages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("ticket_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("support_tickets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", ticket_kind, nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("admin_id", sa.Integer(), sa.ForeignKey("admins.id", ondelete="SET NULL")),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("attachment_path", sa.String(500)),
        sa.Column("telegram_file_id", sa.String(255)),
        sa.Column("metadata_json", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=False), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=False), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_ticket_messages_ticket_created", "ticket_messages", ["ticket_id", "created_at"])

    op.create_table(
        "scheduled_broadcasts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("created_by_admin_id", sa.Integer(), sa.ForeignKey("admins.id", ondelete="SET NULL")),
        sa.Column("category_id", sa.Integer(), sa.ForeignKey("categories.id", ondelete="SET NULL")),
        sa.Column("category_slug", sa.String(64)),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("status", broadcast_status, nullable=False),
        sa.Column("scheduled_at", sa.DateTime(timezone=False)),
        sa.Column("sent_at", sa.DateTime(timezone=False)),
        sa.Column("sent_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("deleted_at", sa.DateTime(timezone=False)),
        sa.Column("created_at", sa.DateTime(timezone=False), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=False), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_broadcast_status_scheduled", "scheduled_broadcasts", ["status", "scheduled_at"])


def downgrade() -> None:
    op.drop_table("scheduled_broadcasts")
    op.drop_table("ticket_messages")
    op.drop_table("support_tickets")
    op.drop_table("payment_review_notes")

