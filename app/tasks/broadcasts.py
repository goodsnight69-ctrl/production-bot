from datetime import datetime

from aiogram import Bot
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import BroadcastStatus, ScheduledBroadcast, User


async def send_due_broadcasts(session: AsyncSession, bot: Bot) -> int:
    now = datetime.utcnow()
    broadcasts = (
        await session.scalars(
            select(ScheduledBroadcast).where(
                ScheduledBroadcast.deleted_at.is_(None),
                ScheduledBroadcast.status.in_([BroadcastStatus.DRAFT, BroadcastStatus.SCHEDULED]),
                (ScheduledBroadcast.scheduled_at.is_(None)) | (ScheduledBroadcast.scheduled_at <= now),
            )
        )
    ).all()
    sent_batches = 0
    for broadcast in broadcasts:
        broadcast.status = BroadcastStatus.SENDING
        users_query = select(User).where(User.deleted_at.is_(None), User.is_blocked.is_(False))
        if broadcast.category_slug:
            users_query = users_query.where(User.category_slug == broadcast.category_slug)
        users = (await session.scalars(users_query.limit(5000))).all()
        for user in users:
            try:
                await bot.send_message(user.telegram_id, f"<b>{broadcast.title}</b>\n\n{broadcast.body}")
                broadcast.sent_count += 1
            except Exception:
                broadcast.failed_count += 1
        broadcast.status = BroadcastStatus.SENT
        broadcast.sent_at = datetime.utcnow()
        sent_batches += 1
    await session.commit()
    return sent_batches
