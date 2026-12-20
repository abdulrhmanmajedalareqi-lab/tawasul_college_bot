"""
لوحة المطور الشاملة (تظهر وتعمل للمطور فقط):
1. إعدادات الكلية.
2. إدارة المستويات.
3. إدارة التخصصات.
4. إدارة المجموعات.
5. إدارة المسؤولين.
6. إدارة الجهات والصفات.
7. طلبات التسجيل المعلقة.
9. استيراد Excel (في handlers/excel.py).
10. البحث عن الطلاب.
11. الإحصائيات.
12. سجل العمليات الإدارية.
13. إدارة النسخ الاحتياطي اليدوي (إنشاء، استعادة، فحص السلامة، إدارة النسخ).
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any, Dict

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, FSInputFile, InlineKeyboardButton, InlineKeyboardMarkup, Message

from config import Settings
from database.db import Database
from handlers.registration import format_request_card
from handlers.states import DeveloperStates, MessagingStates
from keyboards.admin import (
    backup_menu_kb,
    developer_panel_kb,
    manage_depts_kb,
    manage_groups_kb,
    manage_levels_kb,
    manage_orgs_kb,
    org_detail_kb,
    org_role_detail_kb,
    student_card_kb,
    student_revoke_confirm_kb,
)
from keyboards.common import cancel_kb, confirm_cancel_kb, nav_row
from keyboards.registration import approval_kb
from services.backup_service import BackupService
from services.permission_service import PermissionService
from utils.time_utils import format_local, utc_now_iso
from utils.ui_helpers import delete_prompt_from_state, show_or_edit_from_callback
from utils.validators import escape_html, normalize_gender, parse_telegram_id, validate_code


router = Router(name="developer")



def format_student_card(card: Dict[str, Any]) -> tuple[str, bool]:
    u = card["user"]
    roles_lines = []
    for ur in card["user_roles"]:
        grp = f" - {ur['group_code']}" if ur.get("group_code") else ""
        roles_lines.append(f"• {escape_html(ur['role_name'])} ({escape_html(ur['dept_code'])} / {escape_html(ur['level_name'])}{escape_html(grp)})")
    for ra in card["org_roles"]:
        roles_lines.append(f"• {escape_html(ra['role_name'])} - {escape_html(ra['org_name'])}")
    has_active = bool(roles_lines)
    roles_text = "\n".join(roles_lines) if roles_lines else "• لا توجد صفات نشطة حالياً"
    text = (
        "👤 <b>بطاقة المسؤول</b>\n\n"
        f"• <b>الاسم:</b> {escape_html(u.get('full_name') or 'غير مسجل')}\n"
        f"• <b>الرقم الأكاديمي:</b> <code>{escape_html(u.get('academic_id') or '—')}</code>\n"
        f"• <b>Telegram ID:</b> <code>{u['telegram_id']}</code>\n\n"
        f"<b>الصفات النشطة:</b>\n{roles_text}"
    )
    return text, has_active

def _dev_only_guard(is_developer: bool) -> bool:
    return bool(is_developer)


@router.callback_query(F.data == "dev:panel")
async def cb_dev_panel(
    callback: CallbackQuery,
    state: FSMContext,
    is_developer: bool,
    backup_service: BackupService,
) -> None:
    if not _dev_only_guard(is_developer):
        await callback.answer("⛔ لوحة المطور متاحة للمطور فقط.", show_alert=True)
        return
    await state.clear()
    storage = backup_service.get_storage_stats()
    warn = "\n⚠️ <b>تنبيه: مساحة التخزين الحرة منخفضة!</b>" if storage["low_space_warning"] else ""
    text = (
        "⚙️ <b>لوحة المطور — إدارة النظام بالكامل</b>\n\n"
        f"💾 حجم قاعدة البيانات: <b>{storage['db_size_mb']} MB</b> | "
        f"المساحة الحرة: <b>{storage['disk_free_mb']} MB</b> ({storage['disk_free_percent']}%){warn}\n\n"
        "اختر القسم المطلوب:"
    )
    if callback.message:
        await callback.message.edit_text(text, reply_markup=developer_panel_kb(), parse_mode="HTML")
    await callback.answer()


# -----------------------------------------------------------------------------
# 1. إعدادات الكلية
# -----------------------------------------------------------------------------
@router.callback_query(F.data == "dev:college")
async def cb_dev_college(
    callback: CallbackQuery,
    is_developer: bool,
    permissions: PermissionService,
) -> None:
    if not _dev_only_guard(is_developer):
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    college = await permissions.get_college()
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✏️ تعديل اسم الكلية", callback_data="dev:college_name")],
            nav_row(back_cb="dev:panel", include_home=False),
        ]
    )
    text = (
        "🏛 <b>إعدادات الكلية</b>\n\n"
        f"<b>اسم الكلية:</b> {escape_html(college.get('name', ''))}\n"
        f"<b>التوقيت المحلي:</b> <code>{escape_html(college.get('timezone', 'Asia/Aden'))}</code>\n"
    )
    if callback.message:
        await callback.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "dev:college_name")
async def cb_dev_college_name(callback: CallbackQuery, state: FSMContext, is_developer: bool) -> None:
    if not _dev_only_guard(is_developer):
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    await state.set_state(DeveloperStates.editing_college_name)
    await state.update_data(prompt_message_id=callback.message.message_id if callback.message else None)
    if callback.message:
        await callback.message.edit_text(
            "✏️ أرسل اسم الكلية الجديد:",
            reply_markup=cancel_kb("dev:college"),
        )
    await callback.answer()


@router.message(DeveloperStates.editing_college_name, F.chat.type == "private")
async def msg_dev_college_name(
    message: Message,
    state: FSMContext,
    db: Database,
    is_developer: bool,
    permissions: PermissionService,
) -> None:
    await delete_prompt_from_state(message.bot, state, message.chat.id)
    if not is_developer or not message.text:
        return
    new_name = message.text.strip()
    await db.execute("UPDATE colleges SET name = ?, updated_at = ?", (new_name, utc_now_iso()))
    await permissions.log_admin_action(
        message.from_user.id, message.from_user.full_name or "", "update_college_name", "college", "1", {"name": new_name}
    )
    await state.clear()
    await message.answer(f"✅ تم تحديث اسم الكلية إلى: <b>{escape_html(new_name)}</b>", reply_markup=developer_panel_kb(), parse_mode="HTML")


# -----------------------------------------------------------------------------
# 2. إدارة المستويات
# -----------------------------------------------------------------------------
@router.callback_query(F.data == "dev:levels")
async def cb_dev_levels(callback: CallbackQuery, db: Database, is_developer: bool) -> None:
    if not _dev_only_guard(is_developer):
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    levels = await db.fetchall("SELECT * FROM levels ORDER BY level_number")
    if callback.message:
        await callback.message.edit_text(
            "📚 <b>إدارة المستويات الدراسية</b>\nاضغط على أي مستوى لتفعيله أو تعطيله:",
            reply_markup=manage_levels_kb(levels),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data.startswith("dev:lvl_toggle:"))
async def cb_dev_level_toggle(callback: CallbackQuery, db: Database, is_developer: bool) -> None:
    if not _dev_only_guard(is_developer):
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    lvl_id = int(callback.data.split(":")[2])
    await db.execute("UPDATE levels SET is_active = CASE WHEN is_active = 1 THEN 0 ELSE 1 END WHERE id = ?", (lvl_id,))
    levels = await db.fetchall("SELECT * FROM levels ORDER BY level_number")
    if callback.message:
        await callback.message.edit_reply_markup(reply_markup=manage_levels_kb(levels))
    await callback.answer("تم تحديث حالة المستوى")


@router.callback_query(F.data == "dev:lvl_add")
async def cb_dev_level_add(callback: CallbackQuery, state: FSMContext, is_developer: bool) -> None:
    if not _dev_only_guard(is_developer):
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    await state.set_state(DeveloperStates.adding_level_number)
    await state.update_data(prompt_message_id=callback.message.message_id if callback.message else None)
    if callback.message:
        await callback.message.edit_text(
            "➕ أرسل رقم المستوى الجديد (مثال: 1 أو 2 أو 3 أو 4):",
            reply_markup=cancel_kb("dev:levels"),
        )
    await callback.answer()


@router.message(DeveloperStates.adding_level_number, F.chat.type == "private")
async def msg_dev_level_num(message: Message, state: FSMContext, is_developer: bool) -> None:
    await delete_prompt_from_state(message.bot, state, message.chat.id)
    if not is_developer or not message.text or not message.text.strip().isdigit():
        await message.answer("⚠️ يرجى إدخال رقم صحيح للمستوى (مثل 1).")
        return
    await state.update_data(level_number=int(message.text.strip()))
    await state.set_state(DeveloperStates.adding_level_name)
    await message.answer("✏️ أرسل اسم المستوى بالعربية (مثال: المستوى الأول):", reply_markup=cancel_kb("dev:levels"))


@router.message(DeveloperStates.adding_level_name, F.chat.type == "private")
async def msg_dev_level_name(
    message: Message,
    state: FSMContext,
    db: Database,
    is_developer: bool,
    permissions: PermissionService,
) -> None:
    await delete_prompt_from_state(message.bot, state, message.chat.id)
    if not is_developer or not message.text:
        return
    data = await state.get_data()
    college = await permissions.get_college()
    name = message.text.strip()
    try:
        await db.execute(
            "INSERT INTO levels (college_id, level_number, name, is_active, created_at) VALUES (?, ?, ?, 1, ?)",
            (college["id"], data["level_number"], name, utc_now_iso()),
        )
        await permissions.log_admin_action(
            message.from_user.id, message.from_user.full_name or "", "add_level", "level", str(data["level_number"]), {"name": name}
        )
        msg = f"✅ تم إضافة المستوى <b>{escape_html(name)}</b> بنجاح."
    except sqlite3.IntegrityError:
        msg = "⚠️ رقم المستوى موجود مسبقاً."
    await state.clear()
    await message.answer(msg, reply_markup=developer_panel_kb(), parse_mode="HTML")


# -----------------------------------------------------------------------------
# 3. إدارة التخصصات
# -----------------------------------------------------------------------------
@router.callback_query(F.data == "dev:depts")
async def cb_dev_depts(callback: CallbackQuery, db: Database, is_developer: bool) -> None:
    if not _dev_only_guard(is_developer):
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    depts = await db.fetchall("SELECT * FROM departments ORDER BY code")
    if callback.message:
        await callback.message.edit_text(
            "🎓 <b>إدارة التخصصات</b>\nاضغط على أي تخصص لتفعيله أو تعطيله:",
            reply_markup=manage_depts_kb(depts),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data.startswith("dev:dept_toggle:"))
async def cb_dev_dept_toggle(callback: CallbackQuery, db: Database, is_developer: bool) -> None:
    if not _dev_only_guard(is_developer):
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    dept_id = int(callback.data.split(":")[2])
    await db.execute("UPDATE departments SET is_active = CASE WHEN is_active = 1 THEN 0 ELSE 1 END WHERE id = ?", (dept_id,))
    depts = await db.fetchall("SELECT * FROM departments ORDER BY code")
    if callback.message:
        await callback.message.edit_reply_markup(reply_markup=manage_depts_kb(depts))
    await callback.answer("تم تحديث حالة التخصص")


@router.callback_query(F.data == "dev:dept_add")
async def cb_dev_dept_add(callback: CallbackQuery, state: FSMContext, is_developer: bool) -> None:
    if not _dev_only_guard(is_developer):
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    await state.set_state(DeveloperStates.adding_dept_code)
    await state.update_data(prompt_message_id=callback.message.message_id if callback.message else None)
    if callback.message:
        await callback.message.edit_text(
            "➕ أرسل رمز التخصص بالإنجليزية (مثال: CS أو IT أو CY):",
            reply_markup=cancel_kb("dev:depts"),
        )
    await callback.answer()


@router.message(DeveloperStates.adding_dept_code, F.chat.type == "private")
async def msg_dev_dept_code(message: Message, state: FSMContext, is_developer: bool) -> None:
    await delete_prompt_from_state(message.bot, state, message.chat.id)
    if not is_developer or not message.text:
        return
    ok, code = validate_code(message.text, "رمز التخصص")
    if not ok:
        await message.answer(f"⚠️ {code}")
        return
    await state.update_data(dept_code=code)
    await state.set_state(DeveloperStates.adding_dept_name)
    await message.answer(f"✏️ أرسل اسم التخصص بالعربية للرمز <b>{escape_html(code)}</b> (مثال: علوم الحاسوب):", parse_mode="HTML")


@router.message(DeveloperStates.adding_dept_name, F.chat.type == "private")
async def msg_dev_dept_name(
    message: Message,
    state: FSMContext,
    db: Database,
    is_developer: bool,
    permissions: PermissionService,
) -> None:
    await delete_prompt_from_state(message.bot, state, message.chat.id)
    if not is_developer or not message.text:
        return
    data = await state.get_data()
    college = await permissions.get_college()
    name = message.text.strip()
    try:
        await db.execute(
            "INSERT INTO departments (college_id, code, name, is_active, created_at) VALUES (?, ?, ?, 1, ?)",
            (college["id"], data["dept_code"], name, utc_now_iso()),
        )
        await permissions.log_admin_action(
            message.from_user.id, message.from_user.full_name or "", "add_department", "department", data["dept_code"], {"name": name}
        )
        msg = f"✅ تم إضافة التخصص <b>{escape_html(data['dept_code'])} — {escape_html(name)}</b> بنجاح."
    except sqlite3.IntegrityError:
        msg = "⚠️ رمز التخصص موجود مسبقاً."
    await state.clear()
    await message.answer(msg, reply_markup=developer_panel_kb(), parse_mode="HTML")


# -----------------------------------------------------------------------------
# 4. إدارة المجموعات
# -----------------------------------------------------------------------------
@router.callback_query(F.data == "dev:groups")
async def cb_dev_groups(callback: CallbackQuery, db: Database, is_developer: bool) -> None:
    if not _dev_only_guard(is_developer):
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    groups = await db.fetchall(
        """
        SELECT g.*, l.level_number, d.code AS department_code
        FROM groups g
        JOIN levels l ON l.id = g.level_id
        JOIN departments d ON d.id = g.department_id
        ORDER BY d.code, l.level_number, g.code
        """
    )
    if callback.message:
        await callback.message.edit_text(
            f"👥 <b>إدارة المجموعات (الإجمالي: {len(groups)})</b>\nاضغط على أي مجموعة لتفعيلها أو تعطيلها:",
            reply_markup=manage_groups_kb(groups),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data.startswith("dev:grp_toggle:"))
async def cb_dev_grp_toggle(callback: CallbackQuery, db: Database, is_developer: bool) -> None:
    if not _dev_only_guard(is_developer):
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    grp_id = int(callback.data.split(":")[2])
    await db.execute("UPDATE groups SET is_active = CASE WHEN is_active = 1 THEN 0 ELSE 1 END WHERE id = ?", (grp_id,))
    groups = await db.fetchall(
        """
        SELECT g.*, l.level_number, d.code AS department_code
        FROM groups g JOIN levels l ON l.id = g.level_id JOIN departments d ON d.id = g.department_id
        ORDER BY d.code, l.level_number, g.code
        """
    )
    if callback.message:
        await callback.message.edit_reply_markup(reply_markup=manage_groups_kb(groups))
    await callback.answer("تم تحديث حالة المجموعة")


@router.callback_query(F.data == "dev:grp_add")
async def cb_dev_grp_add(callback: CallbackQuery, state: FSMContext, db: Database, is_developer: bool) -> None:
    if not _dev_only_guard(is_developer):
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    levels = await db.fetchall("SELECT * FROM levels WHERE is_active = 1 ORDER BY level_number")
    if not levels:
        await callback.answer("أضف المستويات أولاً.", show_alert=True)
        return
    rows = [[InlineKeyboardButton(text=lvl["name"], callback_data=f"dev:grplvl:{lvl['id']}")] for lvl in levels]
    rows.append([InlineKeyboardButton(text="❌ إلغاء", callback_data="dev:groups")])
    await state.set_state(DeveloperStates.adding_group_level)
    if callback.message:
        await callback.message.edit_text("1️⃣ اختر المستوى للمجموعة الجديدة:", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
    await callback.answer()


@router.callback_query(DeveloperStates.adding_group_level, F.data.startswith("dev:grplvl:"))
async def cb_dev_grp_lvl(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    lvl_id = int(callback.data.split(":")[2])
    depts = await db.fetchall("SELECT * FROM departments WHERE is_active = 1 ORDER BY code")
    if not depts:
        await callback.answer("أضف التخصصات أولاً.", show_alert=True)
        return
    await state.update_data(grp_level_id=lvl_id)
    await state.set_state(DeveloperStates.adding_group_dept)
    rows = [[InlineKeyboardButton(text=f"{d['code']} — {d['name']}", callback_data=f"dev:grpdept:{d['id']}")] for d in depts]
    rows.append([InlineKeyboardButton(text="❌ إلغاء", callback_data="dev:groups")])
    if callback.message:
        await callback.message.edit_text("2️⃣ اختر التخصص:", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
    await callback.answer()


@router.callback_query(DeveloperStates.adding_group_dept, F.data.startswith("dev:grpdept:"))
async def cb_dev_grp_dept(callback: CallbackQuery, state: FSMContext) -> None:
    dept_id = int(callback.data.split(":")[2])
    await state.update_data(grp_dept_id=dept_id)
    await state.set_state(DeveloperStates.adding_group_code)
    await state.update_data(prompt_message_id=callback.message.message_id if callback.message else None)
    if callback.message:
        await callback.message.edit_text("3️⃣ أرسل رمز المجموعة (مثال: CS2_G1 أو CS2F_G3):", reply_markup=cancel_kb("dev:groups"))
    await callback.answer()


@router.message(DeveloperStates.adding_group_code, F.chat.type == "private")
async def msg_dev_grp_code(message: Message, state: FSMContext, is_developer: bool) -> None:
    await delete_prompt_from_state(message.bot, state, message.chat.id)
    if not is_developer or not message.text:
        return
    ok, code = validate_code(message.text, "رمز المجموعة")
    if not ok:
        await message.answer(f"⚠️ {code}")
        return
    await state.update_data(grp_code=code)
    await state.set_state(DeveloperStates.adding_group_name)
    await message.answer("4️⃣ أرسل اسم المجموعة (مثال: المجموعة الأولى):", reply_markup=cancel_kb("dev:groups"))


@router.message(DeveloperStates.adding_group_name, F.chat.type == "private")
async def msg_dev_grp_name(message: Message, state: FSMContext, is_developer: bool) -> None:
    await delete_prompt_from_state(message.bot, state, message.chat.id)
    if not is_developer or not message.text:
        return
    await state.update_data(grp_name=message.text.strip())
    await state.set_state(DeveloperStates.adding_group_gender)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="👨 ذكور (male)", callback_data="dev:grpgen:male"),
                InlineKeyboardButton(text="👩 إناث (female)", callback_data="dev:grpgen:female"),
            ]
        ]
    )
    await message.answer("5️⃣ اختر جنس المجموعة:", reply_markup=kb)


@router.callback_query(DeveloperStates.adding_group_gender, F.data.startswith("dev:grpgen:"))
async def cb_dev_grp_gender(
    callback: CallbackQuery,
    state: FSMContext,
    db: Database,
    permissions: PermissionService,
) -> None:
    gender = normalize_gender(callback.data.split(":")[2]) or "male"
    data = await state.get_data()
    try:
        await db.execute(
            """
            INSERT INTO groups (level_id, department_id, code, name, gender, is_active, created_at)
            VALUES (?, ?, ?, ?, ?, 1, ?)
            """,
            (data["grp_level_id"], data["grp_dept_id"], data["grp_code"], data["grp_name"], gender, utc_now_iso()),
        )
        await permissions.log_admin_action(
            callback.from_user.id, callback.from_user.full_name or "", "add_group", "group", data["grp_code"], {"gender": gender}
        )
        msg = f"✅ تم إضافة المجموعة <b>{escape_html(data['grp_code'])}</b> بنجاح."
    except sqlite3.IntegrityError:
        msg = "⚠️ رمز المجموعة موجود مسبقاً."
    await state.clear()
    if callback.message:
        await callback.message.edit_text(msg, reply_markup=developer_panel_kb(), parse_mode="HTML")
    await callback.answer()


# -----------------------------------------------------------------------------
# 5. إدارة المسؤولين والبحث عن الطلاب
# -----------------------------------------------------------------------------
@router.callback_query(F.data.in_({"dev:officials", "dev:search"}))
async def cb_dev_search_prompt(callback: CallbackQuery, state: FSMContext, is_developer: bool) -> None:
    if not _dev_only_guard(is_developer):
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    await state.set_state(DeveloperStates.searching_student)
    await state.update_data(prompt_message_id=callback.message.message_id if callback.message else None)
    if callback.message:
        await callback.message.edit_text(
            "🔎 <b>البحث عن طالب / مسؤول</b>\n\n"
            "أرسل الاسم أو الرقم الأكاديمي أو Telegram ID للبحث وعرض البطاقة:",
            reply_markup=cancel_kb("dev:panel"),
            parse_mode="HTML",
        )
    await callback.answer()


@router.message(DeveloperStates.searching_student, F.chat.type == "private")
async def msg_dev_search_student(
    message: Message,
    state: FSMContext,
    is_developer: bool,
    registration: RegistrationService,
) -> None:
    await delete_prompt_from_state(message.bot, state, message.chat.id)
    if not is_developer or not message.text:
        return
    matches = await registration.search_users(message.text.strip(), limit=10)
    await state.clear()
    if not matches:
        await message.answer("❌ لم يتم العثور على أي مستخدم مطابق.", reply_markup=developer_panel_kb())
        return
    if len(matches) == 1:
        card = await registration.get_user_role_card(int(matches[0]["id"]))
        if card:
            text, has_active = format_student_card(card)
            await message.answer(text, reply_markup=student_card_kb(int(matches[0]["id"]), has_active), parse_mode="HTML")
        return
    rows = [
        [
            InlineKeyboardButton(
                text=f"👤 {u.get('full_name') or u['telegram_id']} ({u.get('academic_id') or '—'})",
                callback_data=f"stu:card:{u['id']}",
            )
        ]
        for u in matches
    ]
    rows.append(nav_row(back_cb="dev:panel", include_home=False))
    await message.answer("اختر الطالب من النتائج:", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))




@router.callback_query(F.data.startswith("stu:card:"))
async def cb_dev_student_card(
    callback: CallbackQuery,
    is_developer: bool,
    registration: RegistrationService,
) -> None:
    if not _dev_only_guard(is_developer):
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    uid = int(callback.data.split(":")[2])
    card = await registration.get_user_role_card(uid)
    if not card:
        await callback.answer("المستخدم غير موجود.", show_alert=True)
        return
    text, has_active = format_student_card(card)
    if callback.message:
        await callback.message.edit_text(text, reply_markup=student_card_kb(uid, has_active), parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data.startswith("stu:revoke:"))
async def cb_dev_student_revoke_prompt(
    callback: CallbackQuery,
    is_developer: bool,
) -> None:
    if not _dev_only_guard(is_developer):
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    uid = int(callback.data.split(":")[2])
    if callback.message:
        await callback.message.edit_text(
            "⚠️ <b>تأكيد إزالة الصفة</b>\n\nهل تريد إلغاء جميع الصفات النشطة لهذا المسؤول وتحرير المنصب؟",
            reply_markup=student_revoke_confirm_kb(uid),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data.startswith("stu:revoke_ok:"))
async def cb_dev_student_revoke_confirm(
    callback: CallbackQuery,
    is_developer: bool,
    registration: RegistrationService,
) -> None:
    if not _dev_only_guard(is_developer):
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    uid = int(callback.data.split(":")[2])
    revoked_count = await registration.revoke_user_roles(
        target_user_id=uid,
        actor_telegram_id=callback.from_user.id,
        reason="إزالة الصفة من لوحة المطور",
    )
    if callback.message:
        await callback.message.edit_text(
            f"✅ تم إلغاء <b>{revoked_count}</b> صفة نشطة وتحرير المنصب بنجاح.",
            reply_markup=developer_panel_kb(),
            parse_mode="HTML",
        )
    await callback.answer("تمت إزالة الصفة")


# -----------------------------------------------------------------------------
# 6. إدارة الجهات الإدارية والصفات
# -----------------------------------------------------------------------------
@router.callback_query(F.data == "dev:orgs")
async def cb_dev_orgs(callback: CallbackQuery, db: Database, is_developer: bool) -> None:
    if not _dev_only_guard(is_developer):
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    orgs = await db.fetchall("SELECT * FROM organizations ORDER BY sort_order, id")
    if callback.message:
        await callback.message.edit_text(
            "🏢 <b>إدارة الجهات والصفات (الملتقى والكلية)</b>\nاختر جهة لإضافة/تعديل صفاتها ومسؤوليها، أو أنشئ جهة جديدة (تظهر تلقائياً ضمن تبويب ملتقى الطالب الجامعي):",
            reply_markup=manage_orgs_kb(orgs),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data == "dev:org_add")
async def cb_dev_org_add(callback: CallbackQuery, state: FSMContext, is_developer: bool) -> None:
    if not _dev_only_guard(is_developer):
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    await state.set_state(DeveloperStates.adding_org_code)
    await state.update_data(prompt_message_id=callback.message.message_id if callback.message else None)
    if callback.message:
        await callback.message.edit_text("➕ أرسل رمز الجهة بالإنجليزية (مثال: college_admin):", reply_markup=cancel_kb("dev:orgs"))
    await callback.answer()


@router.message(DeveloperStates.adding_org_code, F.chat.type == "private")
async def msg_dev_org_code(message: Message, state: FSMContext, is_developer: bool) -> None:
    await delete_prompt_from_state(message.bot, state, message.chat.id)
    if not is_developer or not message.text:
        return
    ok, code = validate_code(message.text, "رمز الجهة")
    if not ok:
        await message.answer(f"⚠️ {code}")
        return
    await state.update_data(org_code=code.lower())
    await state.set_state(DeveloperStates.adding_org_name)
    await message.answer("✏️ أرسل اسم الجهة بالعربية (مثال: إدارة الكلية):", reply_markup=cancel_kb("dev:orgs"))


@router.message(DeveloperStates.adding_org_name, F.chat.type == "private")
async def msg_dev_org_name(
    message: Message,
    state: FSMContext,
    db: Database,
    is_developer: bool,
    permissions: PermissionService,
) -> None:
    await delete_prompt_from_state(message.bot, state, message.chat.id)
    if not is_developer or not message.text:
        return
    data = await state.get_data()
    name = message.text.strip()
    try:
        await db.execute(
            "INSERT INTO organizations (code, name, is_active, created_at) VALUES (?, ?, 1, ?)",
            (data["org_code"], name, utc_now_iso()),
        )
        await permissions.log_admin_action(
            message.from_user.id, message.from_user.full_name or "", "add_organization", "organization", data["org_code"], {"name": name}
        )
        msg = f"✅ تم إنشاء الجهة <b>{escape_html(name)}</b> بنجاح."
    except sqlite3.IntegrityError:
        msg = "⚠️ رمز الجهة موجود مسبقاً."
    await state.clear()
    await message.answer(msg, reply_markup=developer_panel_kb(), parse_mode="HTML")


@router.callback_query(F.data.startswith("dev:org_view:"))
async def cb_dev_org_view(callback: CallbackQuery, db: Database, is_developer: bool) -> None:
    if not _dev_only_guard(is_developer):
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    org_id = int(callback.data.split(":")[2])
    org = await db.fetchone("SELECT * FROM organizations WHERE id = ?", (org_id,))
    if not org:
        await callback.answer("الجهة غير موجودة.", show_alert=True)
        return
    roles = await db.fetchall("SELECT * FROM organization_roles WHERE organization_id = ? ORDER BY sort_order, id", (org_id,))
    if callback.message:
        await callback.message.edit_text(
            f"🏢 <b>{escape_html(org['name'])}</b>\nالصفات المرتبطة بالجهة:",
            reply_markup=org_detail_kb(org_id, roles, bool(org["is_active"])),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data.startswith("dev:org_toggle:"))
async def cb_dev_org_toggle(callback: CallbackQuery, db: Database, is_developer: bool) -> None:
    if not _dev_only_guard(is_developer):
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    org_id = int(callback.data.split(":")[2])
    await db.execute("UPDATE organizations SET is_active = CASE WHEN is_active = 1 THEN 0 ELSE 1 END WHERE id = ?", (org_id,))
    org = await db.fetchone("SELECT * FROM organizations WHERE id = ?", (org_id,))
    roles = await db.fetchall("SELECT * FROM organization_roles WHERE organization_id = ? ORDER BY sort_order, id", (org_id,))
    if callback.message and org:
        await callback.message.edit_reply_markup(reply_markup=org_detail_kb(org_id, roles, bool(org["is_active"])))
    await callback.answer("تم تحديث حالة الجهة")


@router.callback_query(F.data.startswith("dev:orole_add:"))
async def cb_dev_orole_add(callback: CallbackQuery, state: FSMContext, is_developer: bool) -> None:
    if not _dev_only_guard(is_developer):
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    org_id = int(callback.data.split(":")[2])
    await state.set_state(DeveloperStates.adding_orole_name)
    await state.update_data(prompt_message_id=callback.message.message_id if callback.message else None)
    await state.update_data(target_org_id=org_id)
    if callback.message:
        await callback.message.edit_text("➕ أرسل اسم الصفة الجديدة (مثال: رئيس الملتقى أو مسؤول الأنشطة):", reply_markup=cancel_kb(f"dev:org_view:{org_id}"))
    await callback.answer()


@router.message(DeveloperStates.adding_orole_name, F.chat.type == "private")
async def msg_dev_orole_name(message: Message, state: FSMContext, is_developer: bool) -> None:
    await delete_prompt_from_state(message.bot, state, message.chat.id)
    if not is_developer or not message.text:
        return
    await state.update_data(orole_name=message.text.strip())
    await state.set_state(DeveloperStates.adding_orole_multi)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="👤 مسؤول واحد فقط", callback_data="dev:orole_m:0"),
                InlineKeyboardButton(text="👥 عدة مسؤولين", callback_data="dev:orole_m:1"),
            ]
        ]
    )
    await message.answer("هل يمكن تعيين أكثر من مسؤول لهذه الصفة؟", reply_markup=kb)


@router.callback_query(DeveloperStates.adding_orole_multi, F.data.startswith("dev:orole_m:"))
async def cb_dev_orole_multi(
    callback: CallbackQuery,
    state: FSMContext,
    db: Database,
    permissions: PermissionService,
) -> None:
    allow_multi = int(callback.data.split(":")[2])
    data = await state.get_data()
    org_id = int(data["target_org_id"])
    try:
        await db.execute(
            """
            INSERT INTO organization_roles (organization_id, name, allow_multiple, is_active, created_at)
            VALUES (?, ?, ?, 1, ?)
            """,
            (org_id, data["orole_name"], allow_multi, utc_now_iso()),
        )
        await permissions.log_admin_action(
            callback.from_user.id, callback.from_user.full_name or "", "add_org_role", "organization", str(org_id), {"name": data["orole_name"]}
        )
        msg = f"✅ تم إضافة الصفة <b>{escape_html(data['orole_name'])}</b>."
    except sqlite3.IntegrityError:
        msg = "⚠️ هذه الصفة موجودة بالفعل في هذه الجهة."
    await state.clear()
    if callback.message:
        await callback.message.edit_text(msg, reply_markup=developer_panel_kb(), parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data.startswith("dev:orole_view:"))
async def cb_dev_orole_view(
    callback: CallbackQuery,
    db: Database,
    is_developer: bool,
    permissions: PermissionService,
) -> None:
    if not _dev_only_guard(is_developer):
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    role_id = int(callback.data.split(":")[2])
    role = await db.fetchone("SELECT * FROM organization_roles WHERE id = ?", (role_id,))
    if not role:
        await callback.answer("الصفة غير موجودة.", show_alert=True)
        return
    holders = await permissions.get_organization_role_holders(role_id)
    holders_text = (
        "\n".join(f"• {escape_html(h['full_name'] or 'بدون اسم')} (<code>{h['telegram_id']}</code>)" for h in holders)
        if holders
        else "• لا يوجد مسؤول معيّن حالياً."
    )
    multi_txt = "متعدد المسؤولين" if role["allow_multiple"] else "مسؤول واحد فقط"
    text = (
        f"🪪 <b>{escape_html(role['name'])}</b> ({multi_txt})\n\n"
        f"<b>المعيّنون حالياً:</b>\n{holders_text}"
    )
    if callback.message:
        await callback.message.edit_text(
            text,
            reply_markup=org_role_detail_kb(int(role["organization_id"]), role_id, bool(role["is_active"])),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data.startswith("dev:orole_toggle:"))
async def cb_dev_orole_toggle(callback: CallbackQuery, db: Database, is_developer: bool) -> None:
    if not _dev_only_guard(is_developer):
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    role_id = int(callback.data.split(":")[2])
    await db.execute("UPDATE organization_roles SET is_active = CASE WHEN is_active = 1 THEN 0 ELSE 1 END WHERE id = ?", (role_id,))
    role = await db.fetchone("SELECT * FROM organization_roles WHERE id = ?", (role_id,))
    if callback.message and role:
        await callback.message.edit_reply_markup(
            reply_markup=org_role_detail_kb(int(role["organization_id"]), role_id, bool(role["is_active"]))
        )
    await callback.answer("تم تحديث حالة الصفة")


@router.callback_query(F.data.startswith("dev:orole_clear:"))
async def cb_dev_orole_clear(
    callback: CallbackQuery,
    db: Database,
    is_developer: bool,
    permissions: PermissionService,
) -> None:
    if not _dev_only_guard(is_developer):
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    role_id = int(callback.data.split(":")[2])
    await db.execute(
        "UPDATE role_assignments SET is_active = 0, revoked_by_telegram_id = ?, revoked_at = ? WHERE organization_role_id = ? AND is_active = 1",
        (callback.from_user.id, utc_now_iso(), role_id),
    )
    await permissions.log_admin_action(
        callback.from_user.id, callback.from_user.full_name or "", "clear_org_role_holders", "org_role", str(role_id)
    )
    await callback.answer("تم إلغاء تعيين المسؤولين مع حفظ السجل ✅", show_alert=True)


@router.callback_query(F.data.startswith("dev:orole_assign:"))
async def cb_dev_orole_assign(callback: CallbackQuery, state: FSMContext, is_developer: bool) -> None:
    if not _dev_only_guard(is_developer):
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    role_id = int(callback.data.split(":")[2])
    await state.set_state(DeveloperStates.assigning_orole_tg_id)
    await state.update_data(prompt_message_id=callback.message.message_id if callback.message else None)
    await state.update_data(assign_orole_id=role_id)
    if callback.message:
        await callback.message.edit_text(
            "👤 أرسل <b>Telegram ID</b> للمسؤول المراد ربطه بهذه الصفة:",
            reply_markup=cancel_kb(f"dev:orole_view:{role_id}"),
            parse_mode="HTML",
        )
    await callback.answer()


@router.message(DeveloperStates.assigning_orole_tg_id, F.chat.type == "private")
async def msg_dev_orole_assign(
    message: Message,
    state: FSMContext,
    db: Database,
    is_developer: bool,
    permissions: PermissionService,
) -> None:
    await delete_prompt_from_state(message.bot, state, message.chat.id)
    if not is_developer or not message.text:
        return
    tg_id = parse_telegram_id(message.text)
    if tg_id is None:
        await message.answer("⚠️ يرجى إرسال معرف Telegram ID رقمي صحيح.")
        return

    data = await state.get_data()
    role_id = int(data["assign_orole_id"])
    role = await db.fetchone("SELECT * FROM organization_roles WHERE id = ?", (role_id,))
    if not role:
        await state.clear()
        await message.answer("الصفة غير موجودة.")
        return

    user = await permissions.get_or_create_user(tg_id, full_name=f"مسؤول {tg_id}")
    is_single = 0 if role["allow_multiple"] else 1
    now = utc_now_iso()
    try:
        async with db.transaction(immediate=True) as tx:
            if is_single:
                await tx.execute(
                    "UPDATE role_assignments SET is_active = 0, revoked_by_telegram_id = ?, revoked_at = ? WHERE organization_role_id = ? AND is_active = 1",
                    (message.from_user.id, now, role_id),
                )
            await tx.execute(
                """
                INSERT INTO role_assignments
                (organization_role_id, user_id, is_single_holder, is_active, assigned_by_telegram_id, assigned_at)
                VALUES (?, ?, ?, 1, ?, ?)
                """,
                (role_id, user["id"], is_single, message.from_user.id, now),
            )
        await permissions.log_admin_action(
            message.from_user.id, message.from_user.full_name or "", "assign_org_role", "org_role", str(role_id), {"telegram_id": tg_id}
        )
        msg = f"✅ تم ربط الحساب <code>{tg_id}</code> بصفة <b>{escape_html(role['name'])}</b> بنجاح."
    except sqlite3.IntegrityError:
        msg = "⚠️ هذا المستخدم معيّن بالفعل في هذه الصفة."

    await state.clear()
    await message.answer(msg, reply_markup=developer_panel_kb(), parse_mode="HTML")


# -----------------------------------------------------------------------------
# 7. طلبات التسجيل المعلقة + الإحصائيات + السجل
# -----------------------------------------------------------------------------
@router.callback_query(F.data == "dev:requests")
async def cb_dev_pending_requests(callback: CallbackQuery, db: Database, is_developer: bool) -> None:
    if not _dev_only_guard(is_developer):
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    reqs = await db.fetchall(
        """
        SELECT rr.*, u.telegram_id, r.name_ar AS role_name_ar, l.name AS level_name,
               d.code AS department_code, d.name AS department_name, g.code AS group_code
        FROM registration_requests rr
        JOIN users u ON u.id = rr.user_id
        JOIN roles r ON r.id = rr.role_id
        JOIN levels l ON l.id = rr.level_id
        JOIN departments d ON d.id = rr.department_id
        LEFT JOIN groups g ON g.id = rr.group_id
        WHERE rr.status = 'pending'
        ORDER BY rr.created_at ASC
        LIMIT 5
        """
    )
    if not reqs:
        if callback.message:
            await callback.message.edit_text(
                "📥 <b>طلبات التسجيل المعلقة</b>\n\nلا توجد طلبات معلقة حالياً.",
                reply_markup=developer_panel_kb(),
                parse_mode="HTML",
            )
        await callback.answer()
        return

    if callback.message:
        await callback.message.edit_text(f"📥 يتم عرض أقدم {len(reqs)} طلبات معلقة أدناه:")
        for rq in reqs:
            await callback.message.answer(
                format_request_card(rq),
                reply_markup=approval_kb(int(rq["id"])),
                parse_mode="HTML",
            )
    await callback.answer()



@router.callback_query(F.data == "dev:stats")
async def cb_dev_stats(
    callback: CallbackQuery,
    db: Database,
    is_developer: bool,
    backup_service: BackupService,
) -> None:
    if not _dev_only_guard(is_developer):
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    users_c = (await db.fetchone("SELECT COUNT(*) AS c FROM users"))["c"]
    officials_c = (await db.fetchone("SELECT COUNT(*) AS c FROM user_roles WHERE is_active = 1"))["c"]
    org_holders_c = (await db.fetchone("SELECT COUNT(*) AS c FROM role_assignments WHERE is_active = 1"))["c"]
    pending_c = (await db.fetchone("SELECT COUNT(*) AS c FROM registration_requests WHERE status = 'pending'"))["c"]
    convs_c = (await db.fetchone("SELECT COUNT(*) AS c FROM conversations"))["c"]
    msgs_c = (await db.fetchone("SELECT COUNT(*) AS c FROM messages"))["c"]
    failed_del = (await db.fetchone("SELECT COUNT(*) AS c FROM message_mappings WHERE delivered = 0"))["c"]
    storage = backup_service.get_storage_stats()

    text = (
        "📈 <b>إحصائيات النظام</b>\n\n"
        f"• إجمالي المستخدمين: <b>{users_c}</b>\n"
        f"• مسؤولو الدفعات المعتمدون: <b>{officials_c}</b>\n"
        f"• مسؤولو جهات الكلية: <b>{org_holders_c}</b>\n"
        f"• طلبات التسجيل المعلقة: <b>{pending_c}</b>\n"
        f"• إجمالي المحادثات: <b>{convs_c}</b>\n"
        f"• إجمالي الرسائل: <b>{msgs_c}</b>\n"
        f"• تسليمات غير مكتملة: <b>{failed_del}</b>\n"
        "\n"
        f"💾 حجم القاعدة: <b>{storage['db_size_mb']} MB</b> | النسخ المحفوظة: <b>{storage['backups_count']}</b> ({storage['backups_size_mb']} MB)"
    )
    if callback.message:
        await callback.message.edit_text(text, reply_markup=developer_panel_kb(), parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "dev:logs")
async def cb_dev_logs(
    callback: CallbackQuery,
    db: Database,
    is_developer: bool,
    permissions: PermissionService,
) -> None:
    if not _dev_only_guard(is_developer):
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    college = await permissions.get_college()
    tz_name = college.get("timezone", "Asia/Aden")
    logs = await db.fetchall("SELECT * FROM admin_logs ORDER BY id DESC LIMIT 15")
    if not logs:
        text = "📜 <b>سجل العمليات الإدارية</b>\n\nلا توجد عمليات مسجلة بعد."
    else:
        lines = ["📜 <b>آخر 15 عملية إدارية:</b>\n"]
        for lg in logs:
            dt = format_local(lg["created_at"], tz_name)
            lines.append(
                f"• <code>{escape_html(lg['action'])}</code> — {escape_html(lg['actor_name'] or lg['actor_telegram_id'])}\n"
                f"  📅 {escape_html(dt)}"
            )
        text = "\n".join(lines)
    if callback.message:
        await callback.message.edit_text(text, reply_markup=developer_panel_kb(), parse_mode="HTML")
    await callback.answer()


# -----------------------------------------------------------------------------
# 13. إدارة النسخ الاحتياطي اليدوي (بدون أي جدولة تلقائية)
# -----------------------------------------------------------------------------
@router.callback_query(F.data == "dev:backups")
async def cb_backups_menu(
    callback: CallbackQuery,
    is_developer: bool,
    backup_service: BackupService,
) -> None:
    if not _dev_only_guard(is_developer):
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    st = backup_service.get_storage_stats()
    warn = "\n⚠️ <b>تنبيه: مساحة التخزين تقترب من الحد المتاح!</b>" if st["low_space_warning"] else ""
    text = (
        "💾 <b>إدارة النسخ الاحتياطي اليدوي</b>\n\n"
        "<i>ملاحظة: لا توجد نسخ احتياطية دورية تلقائية؛ تتم جميع النسخ يدوياً عند طلبك فقط.</i>\n\n"
        f"• حجم قاعدة البيانات: <b>{st['db_size_mb']} MB</b>\n"
        f"• النسخ المحفوظة: <b>{st['backups_count']}</b> ({st['backups_size_mb']} MB)\n"
        f"• المساحة الحرة على القرص: <b>{st['disk_free_mb']} MB</b> ({st['disk_free_percent']}%){warn}"
    )
    if callback.message:
        await callback.message.edit_text(text, reply_markup=backup_menu_kb(), parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "bkp:create")
async def cb_backup_create(
    callback: CallbackQuery,
    is_developer: bool,
    backup_service: BackupService,
) -> None:
    if not _dev_only_guard(is_developer):
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    await callback.answer("جارٍ إنشاء النسخة الاحتياطية الآمنة...")
    dest = await backup_service.create_manual_backup(
        actor_telegram_id=callback.from_user.id,
        actor_name=callback.from_user.full_name or str(callback.from_user.id),
    )
    size_kb = round(dest.stat().st_size / 1024, 1)
    if callback.message:
        await callback.message.answer_document(
            document=FSInputFile(str(dest), filename=dest.name),
            caption=(
                "✅ <b>تم إنشاء النسخة الاحتياطية بنجاح (SQLite Online Backup API)</b>\n"
                f"• الملف: <code>{escape_html(dest.name)}</code>\n"
                f"• الحجم: <b>{size_kb} KB</b>\n"
                "تم حفظها داخل مجلد <code>data/backups</code> وإرسال نسخة لك للاحتفاظ بها خارج الاستضافة."
            ),
            parse_mode="HTML",
        )


@router.callback_query(F.data == "bkp:check")
async def cb_backup_check(
    callback: CallbackQuery,
    is_developer: bool,
    backup_service: BackupService,
) -> None:
    if not _dev_only_guard(is_developer):
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    res = await backup_service.run_integrity_check()
    if res["ok"]:
        text = "✅ <b>نتيجة فحص سلامة قاعدة البيانات (PRAGMA integrity_check):</b>\nسليمة تماماً (<code>ok</code>)."
    else:
        text = (
            "⚠️ <b>تحذير: تم اكتشاف مشكلة في سلامة قاعدة البيانات!</b>\n"
            f"التفاصيل: <code>{escape_html('; '.join(res['results'][:5]))}</code>\n\n"
            "ينصح بإنشاء نسخة من الملف الحالي قبل أي محاولة إصلاح."
        )
    if callback.message:
        await callback.message.edit_text(text, reply_markup=backup_menu_kb(), parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "bkp:list")
async def cb_backup_list(
    callback: CallbackQuery,
    is_developer: bool,
    backup_service: BackupService,
) -> None:
    if not _dev_only_guard(is_developer):
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    backups = backup_service.list_backups()
    if not backups:
        if callback.message:
            await callback.message.edit_text("لا توجد نسخ احتياطية محفوظة في المجلد حالياً.", reply_markup=backup_menu_kb())
        await callback.answer()
        return
    rows = [
        [
            InlineKeyboardButton(
                text=f"🗑 حذف {b['name']} ({b['size_kb']} KB)",
                callback_data=f"bkp:del:{b['name']}",
            )
        ]
        for b in backups[:15]
    ]
    rows.append(nav_row(back_cb="dev:backups", include_home=False))
    if callback.message:
        await callback.message.edit_text(
            "🗑 <b>إدارة النسخ المحفوظة</b>\nاضغط على أي نسخة لحذفها يدوياً:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data.startswith("bkp:del:"))
async def cb_backup_del_prompt(callback: CallbackQuery, is_developer: bool) -> None:
    if not _dev_only_guard(is_developer):
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    fname = callback.data.split(":", 2)[2]
    if callback.message:
        await callback.message.edit_text(
            f"⚠️ هل تؤكد حذف النسخة الاحتياطية <code>{escape_html(fname)}</code> نهائياً؟",
            reply_markup=confirm_cancel_kb(f"bkp:del_ok:{fname}", "bkp:list", "✅ تأكيد الحذف"),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data.startswith("bkp:del_ok:"))
async def cb_backup_del_ok(
    callback: CallbackQuery,
    is_developer: bool,
    backup_service: BackupService,
) -> None:
    if not _dev_only_guard(is_developer):
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    fname = callback.data.split(":", 2)[2]
    deleted = backup_service.delete_backup_file(fname)
    await callback.answer("تم حذف النسخة ✅" if deleted else "الملف غير موجود.", show_alert=True)
    if callback.message:
        await callback.message.edit_text("تم تحديث قائمة النسخ الاحتياطية.", reply_markup=backup_menu_kb())


@router.callback_query(F.data == "bkp:restore")
async def cb_backup_restore_prompt(
    callback: CallbackQuery,
    state: FSMContext,
    is_developer: bool,
) -> None:
    if not _dev_only_guard(is_developer):
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    await state.set_state(DeveloperStates.waiting_backup_file)
    await state.update_data(prompt_message_id=callback.message.message_id if callback.message else None)
    if callback.message:
        await callback.message.edit_text(
            "♻️ <b>استعادة نسخة احتياطية</b>\n\n"
            "أرسل ملف النسخة الاحتياطية (<code>.db</code>) الآن.\n"
            "سيتم التحقق من سلامة الملف وتوافق الإصدار قبل الاستبدال.",
            reply_markup=cancel_kb("dev:backups"),
            parse_mode="HTML",
        )
    await callback.answer()


@router.message(DeveloperStates.waiting_backup_file, F.chat.type == "private")
async def msg_backup_file(
    message: Message,
    state: FSMContext,
    bot: Bot,
    is_developer: bool,
    settings: Settings,
    backup_service: BackupService,
) -> None:
    await delete_prompt_from_state(message.bot, state, message.chat.id)
    if not is_developer:
        await state.clear()
        return
    if not message.document or not (message.document.file_name or "").lower().endswith(".db"):
        await message.answer("⚠️ يرجى إرسال ملف قاعدة بيانات SQLite بامتداد <code>.db</code>.", parse_mode="HTML")
        return

    tmp_path = settings.backups_dir / f"pending_restore_{message.from_user.id}_{message.message_id}.db"
    await bot.download(message.document, destination=str(tmp_path))

    val = backup_service.validate_backup_file(tmp_path)
    if not val.ok:
        tmp_path.unlink(missing_ok=True)
        await state.clear()
        await message.answer(f"❌ <b>فشل التحقق من النسخة:</b>\n{escape_html(val.message)}", reply_markup=backup_menu_kb(), parse_mode="HTML")
        return

    await state.set_state(DeveloperStates.confirming_backup_restore)
    await state.update_data(restore_file_path=str(tmp_path))
    size_kb = round(val.size_bytes / 1024, 1)
    await message.answer(
        "✅ <b>الملف سليم ومتوافق مع المشروع:</b>\n\n"
        f"• الحجم: <b>{size_kb} KB</b>\n"
        f"• إصدار قاعدة البيانات: <b>v{val.schema_version}</b>\n"
        f"• تاريخ التعديل: <code>{escape_html(val.modified_utc)}</code>\n\n"
        "⚠️ سيتم إيقاف الكتابة مؤقتاً واستبدال قاعدة البيانات الحالية مع الاحتفاظ بنسخة أمان تلقائية للتراجع عند أي خطأ.\n"
        "هل تؤكد تنفيذ الاستعادة الآن؟",
        reply_markup=confirm_cancel_kb("bkp:restore_ok", "bkp:restore_cancel", "✅ تأكيد الاستعادة الآن"),
        parse_mode="HTML",
    )


@router.callback_query(DeveloperStates.confirming_backup_restore, F.data == "bkp:restore_cancel")
async def cb_backup_restore_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    p = data.get("restore_file_path")
    if p and Path(p).exists():
        Path(p).unlink()
    await state.clear()
    if callback.message:
        await callback.message.edit_text("تم إلغاء عملية الاستعادة.", reply_markup=backup_menu_kb())
    await callback.answer()


@router.callback_query(DeveloperStates.confirming_backup_restore, F.data == "bkp:restore_ok")
async def cb_backup_restore_ok(
    callback: CallbackQuery,
    state: FSMContext,
    is_developer: bool,
    backup_service: BackupService,
) -> None:
    if not _dev_only_guard(is_developer):
        await callback.answer("للمطور فقط.", show_alert=True)
        return
    data = await state.get_data()
    p = Path(str(data.get("restore_file_path", "")))
    await state.clear()
    if not p.exists():
        await callback.answer("الملف المؤقت غير موجود.", show_alert=True)
        return

    res = await backup_service.restore_backup(
        backup_file=p,
        actor_telegram_id=callback.from_user.id,
        actor_name=callback.from_user.full_name or str(callback.from_user.id),
    )
    p.unlink(missing_ok=True)
    if callback.message:
        icon = "✅" if res.ok else "❌"
        await callback.message.edit_text(f"{icon} {escape_html(res.message)}", reply_markup=backup_menu_kb(), parse_mode="HTML")
    await callback.answer()


# =============================================================================
# إرسال رسالة جماعية لجميع المسؤولين المعتمدين في كافة المستويات الدراسية
# =============================================================================
@router.callback_query(F.data == "dev:broadcast_all")
async def cb_dev_broadcast_all_prompt(
    callback: CallbackQuery,
    db: Database,
    db_user: Dict[str, Any],
    is_developer: bool,
) -> None:
    if not is_developer:
        await callback.answer("للمطور فقط.", show_alert=True)
        return

    rows = await db.fetchall(
        """
        SELECT DISTINCT u.id AS user_id, l.level_number, l.name AS level_name
        FROM user_roles ur
        JOIN users u ON u.id = ur.user_id
        JOIN levels l ON l.id = ur.level_id
        WHERE ur.is_active = 1 AND u.id != ?
        ORDER BY l.level_number
        """,
        (int(db_user["id"]),),
    )
    unique_ids = sorted({int(r["user_id"]) for r in rows})
    if not unique_ids:
        await callback.answer("لا يوجد مسؤولون معتمدون في المستويات حالياً.", show_alert=True)
        return

    per_level: Dict[str, int] = {}
    seen_per_lvl: set[tuple[str, int]] = set()
    for r in rows:
        lvl_name = str(r["level_name"])
        uid = int(r["user_id"])
        if (lvl_name, uid) not in seen_per_lvl:
            seen_per_lvl.add((lvl_name, uid))
            per_level[lvl_name] = per_level.get(lvl_name, 0) + 1

    breakdown = "\n".join(f"• {escape_html(k)}: <b>{v}</b> مسؤول" for k, v in per_level.items())
    if callback.message:
        await show_or_edit_from_callback(
            callback,
            db,
            "📢 <b>إرسال رسالة لجميع مسؤولي المستويات</b>\n\n"
            f"إجمالي المستلمين المعتمدين: <b>{len(unique_ids)}</b>\n"
            f"{breakdown}\n\n"
            "هل تريد المتابعة وإرسال الرسالة؟",
            reply_markup=confirm_cancel_kb("dev:broadcast_all_ok", "dev:panel", "✅ متابعة وإرسال الرسالة"),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data == "dev:broadcast_all_ok")
async def cb_dev_broadcast_all_confirmed(
    callback: CallbackQuery,
    state: FSMContext,
    db: Database,
    db_user: Dict[str, Any],
    is_developer: bool,
) -> None:
    if not is_developer:
        await callback.answer("للمطور فقط.", show_alert=True)
        return

    rows = await db.fetchall(
        """
        SELECT DISTINCT u.id AS user_id
        FROM user_roles ur
        JOIN users u ON u.id = ur.user_id
        WHERE ur.is_active = 1 AND u.id != ?
        """,
        (int(db_user["id"]),),
    )
    recipient_ids = [int(r["user_id"]) for r in rows]
    if not recipient_ids:
        await callback.answer("لا يوجد مسؤولون معتمدون في المستويات حالياً.", show_alert=True)
        return

    await state.set_state(MessagingStates.waiting_message)
    await state.update_data(
        target_type="broadcast",
        broadcast_scope="all_levels",
        target_ref_id=None,
        target_label=f"جميع مسؤولي المستويات ({len(recipient_ids)} مسؤولاً)",
        recipient_user_ids=recipient_ids,
        target_org_id=None,
        category=None,
        prompt_message_id=callback.message.message_id if callback.message else None,
    )
    if callback.message:
        await callback.message.edit_text(
            f"📢 <b>الإرسال الشامل لجميع مسؤولي المستويات ({len(recipient_ids)} مستلم)</b>\n\n"
            "أرسل رسالتك الآن (نص، صورة، فيديو، ملف، صوت أو ألبوم):",
            reply_markup=cancel_kb("dev:panel"),
            parse_mode="HTML",
        )
    await callback.answer()
