from datetime import datetime
from pathlib import Path
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database.models import Admin, SupportTicket, TicketMessage, TicketMessageKind, TicketStatus, User
from app.services.analytics import track_event


async def create_ticket(
    session: AsyncSession,
    user: User,
    subject: str,
    body: str,
    attachment_path: str | None = None,
    telegram_file_id: str | None = None,
) -> SupportTicket:
    now = datetime.utcnow()
    ticket = SupportTicket(
        user_id=user.id,
        category_id=user.category_id,
        category_slug=user.category_slug,
        subject=subject[:200],
        status=TicketStatus.OPEN,
        last_user_message_at=now,
    )
    session.add(ticket)
    await session.flush()
    session.add(
        TicketMessage(
            ticket_id=ticket.id,
            kind=TicketMessageKind.USER,
            user_id=user.id,
            body=body,
            attachment_path=attachment_path,
            telegram_file_id=telegram_file_id,
        )
    )
    await track_event(session, "support_ticket_created", category_slug=user.category_slug, user_id=user.id)
    await session.commit()
    await session.refresh(ticket)
    return ticket


async def add_user_reply(
    session: AsyncSession,
    ticket: SupportTicket,
    user: User,
    body: str,
    attachment_path: str | None = None,
    telegram_file_id: str | None = None,
) -> TicketMessage:
    ticket.status = TicketStatus.OPEN if ticket.status != TicketStatus.ESCALATED else TicketStatus.ESCALATED
    ticket.last_user_message_at = datetime.utcnow()
    message = TicketMessage(
        ticket_id=ticket.id,
        kind=TicketMessageKind.USER,
        user_id=user.id,
        body=body,
        attachment_path=attachment_path,
        telegram_file_id=telegram_file_id,
    )
    session.add(message)
    await session.commit()
    return message


async def add_admin_reply(
    session: AsyncSession,
    ticket: SupportTicket,
    admin: Admin,
    body: str,
    internal: bool = False,
) -> TicketMessage:
    if not internal:
        ticket.status = TicketStatus.PENDING
        ticket.last_admin_message_at = datetime.utcnow()
    message = TicketMessage(
        ticket_id=ticket.id,
        kind=TicketMessageKind.INTERNAL_NOTE if internal else TicketMessageKind.ADMIN,
        admin_id=admin.id,
        body=body,
    )
    session.add(message)
    await session.commit()
    return message


async def user_tickets(session: AsyncSession, user: User, limit: int = 10) -> list[SupportTicket]:
    return (
        await session.scalars(
            select(SupportTicket)
            .where(SupportTicket.user_id == user.id, SupportTicket.deleted_at.is_(None))
            .order_by(SupportTicket.created_at.desc())
            .limit(limit)
        )
    ).all()


async def get_ticket_for_user(session: AsyncSession, ticket_id: str | UUID, user: User) -> SupportTicket | None:
    return await session.scalar(
        select(SupportTicket)
        .options(selectinload(SupportTicket.messages))
        .where(SupportTicket.id == UUID(str(ticket_id)), SupportTicket.user_id == user.id, SupportTicket.deleted_at.is_(None))
    )


def support_attachment_path(ticket_or_user_id: str, file_unique_id: str, suffix: str = ".bin") -> str:
    directory = Path("storage/support_attachments") / str(ticket_or_user_id)
    directory.mkdir(parents=True, exist_ok=True)
    return str(directory / f"{file_unique_id}{suffix}")
