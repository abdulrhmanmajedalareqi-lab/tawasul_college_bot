"""
معالج نظام الرد والمحادثات المستمرة عبر زر [↩️ الرد على هذه الرسالة].
- عند الضغط على الرد: يتحول زر الرسالة نفسها إلى [❌ إلغاء الرد] دون إرسال رسالة إضافية، وتُزال الأزرار من آخر سطر تأكيد دون حذفه.
- عند الضغط على [✉️ إرسال رسالة أخرى] من رسالة التأكيد: تُزال أزرار رسالة التأكيد ليبقى سطر المستلم ظاهراً، وتُرسل رسالة طلب رد مؤقتة تُحذف فور إرسال الرد.
- عند الضغط على إلغاء الرد أو إتمام الرد: يعود الزر فوراً إلى [↩️ الرد على هذه الرسالة]، ويُرسل سطر تأكيد مربوط برسالة المستخدم يوضح الجهة المستلمة.
- يعرض الصفة فقط (دون الاسم أو رقم المراسلة حفاظاً على الخصوصية التامة).
- يمنع الرد على رسالة لا تخص المستخدم أو مراسلة النفس.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from database.db import Database
from handlers.states import MessagingStates
from keyboards.common import cancel_kb
from keyboards.main import main_menu_kb
from keyboards.messaging import after_send_kb, reply_button_kb, reply_cancel_kb
from services.conversation_service import ConversationService
from services.message_service import MessageService
from utils.ui_helpers import (
    clear_confirm_message,
    delete_prompt_from_state,
    get_confirm_message_id,
    restore_active_reply_button,
    show_or_edit_from_callback,
    track_confirm_message,
)
from utils.validators import escape_html


router = Router(name="replies")


@router.callback_query(F.data.startswith("reply:") | F.data.startswith("reply_again:"))
async def cb_start_reply(
    callback: CallbackQuery,
    state: FSMContext,
    bot: Bot,
    db: Database,
    db_user: Dict[str, Any],
    is_approved: bool,
    is_developer: bool,
    conversations: ConversationService,
) -> None:
    if not (is_approved or is_developer):
        await callback.answer("حسابك غير معتمد للرد على المراسلات.", show_alert=True)
        return

    raw_id = callback.data.split(":")[1]
    if not raw_id.isdigit():
        await callback.answer("زر غير صالح.", show_alert=True)
        return

    mapping = await conversations.get_mapping_for_reply(int(raw_id))
    if not mapping:
        await callback.answer("لم تعد هذه الرسالة متاحة للرد.", show_alert=True)
        return

    if int(mapping["recipient_telegram_id"]) != callback.from_user.id:
        await callback.answer("لا يمكنك الرد على رسالة لا تخص حسابك.", show_alert=True)
        return

    if int(mapping["sender_user_id"]) == int(db_user["id"]):
        await callback.answer("لا يمكنك الرد على نفسك.", show_alert=True)
        return

    # إذا كان المستخدم في وضع رد على رسالة أخرى مسبقاً، نعيد زرها أولاً
    await restore_active_reply_button(bot, state)

    clicked_msg_id = callback.message.message_id if callback.message else None
    last_confirm_id = await get_confirm_message_id(db, callback.from_user.id)
    is_reply_again = callback.data.startswith("reply_again:")
    clicked_from_confirm = is_reply_again or (clicked_msg_id is not None and clicked_msg_id == last_confirm_id)

    await state.set_state(MessagingStates.waiting_reply)

    if clicked_from_confirm and callback.message:
        # المستخدم ضغط [✉️ إرسال رسالة أخرى] من رسالة التأكيد:
        # نُزيل الأزرار من رسالة التأكيد ليبقى سطر المستلم ظاهراً، ونرسل رسالة طلب مؤقتة تُحذف فور الإرسال
        prompt_id: Optional[int] = None
        try:
            prompt_id = await show_or_edit_from_callback(
                callback,
                db,
                f"↩️ <b>الرد على:</b> {escape_html(mapping['sender_role_label'])}\n\n"
                "أرسل ردك الآن (نص أو أي وسائط):",
                reply_markup=cancel_kb("nav:cancel"),
                parse_mode="HTML",
            )
        except Exception:
            pass
        await state.update_data(
            reply_conversation_id=int(mapping["conversation_id"]),
            reply_to_message_db_id=int(mapping["message_id"]),
            reply_recipient_user_id=int(mapping["sender_user_id"]),
            reply_target_label=mapping["sender_role_label"],
            reply_mapping_id=int(raw_id),
            reply_button_chat_id=None,
            reply_button_message_id=None,
            prompt_message_id=prompt_id,
        )
        await callback.answer()
        return

    # إزالة أزرار رسالة التأكيد السابقة إن وُجدت (مع إبقاء سطر التأكيد نفسه)
    await clear_confirm_message(bot, db, callback.from_user.id, exclude_message_id=clicked_msg_id)

    await state.update_data(
        reply_conversation_id=int(mapping["conversation_id"]),
        reply_to_message_db_id=int(mapping["message_id"]),
        reply_recipient_user_id=int(mapping["sender_user_id"]),
        reply_target_label=mapping["sender_role_label"],
        reply_mapping_id=int(raw_id),
        reply_button_chat_id=callback.message.chat.id if callback.message else None,
        reply_button_message_id=clicked_msg_id,
        prompt_message_id=None,
    )

    # تعديل زر الرسالة نفسها إلى [❌ إلغاء الرد] دون إرسال رسالة إضافية
    if callback.message:
        try:
            await callback.message.edit_reply_markup(
                reply_markup=reply_cancel_kb(int(raw_id))
            )
        except Exception:
            pass

    await callback.answer(f"أرسل ردك الآن إلى: {mapping['sender_role_label']}")


@router.callback_query(F.data.startswith("reply_cancel:"))
async def cb_cancel_reply(
    callback: CallbackQuery,
    state: FSMContext,
    bot: Bot,
) -> None:
    raw_id = callback.data.split(":")[1]
    await restore_active_reply_button(bot, state)
    await state.clear()

    if callback.message and raw_id.isdigit():
        try:
            await callback.message.edit_reply_markup(
                reply_markup=reply_button_kb(int(raw_id))
            )
        except Exception:
            pass

    await callback.answer("تم إلغاء الرد")


@router.message(MessagingStates.waiting_reply, F.chat.type == "private")
async def handle_reply_message(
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
        await restore_active_reply_button(bot, state)
        await delete_prompt_from_state(bot, state, message.chat.id)
        await state.clear()
        await message.answer("⚠️ حسابك غير معتمد.")
        return

    data = await state.get_data()
    conv_id = data.get("reply_conversation_id")
    recipient_uid = data.get("reply_recipient_user_id")
    reply_to_id = data.get("reply_to_message_db_id")
    target_label = str(data.get("reply_target_label", "المرسل الأصلي"))
    mapping_id = data.get("reply_mapping_id")

    # إعادة زر الرسالة الأصلية وحذف رسالة الطلب المؤقتة وإزالة أزرار التأكيد السابق
    await restore_active_reply_button(bot, state)
    await delete_prompt_from_state(bot, state, message.chat.id)
    if message.from_user:
        await clear_confirm_message(bot, db, message.from_user.id)

    if not conv_id or not recipient_uid:
        await state.clear()
        await message.answer("⚠️ انتهت جلسة الرد. اضغط على زر «↩️ الرد على هذه الرسالة» مجدداً.")
        return

    result = await messaging.send_new_message(
        bot=bot,
        sender_user=db_user,
        target_type="direct",
        target_label=target_label,
        recipient_user_ids=[int(recipient_uid)],
        source_chat_id=message.chat.id,
        message=message,
        album_messages=album,
        existing_conversation_id=int(conv_id),
        reply_to_message_id=int(reply_to_id) if reply_to_id else None,
        reply_button_factory=reply_button_kb,
    )
    await state.clear()

    if result.self_message_blocked:
        await message.answer("⚠️ لا يمكنك مراسلة نفسك.", reply_markup=main_menu_kb(is_developer))
        return

    if result.is_duplicate:
        return

    if result.delivery.delivered > 0:
        msg_text = f"✅ <b>تم إرسال ردك إلى:</b> {escape_html(target_label)}"
    else:
        msg_text = f"⚠️ <b>تعذر تسليم ردك إلى:</b> {escape_html(target_label)} (تم حفظه للمتابعة)."

    again_cb = f"reply_again:{mapping_id}" if mapping_id else "nav:home"
    try:
        sent = await message.answer(
            msg_text,
            reply_markup=after_send_kb(again_cb),
            parse_mode="HTML",
            reply_to_message_id=message.message_id,
        )
    except Exception:
        sent = await message.answer(
            msg_text,
            reply_markup=after_send_kb(again_cb),
            parse_mode="HTML",
        )
    if message.from_user:
        await track_confirm_message(db, message.from_user.id, sent.message_id)
