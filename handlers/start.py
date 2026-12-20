"""
معالج البدء (/start) والقائمة الرئيسية وإلغاء العمليات ومراسلاتي.
"""

from __future__ import annotations

from typing import Any, Dict

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from keyboards.main import main_menu_kb, start_registration_kb
from database.db import Database
from services.permission_service import PermissionService
from services.registration_service import RegistrationService
from utils.ui_helpers import clear_confirm_message, forget_confirm_message, restore_active_reply_button, show_or_edit_from_callback, track_waiting_message
from utils.validators import escape_html


router = Router(name="start")


async def render_home_text(
    permissions: PermissionService,
    db_user: Dict[str, Any],
) -> str:
    college = await permissions.get_college()
    college_name = college.get("name", "الكلية")
    role_label = await permissions.get_user_role_label(int(db_user["id"]))
    return (
        "🏛 <b>مرحباً بك مجدداً في نظام التواصل الإداري والأكاديمي</b>\n"
        "كلية الحاسوب وتكنولوجيا المعلومات - ملتقى الطالب الجامعي | جامعة صنعاء\n\n"
        "حسابك معتمد بالصفة الوظيفية الرسمية، وتظهر صفتك فقط للمستلم أثناء المراسلة حفاظاً على خصوصية بياناتك.\n\n"
        f"<b>صفتك الحالية:</b> {escape_html(role_label)}\n"
        "اختر القسم المطلوب من القائمة أدناه:"
    )


async def render_short_home_text(
    permissions: PermissionService,
    db_user: Dict[str, Any],
) -> str:
    role_label = await permissions.get_user_role_label(int(db_user["id"]))
    return (
        "🏠 <b>القائمة الرئيسية</b>\n"
        f"<b>صفتك الحالية:</b> {escape_html(role_label)}\n\n"
        "اختر القسم المطلوب من القائمة أدناه:"
    )


@router.message(CommandStart(), F.chat.type == "private")
async def cmd_start(
    message: Message,
    state: FSMContext,
    bot: Bot,
    db: Database,
    db_user: Dict[str, Any],
    is_approved: bool,
    is_developer: bool,
    permissions: PermissionService,
    registration: RegistrationService,
) -> None:
    await restore_active_reply_button(bot, state)
    await state.clear()

    if message.from_user:
        await clear_confirm_message(bot, db, message.from_user.id)

    if is_approved or is_developer:
        text = await render_home_text(permissions, db_user)
        await message.answer(text, reply_markup=main_menu_kb(is_developer), parse_mode="HTML")
        return

    pending = await registration.get_pending_request_for_user(int(db_user["id"]))
    if pending:
        sent_wait = await message.answer(
            "⏳ <b>لديك طلب تسجيل قيد المراجعة حالياً.</b>\n"
            "سيتم إشعارك تلقائياً فور اعتماد الطلب أو الرد عليه.",
            parse_mode="HTML",
        )
        if message.from_user:
            await track_waiting_message(db, message.from_user.id, sent_wait.message_id)
        return

    await message.answer(
        "👋 <b>أهلاً بك في نظام التواصل الإداري والأكاديمي</b>\n"
        "كلية الحاسوب وتكنولوجيا المعلومات - ملتقى الطالب الجامعي | جامعة صنعاء\n\n"
        "مخصص لتنظيم المراسلات الرسمية بين مندوبي المجموعات، ومناديب الدفع، ومسؤولي اللجان العلمية، "
        "وقيادة ملتقى الطالب الجامعي، والجهات الإدارية بالكلية.\n\n"
        "للبدء وتقديم طلب تسجيل واعتماد صفتك، اضغط على الزر أدناه:",
        reply_markup=start_registration_kb(),
        parse_mode="HTML",
    )


@router.message(Command("cancel"), F.chat.type == "private")
async def cmd_cancel(
    message: Message,
    state: FSMContext,
    bot: Bot,
    db_user: Dict[str, Any],
    is_approved: bool,
    is_developer: bool,
    permissions: PermissionService,
) -> None:
    await restore_active_reply_button(bot, state)
    await state.clear()
    if is_approved or is_developer:
        text = await render_short_home_text(permissions, db_user)
        await message.answer(
            "تم إلغاء العملية الحالية.\n\n" + text,
            reply_markup=main_menu_kb(is_developer),
            parse_mode="HTML",
        )
    else:
        await message.answer("تم إلغاء العملية الحالية. أرسل /start للبدء من جديد.")


@router.callback_query(F.data == "nav:home")
async def cb_home(
    callback: CallbackQuery,
    state: FSMContext,
    bot: Bot,
    db: Database,
    db_user: Dict[str, Any],
    is_approved: bool,
    is_developer: bool,
    permissions: PermissionService,
) -> None:
    await restore_active_reply_button(bot, state)
    await state.clear()
    if not (is_approved or is_developer):
        await callback.answer("حسابك غير معتمد بعد.", show_alert=True)
        return
    text = await render_short_home_text(permissions, db_user)
    if callback.message:
        await show_or_edit_from_callback(
            callback, db, text, reply_markup=main_menu_kb(is_developer), parse_mode="HTML"
        )
    await callback.answer()


@router.callback_query(F.data == "nav:cancel")
async def cb_cancel(
    callback: CallbackQuery,
    state: FSMContext,
    bot: Bot,
    db: Database,
    db_user: Dict[str, Any],
    is_approved: bool,
    is_developer: bool,
    permissions: PermissionService,
) -> None:
    await restore_active_reply_button(bot, state)
    await state.clear()
    await forget_confirm_message(db, callback.from_user.id)
    if callback.message:
        if is_approved or is_developer:
            text = await render_short_home_text(permissions, db_user)
            await callback.message.edit_text(
                "تم إلغاء العملية.\n\n" + text,
                reply_markup=main_menu_kb(is_developer),
                parse_mode="HTML",
            )
        else:
            await callback.message.edit_text("تم إلغاء العملية. يمكنك البدء من جديد عبر /start.")
    await callback.answer("تم الإلغاء")


@router.callback_query(F.data == "noop:unavailable")
async def cb_unavailable(callback: CallbackQuery) -> None:
    await callback.answer("لا يوجد مسؤول معتمد لهذا المنصب حالياً.", show_alert=True)
