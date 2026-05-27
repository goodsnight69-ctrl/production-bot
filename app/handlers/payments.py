from pathlib import Path
from uuid import UUID

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, FSInputFile, Message
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.configs.settings import get_settings
from app.database.models import Payment, PaymentStatus, Plan, User
from app.services.categories import get_category
from app.services.coupons import redeem_coupon, validate_coupon
from app.services.payment_service import create_payment, latest_open_payment, screenshot_target_path, verify_payment_screenshot
from app.utils.formatting import rupees
from app.utils.telegram import main_menu_keyboard, payment_keyboard, payment_submitted_keyboard, plan_keyboard

router = Router(name="payments")


class PaymentStates(StatesGroup):
    waiting_custom_days = State()
    waiting_coupon_code = State()


def payment_screen_text(payment: Payment) -> str:
    discount = ""
    if payment.discount_paise:
        discount = f"\nDiscount: <b>-{rupees(payment.discount_paise)}</b>\nOriginal: <s>{rupees(payment.original_amount_paise or payment.amount_paise)}</s>"
    return (
        "<b>Payment Ready</b>\n\n"
        f"Amount due: <b>{rupees(payment.amount_paise)}</b>{discount}\n"
        f"Payment ID: <code>{payment.id}</code>\n\n"
        "Open the QR only when you are ready to pay. After payment, upload the screenshot from this screen."
    )


@router.callback_query(F.data.startswith("buy:"))
async def buy_plan(callback: CallbackQuery, session: AsyncSession, state: FSMContext) -> None:
    _, category_raw, plan_code = callback.data.split(":", 2)
    category = await get_category(session, category_raw)
    user = await session.scalar(select(User).where(User.telegram_id == callback.from_user.id))
    if user is None:
        await callback.answer("Please start the bot again.", show_alert=True)
        return

    plan = await session.scalar(
        select(Plan).where(Plan.category_id == category.id, Plan.code == plan_code, Plan.is_active.is_(True), Plan.deleted_at.is_(None))
    )
    if plan is None:
        await callback.answer("Plan unavailable.", show_alert=True)
        return

    if plan.code == "noir_custom":
        await state.set_state(PaymentStates.waiting_custom_days)
        await state.update_data(category_slug=category.slug, category_id=category.id, plan_id=plan.id)
        await callback.message.answer(
            "Enter the number of access days. Minimum 7 days. Noir custom access is calculated at ₹45/day.",
            reply_markup=main_menu_keyboard(),
        )
        await callback.answer()
        return

    data = await state.get_data()
    quote = None
    amount_paise = plan.amount_paise
    if data.get("coupon_plan_id") == plan.id and data.get("coupon_code"):
        try:
            quote = await validate_coupon(session, data["coupon_code"], user, plan, plan.amount_paise)
            amount_paise = quote.final_amount_paise
        except ValueError as exc:
            await callback.answer(str(exc), show_alert=True)
            await state.update_data(coupon_code=None, coupon_plan_id=None)

    payment = await create_payment(
        session,
        user,
        plan,
        category,
        amount_paise,
        original_amount_paise=quote.original_amount_paise if quote else plan.amount_paise,
        coupon_id=quote.coupon.id if quote else None,
        coupon_code=quote.coupon.code if quote else None,
        discount_paise=quote.discount_paise if quote else 0,
    )
    if quote:
        await redeem_coupon(session, quote, user, plan, payment.id)
        await session.commit()
        await state.update_data(coupon_code=None, coupon_plan_id=None)
    await callback.message.edit_text(payment_screen_text(payment), reply_markup=payment_keyboard(str(payment.id), payment.category_slug))
    await callback.answer()


@router.callback_query(F.data.startswith("plan:"))
async def plan_detail(callback: CallbackQuery, session: AsyncSession) -> None:
    _, category_raw, plan_code = callback.data.split(":", 2)
    category = await get_category(session, category_raw)
    plan = await session.scalar(
        select(Plan).where(Plan.category_id == category.id, Plan.code == plan_code, Plan.is_active.is_(True), Plan.deleted_at.is_(None))
    )
    if not plan:
        await callback.answer("Plan unavailable.", show_alert=True)
        return
    duration = "Lifetime" if plan.duration_days is None else f"{plan.duration_days} days"
    features = "\n".join(f"• {item}" for item in plan.features.get("items", []))
    text = (
        f"<b>{plan.name}</b>\n\n"
        f"Price: <b>{rupees(plan.amount_paise)}</b>\n"
        f"Duration: <b>{duration}</b>\n"
        f"Discount: <b>{plan.discount_percent}%</b>\n\n"
        f"{features or 'Premium private access included.'}"
    )
    await callback.message.edit_text(text, reply_markup=plan_keyboard(category, plan))
    await callback.answer()


@router.callback_query(F.data.startswith("qr:"))
async def show_qr_for_plan(callback: CallbackQuery, session: AsyncSession) -> None:
    await callback.answer("Confirm the purchase first, then open the QR from the payment screen.", show_alert=True)


@router.callback_query(F.data.startswith("coupon:"))
async def apply_coupon(callback: CallbackQuery, session: AsyncSession, state: FSMContext) -> None:
    _, category_raw, plan_code = callback.data.split(":", 2)
    category = await get_category(session, category_raw)
    plan = await session.scalar(
        select(Plan).where(Plan.category_id == category.id, Plan.code == plan_code, Plan.is_active.is_(True), Plan.deleted_at.is_(None))
    )
    if not plan:
        await callback.answer("Plan unavailable.", show_alert=True)
        return
    await state.set_state(PaymentStates.waiting_coupon_code)
    await state.update_data(category_slug=category.slug, plan_code=plan.code, plan_id=plan.id)
    await callback.message.edit_text(
        f"<b>Apply Coupon</b>\n\nSend the coupon code for <b>{plan.name}</b>. I will validate category, plan, expiry, usage limit, and minimum amount instantly.",
        reply_markup=plan_keyboard(category, plan),
    )
    await callback.answer()


@router.message(PaymentStates.waiting_coupon_code)
async def receive_coupon_code(message: Message, session: AsyncSession, state: FSMContext) -> None:
    data = await state.get_data()
    user = await session.scalar(select(User).where(User.telegram_id == message.from_user.id))
    plan = await session.scalar(select(Plan).where(Plan.id == data.get("plan_id"), Plan.is_active.is_(True), Plan.deleted_at.is_(None)))
    if not user or not plan:
        await state.clear()
        await message.answer("Coupon context expired. Choose the plan again.", reply_markup=main_menu_keyboard())
        return
    category = await get_category(session, data["category_slug"])
    try:
        quote = await validate_coupon(session, (message.text or "").strip(), user, plan, plan.amount_paise)
    except ValueError as exc:
        await message.answer(f"{exc}\n\nSend another code or go back to the plan.", reply_markup=plan_keyboard(category, plan))
        return
    await state.update_data(coupon_code=quote.coupon.code, coupon_plan_id=plan.id)
    await state.set_state(None)
    await message.answer(
        "<b>Coupon Applied</b>\n\n"
        f"{quote.message}\n"
        f"Original: <s>{rupees(quote.original_amount_paise)}</s>\n"
        f"Now: <b>{rupees(quote.final_amount_paise)}</b>",
        reply_markup=plan_keyboard(category, plan),
    )


@router.message(PaymentStates.waiting_custom_days)
async def custom_days(message: Message, session: AsyncSession, state: FSMContext) -> None:
    try:
        days = int(message.text.strip())
    except (TypeError, ValueError):
        await message.answer("Send a valid number of days, for example: 21", reply_markup=main_menu_keyboard())
        return
    if days < 7 or days > 365:
        await message.answer("Choose between 7 and 365 days.", reply_markup=main_menu_keyboard())
        return

    data = await state.get_data()
    user = await session.scalar(select(User).where(User.telegram_id == message.from_user.id))
    if user is None:
        await message.answer("Please start the bot again.", reply_markup=main_menu_keyboard())
        await state.clear()
        return
    amount_paise = days * 4500
    plan = await session.get(Plan, data["plan_id"])
    category = await get_category(session, data["category_slug"])
    payment = await create_payment(session, user, plan, category, amount_paise)
    payment.extracted_data = {"custom_days": days}
    await session.commit()
    await state.clear()
    await message.answer(payment_screen_text(payment), reply_markup=payment_keyboard(str(payment.id), payment.category_slug))


async def send_payment_instructions(message: Message, payment: Payment) -> None:
    settings = get_settings()
    text = (
        "<b>Payment Instructions</b>\n\n"
        f"Amount: <b>{rupees(payment.amount_paise)}</b>\n"
        f"UPI ID: <code>{settings.upi_id}</code>\n"
        f"Payment ID: <code>{payment.id}</code>\n\n"
        "Pay using the universal QR/UPI ID, then upload the payment screenshot from the payment screen. "
        "The AI verifier checks amount, UPI ID, reference ID, timestamp, duplicates, and editing signals."
    )
    qr_path = Path(settings.universal_qr_path)
    if qr_path.exists():
        await message.answer_photo(FSInputFile(qr_path), caption=text, reply_markup=payment_keyboard(str(payment.id), payment.category_slug))
    else:
        await message.answer(text, reply_markup=payment_keyboard(str(payment.id), payment.category_slug))


@router.callback_query(F.data.startswith("payment_help:"))
async def payment_help(callback: CallbackQuery) -> None:
    payment_id = callback.data.split(":", 1)[1]
    await callback.message.edit_text(
        "<b>📤 Submit Screenshot</b>\n\n"
        "Upload the payment screenshot in this chat as a photo. The verifier will check OCR text, amount, UPI ID, duplicate image hashes, timestamp, and tampering signals.\n\n"
        f"Payment ID: <code>{payment_id}</code>",
        reply_markup=payment_keyboard(payment_id),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("payment_qr:"))
async def payment_qr(callback: CallbackQuery, session: AsyncSession) -> None:
    payment_id = callback.data.split(":", 1)[1]
    payment = await session.scalar(select(Payment).where(Payment.id == UUID(payment_id)))
    if not payment:
        await callback.answer("Payment not found.", show_alert=True)
        return
    await send_payment_instructions(callback.message, payment)
    await callback.answer()


@router.callback_query(F.data.startswith("payment_cancel:"))
async def payment_cancel(callback: CallbackQuery, session: AsyncSession) -> None:
    payment_id = callback.data.split(":", 1)[1]
    payment = await session.scalar(select(Payment).where(Payment.id == UUID(payment_id)))
    if not payment:
        await callback.answer("Payment not found.", show_alert=True)
        return
    if payment.status in {PaymentStatus.PENDING, PaymentStatus.UNDER_REVIEW}:
        payment.status = PaymentStatus.REJECTED
        payment.verification_report = {**payment.verification_report, "cancelled_by_user": True}
        await session.commit()
    await callback.message.edit_text("Payment cancelled. You can choose a plan anytime.", reply_markup=main_menu_keyboard())
    await callback.answer()


@router.message(F.photo | F.document)
async def receive_payment_screenshot(message: Message, session: AsyncSession) -> None:
    user = await session.scalar(select(User).where(User.telegram_id == message.from_user.id))
    if user is None:
        await message.answer("Please start the bot through your category link first.", reply_markup=main_menu_keyboard())
        return

    payment = await latest_open_payment(session, user.id)
    if payment is None:
        await message.answer("No pending payment found. Pick a plan first.", reply_markup=main_menu_keyboard())
        return

    file_obj = message.photo[-1] if message.photo else message.document
    if message.document and not (message.document.mime_type or "").startswith("image/"):
        await message.answer("Please upload an image screenshot, not a document.", reply_markup=main_menu_keyboard())
        return
    settings = get_settings()
    size_mb = (file_obj.file_size or 0) / (1024 * 1024)
    if size_mb > settings.max_screenshot_mb:
        await message.answer(f"Screenshot is too large. Max allowed is {settings.max_screenshot_mb} MB.", reply_markup=main_menu_keyboard())
        return

    target = screenshot_target_path(str(payment.id), file_obj.file_unique_id)
    await message.bot.download(file_obj, destination=target)
    await message.answer("Screenshot received. Running AI payment verification now.", reply_markup=payment_submitted_keyboard())

    payment = await session.scalar(
        select(Payment)
        .options(selectinload(Payment.user), selectinload(Payment.plan))
        .where(Payment.id == payment.id)
    )
    verified = await verify_payment_screenshot(session, message.bot, payment, target)
    if verified.status == PaymentStatus.APPROVED_PENDING_DELIVERY:
        await message.answer(
            "Payment verified successfully. Access is now in the delivery queue, and an admin will deliver your private invite shortly.",
            reply_markup=payment_submitted_keyboard(),
        )
    elif verified.status == PaymentStatus.UNDER_REVIEW:
        await message.answer("Payment is under manual review. An admin will approve, reject, or deliver after verification.", reply_markup=payment_submitted_keyboard())
    else:
        await message.answer("Payment could not be verified. Please contact support.", reply_markup=payment_submitted_keyboard())


@router.callback_query(F.data.startswith("payment_status:"))
async def payment_status(callback: CallbackQuery, session: AsyncSession) -> None:
    payment_id = callback.data.split(":", 1)[1]
    payment = await session.scalar(select(Payment).where(Payment.id == UUID(payment_id)))
    if not payment:
        await callback.answer("Payment not found.", show_alert=True)
        return
    await callback.answer(f"Current status: {payment.status.value}", show_alert=True)
