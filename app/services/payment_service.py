from datetime import datetime
from pathlib import Path

from aiogram import Bot
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.configs.settings import get_settings
from app.database.models import Category, FlaggedPayment, Payment, PaymentStatus, Plan, RiskLevel, User
from app.fraud_detection.analyzer import analyze_payment_screenshot
from app.ocr.extractor import extract_payment_text
from app.services.analytics import track_event
from app.services.topic_logger import log_payment_to_topic


async def create_payment(
    session: AsyncSession,
    user: User,
    plan: Plan | None,
    category: Category,
    amount_paise: int,
    *,
    original_amount_paise: int | None = None,
    coupon_id: int | None = None,
    coupon_code: str | None = None,
    discount_paise: int = 0,
) -> Payment:
    settings = get_settings()
    payment = Payment(
        user_id=user.id,
        plan_id=plan.id if plan else None,
        category_id=category.id,
        category_slug=category.slug,
        amount_paise=amount_paise,
        original_amount_paise=original_amount_paise or amount_paise,
        coupon_id=coupon_id,
        coupon_code=coupon_code,
        discount_paise=discount_paise,
        upi_id_expected=settings.upi_id,
        status=PaymentStatus.PENDING,
    )
    session.add(payment)
    await track_event(session, "payment_created", category_slug=category.slug, user_id=user.id, amount_paise=amount_paise)
    await session.commit()
    await session.refresh(payment)
    return payment


async def verify_payment_screenshot(session: AsyncSession, bot: Bot, payment: Payment, screenshot_path: str) -> Payment:
    settings = get_settings()
    payment.status = PaymentStatus.UNDER_REVIEW
    payment.screenshot_path = screenshot_path
    payment.original_image_path = screenshot_path
    payment.screenshot_uploaded_at = datetime.utcnow()
    await session.flush()

    ocr = extract_payment_text(screenshot_path)
    report = await analyze_payment_screenshot(session, screenshot_path, payment.amount_paise, settings.upi_id, ocr)

    payment.image_hash = report.image_hash
    payment.reference_id = ocr.reference_id
    payment.ocr_text = ocr.text[:10000]
    payment.extracted_data = {
        "text": ocr.text[:4000],
        "amount_paise": ocr.amount_paise,
        "upi_id": ocr.upi_id,
        "date_text": ocr.date_text,
        "time_text": ocr.time_text,
    }
    payment.verification_report = {"reasons": report.reasons, "metadata": report.metadata}
    payment.ai_confidence = report.confidence
    payment.risk_level = report.risk_level
    payment.fraud_score = int(round((1 - report.confidence) * 100))

    if report.risk_level == RiskLevel.LOW and report.confidence >= 0.82:
        payment.status = PaymentStatus.APPROVED_PENDING_DELIVERY
        payment.reviewed_at = datetime.utcnow()
        await session.flush()
        await track_event(session, "payment_approved_pending_delivery", category_slug=payment.category_slug, user_id=payment.user_id, amount_paise=payment.amount_paise)
    elif report.risk_level in {RiskLevel.HIGH, RiskLevel.CRITICAL}:
        payment.status = PaymentStatus.UNDER_REVIEW
        session.add(FlaggedPayment(payment_id=payment.id, reasons=report.reasons, risk_level=report.risk_level))
        await track_event(session, "payment_flagged", category_slug=payment.category_slug, user_id=payment.user_id, amount_paise=payment.amount_paise, payload={"reasons": report.reasons})
    else:
        payment.status = PaymentStatus.UNDER_REVIEW
        session.add(FlaggedPayment(payment_id=payment.id, reasons=report.reasons, risk_level=report.risk_level))

    await session.commit()
    await session.refresh(payment)
    user = await session.get(User, payment.user_id)
    if user:
        await log_payment_to_topic(bot, payment, user, "Payment verification result")
    return payment


async def latest_open_payment(session: AsyncSession, user_id: int) -> Payment | None:
    return await session.scalar(
        select(Payment)
        .where(Payment.user_id == user_id, Payment.status.in_([PaymentStatus.PENDING, PaymentStatus.UNDER_REVIEW]))
        .order_by(Payment.created_at.desc())
        .limit(1)
    )


def screenshot_target_path(payment_id: str, telegram_file_unique_id: str) -> str:
    settings = get_settings()
    directory = Path(settings.screenshot_storage_dir)
    directory.mkdir(parents=True, exist_ok=True)
    return str(directory / f"{payment_id}-{telegram_file_unique_id}.jpg")
