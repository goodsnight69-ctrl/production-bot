from datetime import datetime

from aiogram import F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import CallbackQuery, Message
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.configs.settings import get_settings
from app.database.models import Category, Referral, SubscriptionInstance, User
from app.services.analytics import track_event
from app.services.categories import active_categories, get_category, get_category_from_start_arg
from app.utils.formatting import human_dt
from app.utils.telegram import category_keyboard, category_select_keyboard, main_menu_keyboard, plan_summary, plans_keyboard

router = Router(name="start")


async def upsert_user(message: Message, session: AsyncSession, category: Category | None = None) -> User:
    tg = message.from_user
    user = await session.scalar(select(User).where(User.telegram_id == tg.id))
    now = datetime.utcnow()
    if user is None:
        user = User(
            telegram_id=tg.id,
            username=tg.username,
            full_name=tg.full_name,
            language_code=tg.language_code,
            category_id=category.id if category else None,
            category_slug=category.slug if category else None,
            last_seen_at=now,
        )
        session.add(user)
        await session.flush()
    else:
        user.username = tg.username
        user.full_name = tg.full_name
        user.language_code = tg.language_code
        if category:
            user.category_id = category.id
            user.category_slug = category.slug
        user.last_seen_at = now
    await track_event(session, "bot_start", category_slug=category.slug if category else user.category_slug, user_id=user.id)
    await session.commit()
    await session.refresh(user)
    return user


async def render_main_menu(message_or_callback, session: AsyncSession, user: User | None = None) -> None:
    text = (
        "<b>Subscription OS</b>\n\n"
        "Manage premium access, plans, demos, renewals, support, and payment verification from one smooth Telegram control center."
    )
    if isinstance(message_or_callback, CallbackQuery):
        await message_or_callback.message.edit_text(text, reply_markup=main_menu_keyboard())
        await message_or_callback.answer()
    else:
        await message_or_callback.answer(text, reply_markup=main_menu_keyboard())


@router.message(CommandStart())
async def start(message: Message, command: CommandObject, session: AsyncSession) -> None:
    category = await get_category_from_start_arg(session, command.args) if command.args else None
    user = await upsert_user(message, session, category)
    if command.args and "_ref_" in command.args:
        referrer_raw = command.args.split("_ref_", 1)[1]
        if referrer_raw.isdigit():
            referrer = await session.scalar(select(User).where(User.telegram_id == int(referrer_raw)))
            existing = await session.scalar(select(Referral).where(Referral.referred_user_id == user.id))
            if referrer and referrer.id != user.id and existing is None:
                session.add(Referral(referrer_user_id=referrer.id, referred_user_id=user.id))
                await session.commit()

    if category:
        await message.bot.send_chat_action(message.chat.id, "typing")
        await message.answer(f"<i>{category.animation_text or 'Loading your premium corridor...'}</i>")
        title = category.landing_title or category.name
        body = category.onboarding_message or category.welcome_message
        description = f"\n\n{category.landing_description}" if category.landing_description else ""
        await message.answer(f"<b>{title}</b>{description}\n\n{body}", reply_markup=category_keyboard(category))
        return
    await render_main_menu(message, session, user)


@router.message(Command("menu"))
async def menu_command(message: Message, session: AsyncSession) -> None:
    user = await upsert_user(message, session)
    await render_main_menu(message, session, user)


@router.callback_query(F.data == "menu:main")
async def main_menu(callback: CallbackQuery, session: AsyncSession) -> None:
    await render_main_menu(callback, session)


@router.callback_query(F.data.startswith("noop:"))
async def noop(callback: CallbackQuery) -> None:
    await callback.answer()


@router.callback_query(F.data == "menu:categories")
async def categories(callback: CallbackQuery, session: AsyncSession) -> None:
    rows = await active_categories(session)
    await callback.message.edit_text("<b>📂 Categories</b>\n\nChoose a premium access corridor.", reply_markup=category_select_keyboard(rows))
    await callback.answer()


@router.callback_query(F.data == "menu:pricing")
async def pricing(callback: CallbackQuery, session: AsyncSession) -> None:
    rows = await active_categories(session)
    text = "<b>💳 Pricing</b>\n\nSelect a category to compare plans and offers."
    await callback.message.edit_text(text, reply_markup=category_select_keyboard(rows))
    await callback.answer()


@router.callback_query(F.data == "menu:subscription")
async def my_subscription(callback: CallbackQuery, session: AsyncSession) -> None:
    user = await session.scalar(select(User).where(User.telegram_id == callback.from_user.id))
    if not user:
        await callback.message.edit_text("No profile found. Press Main Menu and start again.", reply_markup=main_menu_keyboard())
        await callback.answer()
        return
    subs = (
        await session.scalars(
            select(SubscriptionInstance)
            .where(SubscriptionInstance.user_id == user.id, SubscriptionInstance.deleted_at.is_(None))
            .order_by(SubscriptionInstance.created_at.desc())
            .limit(5)
        )
    ).all()
    if not subs:
        text = "<b>👤 My Subscription</b>\n\nNo active subscription yet. Choose a plan to unlock access."
    else:
        lines = ["<b>👤 My Subscription</b>"]
        for sub in subs:
            plan = f" · {sub.plan_code}" if sub.plan_code else ""
            lines.append(f"\n{sub.category_slug}{plan} · <b>{sub.status.value}</b>\nExpires: {human_dt(sub.expires_at)}")
        text = "\n".join(lines)
    await callback.message.edit_text(text, reply_markup=main_menu_keyboard())
    await callback.answer()


@router.callback_query(F.data == "menu:renew")
async def renew(callback: CallbackQuery, session: AsyncSession) -> None:
    user = await session.scalar(select(User).where(User.telegram_id == callback.from_user.id))
    category = await get_category(session, user.category_slug) if user and user.category_slug else None
    if category:
        await callback.message.edit_text("<b>🔄 Renew</b>\n\nPick your renewal plan.", reply_markup=plans_keyboard(category))
    else:
        rows = await active_categories(session)
        await callback.message.edit_text("<b>🔄 Renew</b>\n\nSelect a category first.", reply_markup=category_select_keyboard(rows))
    await callback.answer()


@router.callback_query(F.data == "menu:faq")
async def faq(callback: CallbackQuery) -> None:
    text = (
        "<b>❓ FAQ</b>\n\n"
        "<b>How do I pay?</b>\nSelect a plan, scan the QR, then upload your payment screenshot.\n\n"
        "<b>How long does verification take?</b>\nMost clean screenshots are verified automatically. Flagged screenshots go to admin review.\n\n"
        "<b>Where is my access?</b>\nAfter verification, access enters admin delivery. You receive the private invite only after delivery is completed."
    )
    await callback.message.edit_text(text, reply_markup=main_menu_keyboard())
    await callback.answer()


@router.callback_query(F.data.startswith("cat:"))
async def category_screen(callback: CallbackQuery, session: AsyncSession) -> None:
    category = await get_category(session, callback.data.split(":", 1)[1])
    title = category.landing_title or category.name
    body = category.onboarding_message or category.welcome_message
    description = f"\n\n{category.landing_description}" if category.landing_description else ""
    await callback.message.edit_text(f"<b>{title}</b>{description}\n\n{body}", reply_markup=category_keyboard(category))
    await callback.answer()


@router.callback_query(F.data.startswith("features:"))
async def category_features(callback: CallbackQuery, session: AsyncSession) -> None:
    category = await get_category(session, callback.data.split(":", 1)[1])
    features = category.settings_json.get("features") or ["Premium access", "Private invite delivery", "Invoice generation", "Renewal reminders"]
    text = f"<b>✨ {category.name} Features</b>\n\n" + "\n".join(f"• {item}" for item in features)
    await callback.message.edit_text(text, reply_markup=category_keyboard(category))
    await callback.answer()


@router.callback_query(F.data.startswith("plans:"))
async def plans(callback: CallbackQuery, session: AsyncSession) -> None:
    category = await get_category(session, callback.data.split(":", 1)[1])
    text = f"{plan_summary(category)}\n\nSmart pick: choose the Most Popular plan if you want the best value-to-duration ratio."
    await callback.message.edit_text(text, reply_markup=plans_keyboard(category))
    await callback.answer()


@router.callback_query(F.data.startswith("referral:"))
async def referral(callback: CallbackQuery, session: AsyncSession) -> None:
    category = await get_category(session, callback.data.split(":", 1)[1])
    settings = get_settings()
    link = f"https://t.me/{settings.bot_username}?start={category.slug}_ref_{callback.from_user.id}"
    await callback.message.edit_text(
        f"<b>{category.name} referral link</b>\n\n"
        f"<code>{link}</code>\n\n"
        "Rewards are credited after the referred user completes a verified payment.",
        reply_markup=category_keyboard(category),
    )
    await callback.answer()
