import asyncio

from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.configs.settings import get_settings
from app.database.models import AggregationPeriod
from app.database.session import async_session_factory
from app.services.analytics import aggregate_period
from app.tasks.backup import create_backup_marker
from app.tasks.broadcasts import send_due_broadcasts
from app.tasks.expiry import mark_grace_period_subscriptions, remove_expired_subscriptions, send_renewal_reminders
from app.tasks.reports import send_daily_report
from app.utils.logging import configure_logging, logger


async def with_session(task, bot: Bot) -> None:
    async with async_session_factory() as session:
        await task(session, bot)


async def aggregate_all_periods() -> None:
    async with async_session_factory() as session:
        for period in AggregationPeriod:
            await aggregate_period(session, period)


async def main() -> None:
    configure_logging()
    settings = get_settings()
    bot = Bot(settings.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    scheduler = AsyncIOScheduler(timezone="UTC")
    scheduler.add_job(with_session, "cron", hour=3, minute=0, args=[send_renewal_reminders, bot], id="renewal_reminders")
    scheduler.add_job(with_session, "cron", hour=3, minute=10, args=[mark_grace_period_subscriptions, bot], id="grace_period")
    scheduler.add_job(with_session, "cron", hour=3, minute=15, args=[remove_expired_subscriptions, bot], id="expiry_cleanup")
    scheduler.add_job(with_session, "cron", hour=4, minute=0, args=[send_daily_report, bot], id="daily_report")
    scheduler.add_job(aggregate_all_periods, "interval", minutes=30, id="analytics_aggregation")
    scheduler.add_job(with_session, "interval", minutes=5, args=[send_due_broadcasts, bot], id="broadcast_sender")
    scheduler.add_job(create_backup_marker, "cron", hour=4, minute=30, args=[bot], id="backup_marker")
    scheduler.start()
    await logger.ainfo("worker_started")
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main())
