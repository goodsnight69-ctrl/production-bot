from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject
from redis.asyncio import Redis


class RateLimitMiddleware(BaseMiddleware):
    def __init__(self, redis: Redis, limit: int = 18, window_seconds: int = 60):
        self.redis = redis
        self.limit = limit
        self.window_seconds = window_seconds

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user_id = None
        if isinstance(event, Message) and event.from_user:
            user_id = event.from_user.id
        elif isinstance(event, CallbackQuery) and event.from_user:
            user_id = event.from_user.id

        if user_id is None:
            return await handler(event, data)

        key = f"rate:{user_id}"
        current = await self.redis.incr(key)
        if current == 1:
            await self.redis.expire(key, self.window_seconds)
        if current > self.limit:
            if isinstance(event, Message):
                await event.answer("Too many actions. Please wait a minute and try again.")
            elif isinstance(event, CallbackQuery):
                await event.answer("Slow down for a moment.", show_alert=True)
            return None
        return await handler(event, data)

