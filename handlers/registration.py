"""
معالج التسجيل الكامل عبر Inline Keyboard واعتماد/رفض الطلبات مباشرة عبر مطوري البوت.
"""

from __future__ import annotations

from typing import Any, Dict

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from database.db import Database
from handlers.states import RegistrationStates, RejectReasonStates
from keyboards.common import cancel_kb
from keyboards.main import main_menu_kb
from keyboards.registration import (
    approval_kb,
    departments_kb,
    gender_kb,
    groups_kb,
    levels_kb,
    reject_reason_kb,
    review_registration_kb,
    roles_kb,
)
from services.permission_service import PermissionService
from services.registration_service import RegistrationService
from utils.ui_helpers import clear_waiting_messages, delete_prompt_from_state, track_waiting_message
from utils.validators import (
    escape_html,
    gender_label_ar,
    validate_academic_id,
    validate_full_name,
)


router = Router(name="registration")

ROLE_LABELS = {
    "batch_rep": "مندوب الدفعة",
    "group_rep": "مندوب مجموعة",
    "sci_male": "مسؤول اللجنة العلمية للدفعة (ذكور)",
    "sci_female": "مسؤولة اللجنة العلمية للدفعة (إناث)",
}


def format_request_card(req: Dict[str, Any], status_footer: str = "") -> str:
    group_line = f"<b>المجموعة:</b> {escape_html(req['group_code'])}\n" if req.get("group_code") else ""
    text = (
        "📋 <b>طلب اعتماد مسؤول جديد</b>\n\n"
        f"<b>رقم الطلب:</b> #{req['id']}\n"
        f"<b>الاسم:</b> {escape_html(req['full_name'])}\n"
        f"<b>الرقم الأكاديمي:</b> <code>{escape_html(req['academic_id'])}</code>\n"
        f"<b>المستوى:</b> {escape_html(req['level_name'])}\n"
        f"<b>التخصص:</b> {escape_html(req['department_code'])} ({escape_html(req['department_name'])})\n"
        f"{group_line}"
        f"<b>الصفة:</b> {escape_html(req['role_name_ar'])}\n"
        f"<b>الجنس:</b> {escape_html(gender_label_ar(req.get('gender')))}\n"
        f"<b>Telegram ID:</b> <code>{req['telegram_id']}</code>"
    )
    if status_footer:
        text += f"\n\n{status_footer}"
    return text


@router.callback_query(F.data == "reg:start")
async def reg_start(
    callback: CallbackQuery,
    state: FSMContext,
    db: Database,
    db_user: Dict[str, Any],
    is_approved: bool,
    registration: RegistrationService,
) -> None:
    if is_approved:
        await callback.answer("حسابك معتمد بالفعل.", show_alert=True)
        return
    if await registration.get_pending_request_for_user(int(db_user["id"])):
        await callback.answer("لديك طلب معلق قيد المراجعة بالفعل.", show_alert=True)
        return

    levels = await db.fetchall("SELECT * FROM levels WHERE is_active = 1 ORDER BY level_number")
    if not levels:
        await callback.answer(
            "لم يتم إعداد المستويات الدراسية بعد من قبل المطور.", show_alert=True
        )
        return

    await state.clear()
    await state.set_state(RegistrationStates.choosing_level)
    if callback.message:
        await callback.message.edit_text(
            "1️⃣ <b>اختر المستوى الدراسي:</b>",
            reply_markup=levels_kb(levels),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data == "reg:cancel")
async def reg_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    if callback.message:
        await callback.message.edit_text("تم إلغاء عملية التسجيل. يمكنك البدء مجدداً عبر /start.")
    await callback.answer()


@router.callback_query(F.data == "reg:back:level")
async def reg_back_level(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    levels = await db.fetchall("SELECT * FROM levels WHERE is_active = 1 ORDER BY level_number")
    await state.set_state(RegistrationStates.choosing_level)
    if callback.message:
        await callback.message.edit_text(
            "1️⃣ <b>اختر المستوى الدراسي:</b>",
            reply_markup=levels_kb(levels),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(RegistrationStates.choosing_level, F.data.startswith("reg:lvl:"))
async def reg_choose_level(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    level_id = int(callback.data.split(":")[2])
    lvl = await db.fetchone("SELECT * FROM levels WHERE id = ? AND is_active = 1", (level_id,))
    if not lvl:
        await callback.answer("المستوى غير متاح.", show_alert=True)
        return

    depts = await db.fetchall("SELECT * FROM departments WHERE is_active = 1 ORDER BY code")
    if not depts:
        await callback.answer("لم يتم إضافة التخصصات بعد.", show_alert=True)
        return

    await state.update_data(level_id=level_id, level_name=lvl["name"])
    await state.set_state(RegistrationStates.choosing_department)
    if callback.message:
        await callback.message.edit_text(
            f"2️⃣ <b>اختر التخصص</b> (المستوى: {escape_html(lvl['name'])}):",
            reply_markup=departments_kb(depts),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data == "reg:back:dept")
async def reg_back_dept(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    data = await state.get_data()
    depts = await db.fetchall("SELECT * FROM departments WHERE is_active = 1 ORDER BY code")
    await state.set_state(RegistrationStates.choosing_department)
    if callback.message:
        await callback.message.edit_text(
            f"2️⃣ <b>اختر التخصص</b> (المستوى: {escape_html(data.get('level_name', ''))}):",
            reply_markup=departments_kb(depts),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(RegistrationStates.choosing_department, F.data.startswith("reg:dept:"))
async def reg_choose_dept(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    dept_id = int(callback.data.split(":")[2])
    dept = await db.fetchone("SELECT * FROM departments WHERE id = ? AND is_active = 1", (dept_id,))
    if not dept:
        await callback.answer("التخصص غير متاح.", show_alert=True)
        return

    await state.update_data(
        department_id=dept_id,
        department_code=dept["code"],
        department_name=dept["name"],
    )
    await state.set_state(RegistrationStates.choosing_role)
    if callback.message:
        await callback.message.edit_text(
            f"3️⃣ <b>اختر الصفة الإدارية المطلوبة</b> ({escape_html(dept['code'])}):",
            reply_markup=roles_kb(),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data == "reg:back:role")
async def reg_back_role(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    await state.set_state(RegistrationStates.choosing_role)
    if callback.message:
        await callback.message.edit_text(
            f"3️⃣ <b>اختر الصفة الإدارية المطلوبة</b> ({escape_html(data.get('department_code', ''))}):",
            reply_markup=roles_kb(),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(RegistrationStates.choosing_role, F.data.startswith("reg:role:"))
async def reg_choose_role(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    role_code = callback.data.split(":")[2]
    if role_code not in ROLE_LABELS:
        await callback.answer("صفة غير صالحة.", show_alert=True)
        return

    data = await state.get_data()
    await state.update_data(role_code=role_code, group_id=None, group_code=None)

    if role_code == "group_rep":
        groups = await db.fetchall(
            """
            SELECT * FROM groups
            WHERE level_id = ? AND department_id = ? AND is_active = 1
            ORDER BY code ASC
            """,
            (data["level_id"], data["department_id"]),
        )
        if not groups:
            await callback.answer(
                "لا توجد مجموعات مسجلة لهذا المستوى والتخصص حالياً. تواصل مع الإدارة.",
                show_alert=True,
            )
            return
        await state.set_state(RegistrationStates.choosing_group)
        if callback.message:
            await callback.message.edit_text(
                "4️⃣ <b>اختر المجموعة التي تمثلها:</b>",
                reply_markup=groups_kb(groups),
                parse_mode="HTML",
            )
        await callback.answer()
        return

    # مندوب الدفعة دائماً ذكر، ومسؤول اللجنة ذكر، ومسؤولة اللجنة أنثى
    gender = "female" if role_code == "sci_female" else "male"
    await state.update_data(gender=gender)
    await state.update_data(prompt_message_id=callback.message.message_id if callback.message else None)
    await state.set_state(RegistrationStates.entering_full_name)
    if callback.message:
        await callback.message.edit_text(
            "5️⃣ <b>أدخل اسمك الكامل كما هو في البطاقة الجامعية:</b>",
            reply_markup=cancel_kb("reg:cancel"),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(RegistrationStates.choosing_gender, F.data.startswith("reg:gender:"))
async def reg_choose_gender(callback: CallbackQuery, state: FSMContext) -> None:
    gender = callback.data.split(":")[2]
    if gender not in {"male", "female"}:
        await callback.answer("اختيار غير صالح.", show_alert=True)
        return
    await state.update_data(gender=gender)
    await state.update_data(prompt_message_id=callback.message.message_id if callback.message else None)
    await state.set_state(RegistrationStates.entering_full_name)
    if callback.message:
        await callback.message.edit_text(
            "5️⃣ <b>أدخل اسمك الكامل كما هو في البطاقة الجامعية:</b>",
            reply_markup=cancel_kb("reg:cancel"),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(RegistrationStates.choosing_group, F.data.startswith("reg:grp:"))
async def reg_choose_group(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    group_id = int(callback.data.split(":")[2])
    data = await state.get_data()
    grp = await db.fetchone(
        "SELECT * FROM groups WHERE id = ? AND level_id = ? AND department_id = ? AND is_active = 1",
        (group_id, data["level_id"], data["department_id"]),
    )
    if not grp:
        await callback.answer("المجموعة المختارة لا تتبع المستوى والتخصص المحددين.", show_alert=True)
        return

    await state.update_data(group_id=group_id, group_code=grp["code"], gender=grp["gender"])
    await state.update_data(prompt_message_id=callback.message.message_id if callback.message else None)
    await state.set_state(RegistrationStates.entering_full_name)
    if callback.message:
        await callback.message.edit_text(
            f"5️⃣ <b>أدخل اسمك الكامل كما هو في البطاقة الجامعية</b> (المجموعة: {escape_html(grp['code'])}):",
            reply_markup=cancel_kb("reg:cancel"),
            parse_mode="HTML",
        )
    await callback.answer()


@router.message(RegistrationStates.entering_full_name, F.chat.type == "private")
async def reg_enter_name(message: Message, state: FSMContext, bot: Bot) -> None:
    if not message.text:
        await message.answer("يرجى إرسال الاسم نصياً.")
        return
    ok, val = validate_full_name(message.text)
    if not ok:
        await message.answer(f"⚠️ {val}")
        return

    await delete_prompt_from_state(bot, state, message.chat.id)
    await state.update_data(full_name=val)
    await state.set_state(RegistrationStates.entering_academic_id)
    sent = await message.answer(
        "6️⃣ <b>أدخل الرقم الأكاديمي الخاص بك:</b>",
        reply_markup=cancel_kb("reg:cancel"),
        parse_mode="HTML",
    )
    await state.update_data(prompt_message_id=sent.message_id)


@router.message(RegistrationStates.entering_academic_id, F.chat.type == "private")
async def reg_enter_academic_id(message: Message, state: FSMContext, bot: Bot) -> None:
    if not message.text:
        await message.answer("يرجى إرسال الرقم الأكاديمي نصياً.")
        return
    ok, val = validate_academic_id(message.text)
    if not ok:
        await message.answer(f"⚠️ {val}")
        return

    await delete_prompt_from_state(bot, state, message.chat.id)
    await state.update_data(academic_id=val)
    data = await state.get_data()
    await state.set_state(RegistrationStates.confirming)

    group_line = f"<b>المجموعة:</b> {escape_html(data['group_code'])}\n" if data.get("group_code") else ""
    summary = (
        "7️⃣ <b>مراجعة بيانات الطلب قبل الإرسال:</b>\n\n"
        f"<b>الاسم:</b> {escape_html(data['full_name'])}\n"
        f"<b>الرقم الأكاديمي:</b> <code>{escape_html(val)}</code>\n"
        f"<b>المستوى:</b> {escape_html(data['level_name'])}\n"
        f"<b>التخصص:</b> {escape_html(data['department_code'])} ({escape_html(data['department_name'])})\n"
        f"{group_line}"
        f"<b>الصفة:</b> {escape_html(ROLE_LABELS.get(data['role_code'], data['role_code']))}\n"
        f"<b>الجنس:</b> {escape_html(gender_label_ar(data.get('gender')))}\n\n"
        "هل تؤكد إرسال الطلب للاعتماد؟"
    )
    await message.answer(summary, reply_markup=review_registration_kb(), parse_mode="HTML")


@router.callback_query(RegistrationStates.confirming, F.data == "reg:confirm")
async def reg_confirm(
    callback: CallbackQuery,
    state: FSMContext,
    bot: Bot,
    db: Database,
    registration: RegistrationService,
    permissions: PermissionService,
) -> None:
    data = await state.get_data()
    outcome = await registration.submit_request(
        telegram_id=callback.from_user.id,
        username=callback.from_user.username,
        role_code=data["role_code"],
        level_id=int(data["level_id"]),
        department_id=int(data["department_id"]),
        group_id=int(data["group_id"]) if data.get("group_id") is not None else None,
        full_name=data["full_name"],
        academic_id=data["academic_id"],
        gender=data["gender"],
    )
    await state.clear()

    if not outcome.ok or not outcome.request_data:
        if callback.message:
            await callback.message.edit_text(f"⚠️ {escape_html(outcome.message)}")
        await callback.answer()
        return

    req = outcome.request_data
    devs = await db.fetchall("SELECT telegram_id FROM users WHERE is_developer = 1")
    notified_any = False
    for dev in devs:
        try:
            await bot.send_message(
                chat_id=int(dev["telegram_id"]),
                text=format_request_card(req),
                reply_markup=approval_kb(int(req["id"])),
                parse_mode="HTML",
            )
            notified_any = True
        except Exception:
            pass

    if callback.message:
        extra = "" if notified_any else "\n(محفوظ في قاعدة البيانات وبانتظار مراجعة الإدارة)."
        await callback.message.edit_text(
            "✅ <b>تم إرسال طلبك بنجاح!</b>\n"
            f"رقم الطلب: #{req['id']}\n"
            "سيتم إشعارك تلقائياً فور اعتماد الطلب." + extra,
            parse_mode="HTML",
        )
        await track_waiting_message(db, callback.from_user.id, callback.message.message_id)
    await callback.answer("تم إرسال الطلب")


# =============================================================================
# قبول ورفض الطلبات: متاح لمطوري البوت المعتمدين
# =============================================================================
async def _can_review_request(
    callback: CallbackQuery,
    bot: Bot,
    permissions: PermissionService,
) -> bool:
    return await permissions.is_developer(callback.from_user.id)


@router.callback_query(F.data.startswith("appr:yes:"))
async def cb_approve_request(
    callback: CallbackQuery,
    bot: Bot,
    db: Database,
    registration: RegistrationService,
    permissions: PermissionService,
) -> None:
    if not await _can_review_request(callback, bot, permissions):
        await callback.answer("الاعتماد متاح لمطوري البوت فقط.", show_alert=True)
        return

    req_id = int(callback.data.split(":")[2])
    reviewer_name = callback.from_user.full_name or str(callback.from_user.id)
    outcome = await registration.approve_request(
        request_id=req_id,
        reviewer_telegram_id=callback.from_user.id,
        reviewer_name=reviewer_name,
    )

    if not outcome.ok:
        await callback.answer(outcome.message, show_alert=True)
        req_details = await registration.get_request_details(req_id)
        if req_details and req_details["status"] != "pending" and callback.message:
            try:
                await callback.message.edit_reply_markup(reply_markup=None)
            except Exception:
                pass
        return

    req = outcome.request_data
    if callback.message and req:
        footer = f"✅ <b>تم القبول بواسطة:</b> {escape_html(reviewer_name)} (<code>{callback.from_user.id}</code>)"
        try:
            await callback.message.edit_text(
                format_request_card(req, status_footer=footer),
                parse_mode="HTML",
            )
        except Exception:
            pass

    if req:
        await clear_waiting_messages(bot, db, int(req["telegram_id"]))
        try:
            is_dev = await permissions.is_developer(int(req["telegram_id"]))
            await bot.send_message(
                chat_id=int(req["telegram_id"]),
                text=(
                    "🎉 <b>تم اعتماد حسابك بنجاح!</b>\n\n"
                    "🏛 <b>مرحباً بك في نظام التواصل الإداري والأكاديمي</b>\n"
                    "كلية الحاسوب وتكنولوجيا المعلومات - ملتقى الطالب الجامعي | جامعة صنعاء\n\n"
                    f"<b>صفتك المعتمدة:</b> {escape_html(req['role_name_ar'])}\n"
                    "حسابك معتمد بالصفة الوظيفية الرسمية، وتظهر صفتك فقط للمستلم أثناء المراسلة حفاظاً على خصوصية بياناتك."
                ),
                reply_markup=main_menu_kb(is_developer=is_dev),
                parse_mode="HTML",
            )
        except Exception:
            pass

    await callback.answer("تم اعتماد المسؤول بنجاح ✅")


@router.callback_query(F.data.startswith("appr:no:"))
async def cb_reject_request_prompt(
    callback: CallbackQuery,
    state: FSMContext,
    bot: Bot,
    registration: RegistrationService,
    permissions: PermissionService,
) -> None:
    if not await _can_review_request(callback, bot, permissions):
        await callback.answer("الرفض متاح لمطوري البوت فقط.", show_alert=True)
        return

    req_id = int(callback.data.split(":")[2])
    req = await registration.get_request_details(req_id)
    if not req or req["status"] != "pending":
        await callback.answer("تمت معالجة هذا الطلب مسبقاً.", show_alert=True)
        return

    await state.set_state(RejectReasonStates.entering_reason)
    await state.update_data(
        reject_request_id=req_id,
        reject_card_chat_id=callback.message.chat.id if callback.message else None,
        reject_card_message_id=callback.message.message_id if callback.message else None,
    )
    if callback.message:
        await callback.message.reply(
            f"✍️ أرسل سبب رفض الطلب #{req_id} في رسالة نصية الآن، أو اضغط الزر أدناه للرفض بدون سبب:",
            reply_markup=reject_reason_kb(req_id),
        )
    await callback.answer()


async def _finalize_rejection(
    bot: Bot,
    req_id: int,
    reviewer_id: int,
    reviewer_name: str,
    reason: str | None,
    card_chat_id: int | None,
    card_message_id: int | None,
    registration: RegistrationService,
) -> str:
    outcome = await registration.reject_request(
        request_id=req_id,
        reviewer_telegram_id=reviewer_id,
        reviewer_name=reviewer_name,
        reason=reason,
    )
    if not outcome.ok:
        return outcome.message

    req = outcome.request_data
    reason_line = f"\n<b>السبب:</b> {escape_html(reason)}" if reason else ""
    footer = f"❌ <b>تم الرفض بواسطة:</b> {escape_html(reviewer_name)} (<code>{reviewer_id}</code>){reason_line}"

    if card_chat_id and card_message_id and req:
        try:
            await bot.edit_message_text(
                chat_id=card_chat_id,
                message_id=card_message_id,
                text=format_request_card(req, status_footer=footer),
                parse_mode="HTML",
            )
        except Exception:
            pass

    if req:
        await clear_waiting_messages(bot, registration.db, int(req["telegram_id"]))
        try:
            await bot.send_message(
                chat_id=int(req["telegram_id"]),
                text=(
                    f"❌ <b>تم رفض طلب التسجيل رقم #{req_id}.</b>"
                    f"{reason_line}\n\n"
                    "يمكنك إعادة التقديم بالبيانات الصحيحة عبر /start."
                ),
                parse_mode="HTML",
            )
        except Exception:
            pass
    return "تم رفض الطلب وإشعار المستخدم."


@router.callback_query(F.data.startswith("appr:no_skip:"))
async def cb_reject_skip_reason(
    callback: CallbackQuery,
    state: FSMContext,
    bot: Bot,
    registration: RegistrationService,
    permissions: PermissionService,
) -> None:
    if not await _can_review_request(callback, bot, permissions):
        await callback.answer("غير مصرح لك بهذا الإجراء.", show_alert=True)
        return
    req_id = int(callback.data.split(":")[2])
    data = await state.get_data()
    await state.clear()
    msg = await _finalize_rejection(
        bot=bot,
        req_id=req_id,
        reviewer_id=callback.from_user.id,
        reviewer_name=callback.from_user.full_name or str(callback.from_user.id),
        reason=None,
        card_chat_id=data.get("reject_card_chat_id"),
        card_message_id=data.get("reject_card_message_id"),
        registration=registration,
    )
    if callback.message:
        try:
            await callback.message.edit_text(f"✅ {escape_html(msg)}")
        except Exception:
            pass
    await callback.answer()


@router.message(RejectReasonStates.entering_reason)
async def msg_reject_reason(
    message: Message,
    state: FSMContext,
    bot: Bot,
    registration: RegistrationService,
) -> None:
    data = await state.get_data()
    req_id = data.get("reject_request_id")
    if not req_id:
        await state.clear()
        return
    reason = (message.text or "").strip() or None
    await state.clear()
    result_msg = await _finalize_rejection(
        bot=bot,
        req_id=int(req_id),
        reviewer_id=message.from_user.id,
        reviewer_name=message.from_user.full_name or str(message.from_user.id),
        reason=reason,
        card_chat_id=data.get("reject_card_chat_id"),
        card_message_id=data.get("reject_card_message_id"),
        registration=registration,
    )
    await message.reply(f"✅ {escape_html(result_msg)}")
