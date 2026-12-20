"""
وسيط معالجة الأخطاء المركزي:
- يتجاهل أخطاء 'message is not modified' الناتجة عن الضغط المتكرر على الأزرار.
- يتعامل بلطف مع TelegramRetryAfter دون إغراق المطور أو إيقاف البوت.
- يُشعر المطور بالأخطاء الحرجة مع تقييد التكرار.
"""

from __future__ import annotations

import logging
import time
from typing import Any, Awaitable, Callable, Dict, List

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject

from utils.validators import escape_html


logger = logging.getLogger(__name__)


class ErrorHandlerMiddleware(BaseMiddleware):
    def __init__(self, developer_ids: List[int], alert_cooldown_sec: int = 120) -> None:
        self.developer_ids = developer_ids
        self.alert_cooldown_sec = alert_cooldown_sec
        self._last_alert_at: Dict[str, float] = {}

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        try:
            return await handler(event, data)
        except Exception as exc:
            err_str = str(exc)

            err_lower = err_str.lower()

            # تجاهل الخطأ غير الضار الناتج عن الضغط المتكرر على نفس الزر
            if "message is not modified" in err_lower:
                if isinstance(event, CallbackQuery):
                    try:
                        await event.answer()
                    except Exception:
                        pass
                return None

            # تجاهل خطأ انتهاء مهلة الإشعار العلوي للزر (يحدث عند الضغط أثناء إعادة تشغيل البوت أو بطء الشبكة)
            if "query is too old" in err_lower or "query id is invalid" in err_lower:
                logger.debug("تجاهل انتهاء مهلة استجابة callback_query: %s", err_str)
                return None

            retry_after = getattr(exc, "retry_after", None)
            if retry_after is not None:
                logger.warning("تجاوز حد التكرار في Telegram (Retry after %ss): %s", retry_after, err_str)
                try:
                    if isinstance(event, CallbackQuery):
                        await event.answer(
                            f"⏳ ضغط مؤقت على Telegram، يرجى المحاولة بعد {retry_after} ثانية.",
                            show_alert=True,
                        )
                except Exception:
                    pass
                return None

            err_key = f"{type(exc).__name__}:{err_str[:80]}"
            logger.exception("خطأ غير متوقع أثناء معالجة التحديث: %s", exc)

            try:
                if isinstance(event, CallbackQuery):
                    await event.answer("حدث خطأ غير متوقع، يرجى المحاولة مجدداً.", show_alert=True)
                elif isinstance(event, Message):
                    await event.answer("⚠️ حدث خطأ غير متوقع أثناء تنفيذ العملية. يرجى المحاولة مرة أخرى.")
            except Exception:
                pass

            bot = data.get("bot")
            now = time.monotonic()
            last = self._last_alert_at.get(err_key, 0.0)
            if bot and self.developer_ids and (now - last) >= self.alert_cooldown_sec:
                self._last_alert_at[err_key] = now
                alert_text = (
                    "⚠️ <b>تنبيه خطأ في البوت</b>\n"
                    f"<b>النوع:</b> <code>{escape_html(type(exc).__name__)}</code>\n"
                    f"<b>التفاصيل:</b> <code>{escape_html(err_str[:300])}</code>"
                )
                for dev_id in self.developer_ids:
                    try:
                        await bot.send_message(dev_id, alert_text, parse_mode="HTML")
                    except Exception:
                        pass
            return None
