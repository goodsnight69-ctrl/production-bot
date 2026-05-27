from datetime import datetime, timedelta

from aiogram import Bot
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.configs.settings import get_settings
from app.database.models import AnalyticsEvent, Payment, PaymentStatus
from app.utils.formatting import rupees


async def send_daily_report(session: AsyncSession, bot: Bot) -> None:
    settings = get_settings()
    if not settings.topic_group_id or not settings.topic_system_logs:
        return
    since = datetime.utcnow() - timedelta(days=1)
    approved_statuses = [PaymentStatus.APPROVED_PENDING_DELIVERY, PaymentStatus.DELIVERED]
    revenue = await session.scalar(
        select(func.coalesce(func.sum(Payment.amount_paise), 0)).where(Payment.status.in_(approved_statuses), Payment.created_at >= since)
    )
    flagged = await session.scalar(select(func.count()).select_from(Payment).where(Payment.status == PaymentStatus.UNDER_REVIEW, Payment.fraud_score >= 30, Payment.created_at >= since))
    demo_clicks = await session.scalar(select(func.count()).select_from(AnalyticsEvent).where(AnalyticsEvent.event_name == "demo_click", AnalyticsEvent.created_at >= since))
    text = (
        "<b>Daily SaaS Report</b>\n"
        f"Revenue: {rupees(int(revenue or 0))}\n"
        f"Flagged payments: {flagged or 0}\n"
        f"Demo clicks: {demo_clicks or 0}\n"
        "Heatmaps and retention cohorts are available in exported analytics tables."
    )
    await bot.send_message(settings.topic_group_id, text, message_thread_id=settings.topic_system_logs)
