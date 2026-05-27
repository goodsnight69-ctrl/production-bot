from uuid import UUID

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import SupportTicket, TicketStatus, User
from app.services.support import add_user_reply, create_ticket, get_ticket_for_user, support_attachment_path, user_tickets
from app.utils.telegram import main_menu_keyboard, support_keyboard, ticket_keyboard

router = Router(name="support")


class SupportStates(StatesGroup):
    waiting_ticket_subject = State()
    waiting_ticket_body = State()
    waiting_ticket_reply = State()


async def current_user(session: AsyncSession, telegram_id: int) -> User | None:
    return await session.scalar(select(User).where(User.telegram_id == telegram_id))


@router.message(Command("support"))
async def support_command(message: Message) -> None:
    await message.answer(
        "<b>🎫 Support Center</b>\n\nCreate a ticket, continue a threaded conversation, or review earlier requests.",
        reply_markup=support_keyboard(),
    )


@router.callback_query(F.data == "support:menu")
async def support_menu(callback: CallbackQuery) -> None:
    await callback.message.edit_text(
        "<b>🎫 Support Center</b>\n\nCreate a ticket, continue a threaded conversation, or review earlier requests.",
        reply_markup=support_keyboard(),
    )
    await callback.answer()


@router.callback_query(F.data == "support:create")
async def support_create(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(SupportStates.waiting_ticket_subject)
    await callback.message.edit_text(
        "<b>📝 Create Ticket</b>\n\nSend a short subject for your issue. Example: Payment pending, Access link expired, Invoice needed.",
        reply_markup=support_keyboard(),
    )
    await callback.answer()


@router.message(SupportStates.waiting_ticket_subject)
async def support_subject(message: Message, state: FSMContext) -> None:
    subject = (message.text or "").strip()
    if len(subject) < 3:
        await message.answer("Please send a slightly clearer subject.", reply_markup=support_keyboard())
        return
    await state.update_data(subject=subject)
    await state.set_state(SupportStates.waiting_ticket_body)
    await message.answer("Now send the full message. You can include payment ID, plan name, or access issue details.", reply_markup=support_keyboard())


@router.message(SupportStates.waiting_ticket_body)
async def support_body(message: Message, session: AsyncSession, state: FSMContext) -> None:
    user = await current_user(session, message.from_user.id)
    if not user:
        await message.answer("Please press /start first.", reply_markup=main_menu_keyboard())
        await state.clear()
        return
    data = await state.get_data()
    body = message.caption or message.text or "Attachment only"
    attachment_path = None
    telegram_file_id = None
    if message.photo or message.document:
        file_obj = message.photo[-1] if message.photo else message.document
        suffix = ".jpg" if message.photo else ""
        attachment_path = support_attachment_path(str(user.id), file_obj.file_unique_id, suffix)
        await message.bot.download(file_obj, destination=attachment_path)
        telegram_file_id = file_obj.file_id
    ticket = await create_ticket(session, user, data["subject"], body, attachment_path, telegram_file_id)
    await state.clear()
    await message.answer(
        f"<b>Ticket created</b>\n\nID: <code>{ticket.id}</code>\nStatus: {ticket.status.value}",
        reply_markup=ticket_keyboard(ticket),
    )


@router.message(Command("tickets"))
async def tickets_command(message: Message, session: AsyncSession) -> None:
    user = await current_user(session, message.from_user.id)
    if not user:
        await message.answer("Please press /start first.", reply_markup=main_menu_keyboard())
        return
    tickets = await user_tickets(session, user)
    if not tickets:
        await message.answer("<b>📂 My Tickets</b>\n\nNo tickets yet.", reply_markup=support_keyboard())
        return
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    keyboard_rows = [[InlineKeyboardButton(text=f"{ticket.subject[:28]} · {ticket.status.value}", callback_data=f"support:view:{ticket.id}")] for ticket in tickets]
    keyboard_rows.append([InlineKeyboardButton(text="⬅ Back", callback_data="support:menu"), InlineKeyboardButton(text="🏠 Main Menu", callback_data="menu:main")])
    await message.answer("<b>📂 My Tickets</b>", reply_markup=InlineKeyboardMarkup(inline_keyboard=keyboard_rows))


@router.callback_query(F.data == "support:tickets")
async def support_tickets(callback: CallbackQuery, session: AsyncSession) -> None:
    user = await current_user(session, callback.from_user.id)
    if not user:
        await callback.message.edit_text("Please press /start first.", reply_markup=main_menu_keyboard())
        await callback.answer()
        return
    tickets = await user_tickets(session, user)
    if not tickets:
        await callback.message.edit_text("<b>📂 My Tickets</b>\n\nNo tickets yet.", reply_markup=support_keyboard())
        await callback.answer()
        return
    lines = ["<b>📂 My Tickets</b>"]
    rows = []
    for ticket in tickets:
        lines.append(f"\n<b>{ticket.subject}</b>\n{ticket.status.value} · <code>{ticket.id}</code>")
        rows.append([{"text": f"{ticket.subject[:28]} · {ticket.status.value}", "callback_data": f"support:view:{ticket.id}"}])
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    keyboard_rows = [[InlineKeyboardButton(text=row[0]["text"], callback_data=row[0]["callback_data"])] for row in rows]
    keyboard_rows.append([InlineKeyboardButton(text="⬅ Back", callback_data="support:menu"), InlineKeyboardButton(text="🏠 Main Menu", callback_data="menu:main")])
    await callback.message.edit_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(inline_keyboard=keyboard_rows))
    await callback.answer()


@router.callback_query(F.data.startswith("support:view:"))
async def support_view(callback: CallbackQuery, session: AsyncSession) -> None:
    user = await current_user(session, callback.from_user.id)
    if not user:
        await callback.answer("Please start first.", show_alert=True)
        return
    ticket_id = callback.data.split(":", 2)[2]
    ticket = await get_ticket_for_user(session, ticket_id, user)
    if not ticket:
        await callback.answer("Ticket not found.", show_alert=True)
        return
    messages = sorted(ticket.messages, key=lambda item: item.created_at)[-6:]
    lines = [f"<b>{ticket.subject}</b>\nStatus: {ticket.status.value}\n"]
    for msg in messages:
        label = "You" if msg.kind.value == "user" else "Admin" if msg.kind.value == "admin" else "System"
        lines.append(f"\n<b>{label}</b>: {msg.body[:700]}")
    await callback.message.edit_text("\n".join(lines), reply_markup=ticket_keyboard(ticket))
    await callback.answer()


@router.callback_query(F.data.startswith("support:reply:"))
async def support_reply_start(callback: CallbackQuery, state: FSMContext) -> None:
    ticket_id = callback.data.split(":", 2)[2]
    await state.set_state(SupportStates.waiting_ticket_reply)
    await state.update_data(ticket_id=ticket_id)
    await callback.message.edit_text("Send your reply. Attachments are allowed.", reply_markup=ticket_keyboard(SupportTicket(id=UUID(ticket_id), subject="Ticket")))
    await callback.answer()


@router.message(SupportStates.waiting_ticket_reply)
async def support_reply_message(message: Message, session: AsyncSession, state: FSMContext) -> None:
    user = await current_user(session, message.from_user.id)
    data = await state.get_data()
    if not user:
        await message.answer("Please press /start first.", reply_markup=main_menu_keyboard())
        await state.clear()
        return
    ticket = await get_ticket_for_user(session, data["ticket_id"], user)
    if not ticket:
        await message.answer("Ticket not found.", reply_markup=support_keyboard())
        await state.clear()
        return
    body = message.caption or message.text or "Attachment only"
    attachment_path = None
    telegram_file_id = None
    if message.photo or message.document:
        file_obj = message.photo[-1] if message.photo else message.document
        suffix = ".jpg" if message.photo else ""
        attachment_path = support_attachment_path(str(ticket.id), file_obj.file_unique_id, suffix)
        await message.bot.download(file_obj, destination=attachment_path)
        telegram_file_id = file_obj.file_id
    await add_user_reply(session, ticket, user, body, attachment_path, telegram_file_id)
    await state.clear()
    await message.answer("Reply added. Support will follow up here.", reply_markup=ticket_keyboard(ticket))


@router.callback_query(F.data.startswith("support:resolve:"))
async def support_resolve(callback: CallbackQuery, session: AsyncSession) -> None:
    user = await current_user(session, callback.from_user.id)
    if not user:
        await callback.answer("Please start first.", show_alert=True)
        return
    ticket_id = callback.data.split(":", 2)[2]
    ticket = await get_ticket_for_user(session, ticket_id, user)
    if not ticket:
        await callback.answer("Ticket not found.", show_alert=True)
        return
    ticket.status = TicketStatus.RESOLVED
    await session.commit()
    await callback.message.edit_text("Ticket marked resolved.", reply_markup=support_keyboard())
    await callback.answer()
