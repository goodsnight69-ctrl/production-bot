import uuid
from datetime import datetime

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import Message
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database.models import Admin, Payment, PaymentStatus
from app.services.access_service import grant_access
from app.services.invoice_service import generate_invoice
from app.services.rbac import DELIVERY_MANAGE, PAYMENTS_APPROVE, PAYMENTS_APPROVE_LARGE, PAYMENTS_REJECT, admin_has_permission
from app.utils.formatting import rupees

router = Router(name="admin")


async def is_admin(session: AsyncSession, telegram_id: int) -> Admin | None:
    return await session.scalar(select(Admin).where(Admin.telegram_id == telegram_id, Admin.is_active.is_(True)))


@router.message(Command("admin"))
async def admin_help(message: Message, session: AsyncSession) -> None:
    admin = await is_admin(session, message.from_user.id)
    if not admin:
        return
    if not await admin_has_permission(session, admin, PAYMENTS_APPROVE):
        await message.answer("You do not have permission to approve payments.")
        return
    await message.answer(
        "Admin commands:\n"
        "/pending - flagged and pending payments\n"
        "/approve <payment_id> - approve payment into delivery queue\n"
        "/deliver <payment_id> - deliver access after approval\n"
        "/reject <payment_id> <reason> - reject payment\n"
        "/shutdown_notice - broadcast maintenance notice"
    )


@router.message(Command("pending"))
async def pending(message: Message, session: AsyncSession) -> None:
    admin = await is_admin(session, message.from_user.id)
    if not admin:
        return
    payments = (
        await session.scalars(
            select(Payment)
            .options(selectinload(Payment.user), selectinload(Payment.plan))
            .where(Payment.status.in_([PaymentStatus.PENDING, PaymentStatus.UNDER_REVIEW, PaymentStatus.APPROVED_PENDING_DELIVERY]))
            .order_by(Payment.created_at.desc())
            .limit(10)
        )
    ).all()
    if not payments:
        await message.answer("No pending payments.")
        return
    lines = ["Pending payments:"]
    for payment in payments:
        lines.append(
            f"{payment.id} | @{payment.user.username or '-'} | {rupees(payment.amount_paise)} | "
            f"{payment.status.value} | confidence {float(payment.ai_confidence or 0):.2%}"
        )
    await message.answer("\n".join(lines))


@router.message(Command("approve"))
async def approve(message: Message, session: AsyncSession) -> None:
    admin = await is_admin(session, message.from_user.id)
    if not admin:
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2:
        await message.answer("Usage: /approve <payment_id>")
        return
    payment = await session.scalar(
        select(Payment)
        .options(selectinload(Payment.user), selectinload(Payment.plan))
        .where(Payment.id == uuid.UUID(parts[1].strip()))
    )
    if not payment:
        await message.answer("Payment not found.")
        return
    if payment.amount_paise >= 500000 and not await admin_has_permission(session, admin, PAYMENTS_APPROVE_LARGE):
        await message.answer("Large payment approval requires elevated financial permission.")
        return
    payment.status = PaymentStatus.APPROVED_PENDING_DELIVERY
    payment.reviewed_by_admin_id = admin.id
    payment.reviewed_at = datetime.utcnow()
    payment.approved_by_admin_id = admin.id
    payment.approved_at = datetime.utcnow()
    await session.commit()
    await message.answer(f"Approved {payment.id}. It is now pending delivery.")
    await message.bot.send_message(payment.user.telegram_id, "Payment approved. Your access is queued for admin delivery.")


@router.message(Command("deliver"))
async def deliver(message: Message, session: AsyncSession) -> None:
    admin = await is_admin(session, message.from_user.id)
    if not admin:
        return
    if not await admin_has_permission(session, admin, DELIVERY_MANAGE):
        await message.answer("You do not have permission to deliver access.")
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2:
        await message.answer("Usage: /deliver <payment_id>")
        return
    payment = await session.scalar(
        select(Payment)
        .options(selectinload(Payment.user), selectinload(Payment.plan), selectinload(Payment.category))
        .where(Payment.id == uuid.UUID(parts[1].strip()))
    )
    if not payment:
        await message.answer("Payment not found.")
        return
    if payment.status != PaymentStatus.APPROVED_PENDING_DELIVERY:
        await message.answer("Payment is not pending delivery.")
        return
    subscription, access_code = await grant_access(session, message.bot, payment, payment.user)
    payment.status = PaymentStatus.DELIVERED
    payment.delivered_by_admin_id = admin.id
    payment.delivered_at = datetime.utcnow()
    await generate_invoice(session, payment, payment.user, subscription.expires_at)
    await session.commit()
    await message.answer(f"Delivered {payment.id}.")
    invite = f"\nInvite link: {subscription.invite_link}" if subscription.invite_link else "\nInvite delivery is configured manually for this category."
    await message.bot.send_message(payment.user.telegram_id, f"<b>Access Delivered</b>{invite}\nAccess code: <code>{access_code.code}</code>")


@router.message(Command("reject"))
async def reject(message: Message, session: AsyncSession) -> None:
    admin = await is_admin(session, message.from_user.id)
    if not admin:
        return
    if not await admin_has_permission(session, admin, PAYMENTS_REJECT):
        await message.answer("You do not have permission to reject payments.")
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) < 2:
        await message.answer("Usage: /reject <payment_id> <reason>")
        return
    payment = await session.scalar(select(Payment).options(selectinload(Payment.user)).where(Payment.id == uuid.UUID(parts[1].strip())))
    if not payment:
        await message.answer("Payment not found.")
        return
    payment.status = PaymentStatus.REJECTED
    payment.reviewed_by_admin_id = admin.id
    payment.reviewed_at = datetime.utcnow()
    payment.verification_report = {**payment.verification_report, "manual_rejection": parts[2] if len(parts) > 2 else "No reason"}
    await session.commit()
    await message.answer(f"Rejected {payment.id}.")
    await message.bot.send_message(payment.user.telegram_id, "Payment rejected after review. Please upload a clear valid screenshot or contact support.")
