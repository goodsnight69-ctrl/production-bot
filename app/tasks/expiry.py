from datetime import datetime, timedelta

from aiogram import Bot
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database.models import Subscription, SubscriptionStatus
from app.services.analytics import track_event
from app.services.topic_logger import log_system
from app.utils.formatting import human_dt


async def send_renewal_reminders(session: AsyncSession, bot: Bot) -> int:
    now = datetime.utcnow()
    soon = now + timedelta(days=3)
    subscriptions = (
        await session.scalars(
            select(Subscription)
            .options(selectinload(Subscription.user))
            .where(
                Subscription.status == SubscriptionStatus.ACTIVE,
                Subscription.expires_at.is_not(None),
                Subscription.expires_at <= soon,
                Subscription.expires_at > now,
            )
        )
    ).all()
    sent = 0
    for sub in subscriptions:
        await bot.send_message(
            sub.user.telegram_id,
            f"Your {sub.category_slug} access expires on {human_dt(sub.expires_at)}. Renew from the bot to avoid interruption.",
        )
        await track_event(session, "renewal_reminder_sent", category_slug=sub.category_slug, user_id=sub.user_id)
        sent += 1
    await session.commit()
    return sent


async def remove_expired_subscriptions(session: AsyncSession, bot: Bot) -> int:
    now = datetime.utcnow()
    grace_cutoff = now - timedelta(days=2)
    subscriptions = (
        await session.scalars(
            select(Subscription)
            .options(selectinload(Subscription.user))
            .where(
                Subscription.status == SubscriptionStatus.ACTIVE,
                Subscription.expires_at.is_not(None),
                Subscription.expires_at <= grace_cutoff,
            )
        )
    ).all()
    removed = 0
    for sub in subscriptions:
        sub.status = SubscriptionStatus.EXPIRED
        if sub.channel_id:
            try:
                await bot.ban_chat_member(sub.channel_id, sub.user.telegram_id)
                await bot.unban_chat_member(sub.channel_id, sub.user.telegram_id, only_if_banned=True)
            except Exception as exc:
                await log_system(bot, f"Failed to remove expired member {sub.user.telegram_id}: {exc}")
        await bot.send_message(sub.user.telegram_id, f"Your {sub.category_slug} access has expired. Renew anytime from the bot.")
        await track_event(session, "subscription_expired", category_slug=sub.category_slug, user_id=sub.user_id)
        removed += 1
    await session.commit()
    if removed:
        await log_system(bot, f"Expired subscription cleanup removed {removed} users.")
    return removed


async def mark_grace_period_subscriptions(session: AsyncSession, bot: Bot) -> int:
    now = datetime.utcnow()
    grace_cutoff = now - timedelta(days=2)
    subscriptions = (
        await session.scalars(
            select(Subscription)
            .options(selectinload(Subscription.user))
            .where(
                Subscription.status == SubscriptionStatus.ACTIVE,
                Subscription.expires_at.is_not(None),
                Subscription.expires_at <= now,
                Subscription.expires_at > grace_cutoff,
            )
        )
    ).all()
    for sub in subscriptions:
        await bot.send_message(
            sub.user.telegram_id,
            f"Your {sub.category_slug} access is in grace period. Renew within 48 hours to avoid removal.",
        )
        await track_event(session, "subscription_grace_period", category_slug=sub.category_slug, user_id=sub.user_id)
    await session.commit()
    return len(subscriptions)
