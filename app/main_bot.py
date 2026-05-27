import asyncio

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.redis import RedisStorage
from redis.asyncio import Redis

from app.configs.settings import get_settings
from app.database.session import async_session_factory
from app.handlers import admin, demos, payments, start, support
from app.middlewares.database import DatabaseMiddleware
from app.middlewares.rate_limit import RateLimitMiddleware
from app.services.seed import seed_defaults
from app.utils.logging import configure_logging, logger


async def main() -> None:
    configure_logging()
    settings = get_settings()
    redis = Redis.from_url(str(settings.redis_url), decode_responses=True)
    bot = Bot(settings.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher(storage=RedisStorage(redis=redis))

    dp.update.middleware(DatabaseMiddleware(async_session_factory))
    dp.message.middleware(RateLimitMiddleware(redis))
    dp.callback_query.middleware(RateLimitMiddleware(redis))

    dp.include_router(start.router)
    dp.include_router(demos.router)
    dp.include_router(support.router)
    dp.include_router(payments.router)
    dp.include_router(admin.router)

    async with async_session_factory() as session:
        await seed_defaults(session)

    await logger.ainfo("bot_started", environment=settings.environment)
    await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())


if __name__ == "__main__":
    asyncio.run(main())
