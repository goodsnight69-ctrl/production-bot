from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import User
from app.services.demo_service import demo_page, plan_demo_page, seed_demo_categories, track_demo_click
from app.utils.telegram import main_menu_keyboard

router = Router(name="demos")


@router.callback_query(F.data.startswith("demos:"))
async def browse_demos(callback: CallbackQuery, session: AsyncSession) -> None:
    _, category_raw, page_raw = callback.data.split(":", 2)
    await seed_demo_categories(session)
    user = await session.scalar(select(User).where(User.telegram_id == callback.from_user.id))
    await track_demo_click(session, user, category_raw, {"page": int(page_raw)})
    text, keyboard = await demo_page(session, category_raw, int(page_raw))
    await callback.message.edit_text(text, reply_markup=keyboard)
    await callback.answer()


@router.callback_query(F.data.startswith("plan_demos:"))
async def browse_plan_demos(callback: CallbackQuery, session: AsyncSession) -> None:
    _, category_raw, plan_code, page_raw = callback.data.split(":", 3)
    user = await session.scalar(select(User).where(User.telegram_id == callback.from_user.id))
    await track_demo_click(session, user, category_raw, {"plan": plan_code, "page": int(page_raw)})
    text, keyboard = await plan_demo_page(session, category_raw, plan_code, int(page_raw))
    await callback.message.edit_text(text, reply_markup=keyboard)
    await callback.answer()


@router.message(Command("searchdemo"))
async def search_demo(message: Message, session: AsyncSession) -> None:
    query = (message.text or "").split(maxsplit=1)
    if len(query) < 2:
        await message.answer("Usage: /searchdemo neon", reply_markup=main_menu_keyboard())
        return
    user = await session.scalar(select(User).where(User.telegram_id == message.from_user.id))
    category = user.category_slug if user and user.category_slug else "sinwave"
    await seed_demo_categories(session)
    await track_demo_click(session, user, category, {"search": query[1]})
    text, keyboard = await demo_page(session, category, query=query[1])
    await message.answer(text, reply_markup=keyboard)
