"""
مساعد استدعاء Telegram Bot API بأمان مع معالجة تلقائية لحدود التكرار (Flood Control / RetryAfter).
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Awaitable, Callable, TypeVar


logger = logging.getLogger(__name__)
T = TypeVar("T")


async def tg_call(
    coro_factory: Callable[[], Awaitable[T]],
    *,
    max_retries: int = 5,
    extra_delay: float = 1.0,
) -> T:
    """
    ينفّذ استدعاء Telegram API مع إعادة محاولة تلقائية عند ظهور TelegramRetryAfter (Flood Control).
    """
    for attempt in range(1, max_retries + 1):
        try:
            return await coro_factory()
        except Exception as exc:
            retry_after = getattr(exc, "retry_after", None)
            if retry_after is not None and attempt < max_retries:
                wait_seconds = float(retry_after) + extra_delay
                logger.warning(
                    "حد التكرار في Telegram (Flood Control): الانتظار %.1f ثانية ثم إعادة المحاولة (%d/%d)...",
                    wait_seconds,
                    attempt,
                    max_retries,
                )
                await asyncio.sleep(wait_seconds)
                continue
            raise
    raise RuntimeError("تجاوز الحد الأقصى لمحاولات إعادة الإرسال لـ Telegram.")
