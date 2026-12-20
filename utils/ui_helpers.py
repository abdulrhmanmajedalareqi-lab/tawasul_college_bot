"""
أدوات مساعدة لتنظيف المحادثة وتبديل الأزرار بسلاسة دون إرسال رسائل إضافية غير ضرورية،
مع إبقاء سطر تأكيد مختصر مربوط برسالة المستخدم يوضح الجهة المستلمة وإزالة أزراره فقط لاحقاً.
"""

from __future__ import annotations

from typing import Any, Optional

from aiogram import Bot
from aiogram.fsm.context import FSMContext

from utils.time_utils import utc_now_iso


async def _db_get_setting(db: object, key: str) -> Optional[str]:
    row = await db.fetchone("SELECT value FROM bot_settings WHERE key = ?", (key,))
    if row and row.get("value") is not None:
        return str(row["value"])
    return None


async def _db_set_setting(db: object, key: str, value: str) -> None:
    await db.execute(
        """
        INSERT INTO bot_settings (key, value, updated_at)
        VALUES (?, ?, ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
        """,
        (key, value, utc_now_iso()),
    )


async def _db_delete_setting(db: object, key: str) -> None:
    await db.execute("DELETE FROM bot_settings WHERE key = ?", (key,))


async def safe_delete_message(
    bot: Bot,
    chat_id: Optional[int],
    message_id: Optional[int],
) -> None:
    """حذف رسالة للبوت بأمان مع تجاهل الأخطاء (مثلاً إذا حُذفت مسبقاً أو تجاوزت 48 ساعة)."""
    if not chat_id or not message_id:
        return
    try:
        await bot.delete_message(chat_id=int(chat_id), message_id=int(message_id))
    except Exception:
        pass


async def safe_clear_reply_markup(
    bot: Bot,
    chat_id: Optional[int],
    message_id: Optional[int],
) -> None:
    """إزالة الأزرار الشفافة من رسالة سابقة للبوت دون حذف نصها."""
    if not chat_id or not message_id:
        return
    try:
        await bot.edit_message_reply_markup(
            chat_id=int(chat_id),
            message_id=int(message_id),
            reply_markup=None,
        )
    except Exception:
        pass


async def delete_prompt_from_state(
    bot: Bot,
    state: FSMContext,
    chat_id: int,
) -> None:
    """حذف رسالة الطلب السابقة المحفوظة في حالة FSM (prompt_message_id) إن وُجدت."""
    try:
        data = await state.get_data()
    except Exception:
        return
    prompt_msg_id = data.get("prompt_message_id")
    if prompt_msg_id:
        await safe_delete_message(bot, chat_id, int(prompt_msg_id))
        await state.update_data(prompt_message_id=None)


async def restore_active_reply_button(
    bot: Bot,
    state: FSMContext,
) -> None:
    """إعادة زر الرسالة النشطة للرد من [❌ إلغاء الرد] إلى [↩️ الرد على هذه الرسالة] بأمان."""
    try:
        data = await state.get_data()
    except Exception:
        return

    chat_id = data.get("reply_button_chat_id")
    msg_id = data.get("reply_button_message_id")
    mapping_id = data.get("reply_mapping_id")
    if not (chat_id and msg_id and mapping_id):
        return

    from keyboards.messaging import reply_button_kb

    try:
        await bot.edit_message_reply_markup(
            chat_id=int(chat_id),
            message_id=int(msg_id),
            reply_markup=reply_button_kb(int(mapping_id)),
        )
    except Exception:
        pass
    await state.update_data(
        reply_button_chat_id=None,
        reply_button_message_id=None,
    )


async def track_waiting_message(
    db: object,
    telegram_id: int,
    message_id: Optional[int],
) -> None:
    """حفظ معرّف رسالة الانتظار (بعد إرسال طلب التسجيل أو عند /start أثناء الانتظار) لحذفها عند الاعتماد."""
    if not message_id:
        return
    key = f"wait_msgs:{int(telegram_id)}"
    try:
        raw = await _db_get_setting(db, key)
        ids = [x for x in (raw or "").split(",") if x.strip().isdigit()]
        s_id = str(int(message_id))
        if s_id not in ids:
            ids.append(s_id)
        await _db_set_setting(db, key, ",".join(ids[-10:]))
    except Exception:
        pass


async def clear_waiting_messages(
    bot: Bot,
    db: object,
    telegram_id: int,
) -> None:
    """حذف جميع رسائل الانتظار المحفوظة للمستخدم فور اعتماد أو رفض طلبه."""
    key = f"wait_msgs:{int(telegram_id)}"
    try:
        raw = await _db_get_setting(db, key)
        if not raw:
            return
        for part in raw.split(","):
            if part.strip().isdigit():
                await safe_delete_message(bot, int(telegram_id), int(part.strip()))
        await _db_delete_setting(db, key)
    except Exception:
        pass


async def track_confirm_message(
    db: object,
    telegram_id: int,
    message_id: Optional[int],
) -> None:
    """حفظ معرّف آخر رسالة تأكيد إرسال/رد لإزالة أزرارها تلقائياً عند الإرسال أو الرد التالي."""
    if not message_id:
        return
    try:
        await _db_set_setting(db, f"last_confirm_msg:{int(telegram_id)}", str(int(message_id)))
    except Exception:
        pass


async def get_confirm_message_id(
    db: object,
    telegram_id: int,
) -> Optional[int]:
    try:
        raw = await _db_get_setting(db, f"last_confirm_msg:{int(telegram_id)}")
        if raw and raw.strip().isdigit():
            return int(raw.strip())
    except Exception:
        pass
    return None


async def forget_confirm_message(
    db: object,
    telegram_id: int,
) -> None:
    """إزالة تتبع رسالة التأكيد."""
    try:
        await _db_delete_setting(db, f"last_confirm_msg:{int(telegram_id)}")
    except Exception:
        pass


async def clear_confirm_message(
    bot: Bot,
    db: object,
    telegram_id: int,
    *,
    exclude_message_id: Optional[int] = None,
) -> None:
    """إزالة أزرار آخر رسالة تأكيد إرسال/رد مع إبقاء سطر التأكيد نفسه في سجل المحادثة."""
    msg_id = await get_confirm_message_id(db, telegram_id)
    if msg_id and msg_id != exclude_message_id:
        await safe_clear_reply_markup(bot, int(telegram_id), msg_id)
    await forget_confirm_message(db, telegram_id)


async def show_or_edit_from_callback(
    callback: Any,
    db: object,
    text: str,
    *,
    reply_markup: Any = None,
    parse_mode: Optional[str] = "HTML",
) -> Optional[int]:
    """
    إذا ضغط المستخدم زراً موجوداً أسفل رسالة التأكيد (مثل إرسال رسالة أخرى أو القائمة الرئيسية):
    يُزيل الأزرار من رسالة التأكيد ليبقى سطر المستلم ظاهراً في المحادثة، ويرسل رسالة جديدة للطلب/القائمة.
    أما في التنقل العادي بين القوائم فيعدّل الرسالة في مكانها كالمعتاد.
    """
    msg = getattr(callback, "message", None)
    if not msg:
        return None

    user_id = getattr(getattr(callback, "from_user", None), "id", None)
    last_confirm_id = await get_confirm_message_id(db, int(user_id)) if user_id else None

    if last_confirm_id is not None and int(msg.message_id) == int(last_confirm_id):
        bot = getattr(callback, "bot", None)
        if bot is not None:
            await safe_clear_reply_markup(bot, msg.chat.id, msg.message_id)
        if user_id:
            await forget_confirm_message(db, int(user_id))
        sent = await msg.answer(text, reply_markup=reply_markup, parse_mode=parse_mode)
        return int(sent.message_id)

    await msg.edit_text(text, reply_markup=reply_markup, parse_mode=parse_mode)
    return int(msg.message_id)
