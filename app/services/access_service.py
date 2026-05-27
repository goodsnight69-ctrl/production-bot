from datetime import datetime, timedelta

from aiogram import Bot
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.configs.settings import get_settings
from app.database.models import AccessCode, Payment, Plan, Subscription, SubscriptionInstance, SubscriptionStatus, User
from app.services.categories import get_category
from app.utils.security import generate_access_code


async def _channel_id_for_payment(session: AsyncSession, payment: Payment) -> int | None:
    category = await get_category(session, payment.category_slug)
    if category.channel_id:
        return category.channel_id
    settings = get_settings()
    env_name = category.settings_json.get("channel_env_name")
    return getattr(settings, env_name, None) if env_name else None


async def grant_access(session: AsyncSession, bot: Bot, payment: Payment, user: User) -> tuple[Subscription, AccessCode]:
    plan = await session.get(Plan, payment.plan_id) if payment.plan_id else None
    channel_id = await _channel_id_for_payment(session, payment)
    now = datetime.utcnow()
    duration_days = plan.duration_days if plan else 30
    expires_at = None if duration_days is None else now + timedelta(days=duration_days)
    invite_link = None

    if channel_id:
        invite = await bot.create_chat_invite_link(
            chat_id=channel_id,
            expire_date=expires_at,
            member_limit=1,
            creates_join_request=False,
            name=f"{payment.category_slug}-{user.telegram_id}-{str(payment.id)[:8]}",
        )
        invite_link = invite.invite_link

    subscription = Subscription(
        user_id=user.id,
        payment_id=payment.id,
        category_id=payment.category_id,
        category_slug=payment.category_slug,
        status=SubscriptionStatus.ACTIVE,
        starts_at=now,
        expires_at=expires_at,
        channel_id=channel_id,
        invite_link=invite_link,
    )
    access_code = AccessCode(
        code=generate_access_code(payment.category_slug),
        user_id=user.id,
        payment_id=payment.id,
        category_id=payment.category_id,
        category_slug=payment.category_slug,
        expires_at=expires_at,
    )
    instance = SubscriptionInstance(
        user_id=user.id,
        payment_id=payment.id,
        category_id=payment.category_id,
        category_slug=payment.category_slug,
        plan_id=plan.id if plan else None,
        plan_code=plan.code if plan else None,
        status=SubscriptionStatus.ACTIVE,
        starts_at=now,
        expires_at=expires_at,
        channel_id=channel_id,
        invite_link=invite_link,
        delivery_metadata={"access_code": access_code.code},
    )
    session.add_all([subscription, access_code, instance])
    await session.flush()
    return subscription, access_code


async def revoke_access(session: AsyncSession, bot: Bot, payment: Payment, user: User) -> None:
    instances = (
        await session.scalars(
            select(SubscriptionInstance).where(
                SubscriptionInstance.payment_id == payment.id,
                SubscriptionInstance.status == SubscriptionStatus.ACTIVE,
            )
        )
    ).all()
    for instance in instances:
        instance.status = SubscriptionStatus.CANCELLED
        if instance.channel_id:
            try:
                await bot.ban_chat_member(instance.channel_id, user.telegram_id)
                await bot.unban_chat_member(instance.channel_id, user.telegram_id, only_if_banned=True)
            except Exception:
                pass
