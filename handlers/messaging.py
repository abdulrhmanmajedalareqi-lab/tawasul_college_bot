"""
معالج استلام محتوى الرسالة (نص / وسائط / ألبومات) وإرسالها عبر MessageService
دون عرض رقم المراسلة للمستخدم، مع ربط سطر التأكيد برسالة المستخدم وذكر الجهة المستلمة.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from database.db import Database
from handlers.states import MessagingStates
from keyboards.main import main_menu_kb
from keyboards.messaging import after_send_kb, reply_button_kb
from services.message_service import MessageService
from utils.ui_helpers import clear_confirm_message, delete_prompt_from_state, track_confirm_message
from utils.validators import escape_html


router = Router(name="messaging")


@router.message(MessagingStates.waiting_message, F.chat.type == "private")
async def handle_outgoing_message(
    message: Message,
    state: FSMContext,
    bot: Bot,
    db: Database,
    db_user: Dict[str, Any],
    is_approved: bool,
    is_developer: bool,
    messaging: MessageService,
    album: Optional[List[Message]] = None,
) -> None:
    if not (is_approved or is_developer):
        await state.clear()
        await message.answer("⚠️ حسابك غير معتمد لإرسال الرسائل.")
        return

    data = await state.get_data()
    await delete_prompt_from_state(bot, state, message.chat.id)
    if message.from_user:
        await clear_confirm_message(bot, db, message.from_user.id)
    recipient_user_ids = data.get("recipient_user_ids") or []
    if not recipient_user_ids:
        await state.clear()
        await message.answer("⚠️ انتهت جلسة الإرسال. يرجى اختيار الجهة مجدداً من القائمة الرئيسية.")
        return

    target_label = str(data.get("target_label", "جهة غير محددة"))
    result = await messaging.send_new_message(
        bot=bot,
        sender_user=db_user,
        target_type=str(data.get("target_type", "user_role")),
        target_label=target_label,
        recipient_user_ids=[int(uid) for uid in recipient_user_ids],
        source_chat_id=message.chat.id,
        message=message,
        album_messages=album,
        target_ref_id=data.get("target_ref_id"),
        target_org_id=data.get("target_org_id"),
        category=data.get("category"),
        reply_button_factory=reply_button_kb,
    )
    await state.clear()

    if result.self_message_blocked:
        await message.answer(
            "⚠️ لا يمكنك مراسلة نفسك.",
            reply_markup=main_menu_kb(is_developer),
        )
        return

    if result.is_duplicate:
        return

    t_type = str(data.get("target_type", "user_role"))
    t_ref = data.get("target_ref_id")
    if t_type == "user_role" and t_ref is not None:
        again_cb = f"msg:ur:{t_ref}"
    elif t_type == "org_role" and t_ref is not None:
        again_cb = f"msg:or:{t_ref}"
    elif t_type == "broadcast" and data.get("broadcast_scope") == "all_levels":
        again_cb = "dev:broadcast_all"
    elif t_type == "broadcast" and t_ref is not None and data.get("broadcast_dept_id") is not None:
        again_cb = f"msg:all:{t_ref}:{data['broadcast_dept_id']}"
    elif t_type == "bot_admin":
        again_cb = "col:bot_admin"
    else:
        again_cb = "nav:home"

    if t_type == "bot_admin":
        rep_text = (
            f"✅ <b>تم إرسال بلاغك إلى:</b> {escape_html(target_label)}\n"
            "سيتم مراجعة المشكلة والعمل على حلها."
        )
        try:
            sent_rep = await message.answer(
                rep_text,
                reply_markup=after_send_kb(again_cb),
                parse_mode="HTML",
                reply_to_message_id=message.message_id,
            )
        except Exception:
            sent_rep = await message.answer(
                rep_text,
                reply_markup=after_send_kb(again_cb),
                parse_mode="HTML",
            )
        if message.from_user:
            await track_confirm_message(db, message.from_user.id, sent_rep.message_id)
        return

    if result.delivery.total > 1:
        lines = [
            f"✅ <b>تم إرسال الرسالة إلى:</b> {escape_html(target_label)}",
            f"• تم التسليم: <b>{result.delivery.delivered}</b> من أصل <b>{result.delivery.total}</b>",
        ]
    elif result.delivery.delivered > 0:
        lines = [f"✅ <b>تم إرسال الرسالة إلى:</b> {escape_html(target_label)}"]
    else:
        lines = [
            f"⚠️ <b>تعذر تسليم الرسالة إلى:</b> {escape_html(target_label)} "
            "(قد يكون الحساب لم يبدأ البوت أو قام بحظره)."
        ]

    if result.delivery.total > 1 and result.delivery.failed > 0:
        lines.append(
            f"• ⚠️ تعذر التسليم إلى {result.delivery.failed} مستلم (قد يكون الحساب لم يبدأ البوت أو قام بحظره)."
        )

    ok_text = "\n".join(lines)
    try:
        sent_ok = await message.answer(
            ok_text,
            reply_markup=after_send_kb(again_cb),
            parse_mode="HTML",
            reply_to_message_id=message.message_id,
        )
    except Exception:
        sent_ok = await message.answer(
            ok_text,
            reply_markup=after_send_kb(again_cb),
            parse_mode="HTML",
        )
    if message.from_user:
        await track_confirm_message(db, message.from_user.id, sent_ok.message_id)
