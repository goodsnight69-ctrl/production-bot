from aiogram import Bot
from aiogram.types import FSInputFile

from app.configs.settings import get_settings
from app.database.models import Payment, RiskLevel, User
from app.utils.formatting import rupees


def _topic_for_category(category_slug: str) -> int | None:
    settings = get_settings()
    mapping = {
        "noir": settings.topic_noir_logs,
        "sinwave": settings.topic_sinwave_logs,
        "gareeb": settings.topic_gareeb_logs,
    }
    return mapping.get(category_slug)


async def log_payment_to_topic(bot: Bot, payment: Payment, user: User, event: str) -> None:
    settings = get_settings()
    if not settings.topic_group_id:
        return
    topic_id = settings.topic_flagged_payments if payment.risk_level in {RiskLevel.HIGH, RiskLevel.CRITICAL} else _topic_for_category(payment.category_slug)
    if not topic_id:
        topic_id = settings.topic_system_logs
    if not topic_id:
        return
    text = (
        f"<b>{event}</b>\n"
        f"User: @{user.username or 'unknown'} ({user.telegram_id})\n"
        f"Category: {payment.category_slug}\n"
        f"Amount: {rupees(payment.amount_paise)}\n"
        f"Status: {payment.status.value}\n"
        f"Risk: {payment.risk_level.value}\n"
        f"Fraud score: {payment.fraud_score}/100\n"
        f"AI confidence: {float(payment.ai_confidence or 0):.2%}\n"
        f"Reference: {payment.reference_id or 'not detected'}"
    )
    await bot.send_message(settings.topic_group_id, text, message_thread_id=topic_id)
    if payment.screenshot_path:
        await bot.send_document(settings.topic_group_id, FSInputFile(payment.screenshot_path), message_thread_id=topic_id, caption="Payment screenshot")


async def log_system(bot: Bot, message: str) -> None:
    settings = get_settings()
    if settings.topic_group_id and settings.topic_system_logs:
        await bot.send_message(settings.topic_group_id, message, message_thread_id=settings.topic_system_logs)

