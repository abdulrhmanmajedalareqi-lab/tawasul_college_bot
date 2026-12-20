"""
معالج قسم "مسؤولي الكلية":
- يستبعد المستخدم نفسه من جهات المراسلة لمنع مراسلة النفس.
- يعرض الصفات فقط حفاظاً على الخصوصية التامة بين المسؤولين.
"""

from __future__ import annotations

from typing import Any, Dict

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery

from database.db import Database
from handlers.states import MessagingStates
from keyboards.common import cancel_kb
from keyboards.messaging import (
    cohort_targets_kb,
    college_level_depts_kb,
    college_menu_kb,
    forum_menu_kb,
    org_roles_kb,
    report_categories_kb,
)
from services.permission_service import PermissionService
from utils.ui_helpers import show_or_edit_from_callback
from utils.validators import escape_html


router = Router(name="college_admins")

REPORT_CAT_LABELS = {
    "tech": "مشكلة تقنية",
    "account": "مشكلة في الحساب",
    "suggestion": "اقتراح تطوير",
    "other": "بلاغ آخر",
}


@router.callback_query(F.data == "menu:college")
async def cb_college_menu(
    callback: CallbackQuery,
    db: Database,
    is_approved: bool,
    is_developer: bool,
) -> None:
    if not (is_approved or is_developer):
        await callback.answer("هذا القسم متاح للمسؤولين المعتمدين فقط.", show_alert=True)
        return

    levels = await db.fetchall("SELECT * FROM levels WHERE is_active = 1 ORDER BY level_number")
    if not levels:
        await callback.answer("لا توجد مستويات دراسية مفعّلة حالياً.", show_alert=True)
        return

    if callback.message:
        await callback.message.edit_text(
            "🏛 <b>مسؤولي الكلية</b>\n\nاختر المستوى الدراسي:",
            reply_markup=college_menu_kb(levels),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data == "menu:forum")
async def cb_forum_menu(
    callback: CallbackQuery,
    db: Database,
    is_approved: bool,
    is_developer: bool,
) -> None:
    if not (is_approved or is_developer):
        await callback.answer("هذا القسم متاح للمسؤولين المعتمدين فقط.", show_alert=True)
        return

    orgs = await db.fetchall("SELECT * FROM organizations WHERE is_active = 1 ORDER BY sort_order, id")

    if callback.message:
        await callback.message.edit_text(
            "🎓 <b>ملتقى الطالب الجامعي</b>\n\nاختر الجهة المطلوبة:",
            reply_markup=forum_menu_kb(orgs),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data.startswith("col:lvl:"))
async def cb_college_level(
    callback: CallbackQuery,
    db: Database,
    is_approved: bool,
    is_developer: bool,
) -> None:
    if not (is_approved or is_developer):
        await callback.answer("غير مصرح.", show_alert=True)
        return

    level_id = int(callback.data.split(":")[2])
    lvl = await db.fetchone("SELECT * FROM levels WHERE id = ? AND is_active = 1", (level_id,))
    if not lvl:
        await callback.answer("المستوى غير متاح.", show_alert=True)
        return

    depts = await db.fetchall(
        """
        SELECT DISTINCT d.*
        FROM departments d
        WHERE d.is_active = 1
          AND (
              EXISTS (SELECT 1 FROM groups g WHERE g.department_id = d.id AND g.level_id = ? AND g.is_active = 1)
              OR EXISTS (SELECT 1 FROM user_roles ur WHERE ur.department_id = d.id AND ur.level_id = ? AND ur.is_active = 1)
          )
        ORDER BY d.code
        """,
        (level_id, level_id),
    )
    if not depts:
        depts = await db.fetchall("SELECT * FROM departments WHERE is_active = 1 ORDER BY code")

    if not depts:
        await callback.answer("لا توجد تخصصات مسجلة لهذا المستوى حالياً.", show_alert=True)
        return

    if callback.message:
        await callback.message.edit_text(
            f"📚 <b>{escape_html(lvl['name'])}</b>\nاختر التخصص:",
            reply_markup=college_level_depts_kb(level_id, depts),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data.startswith("col:cohort:"))
async def cb_college_cohort_targets(
    callback: CallbackQuery,
    db: Database,
    db_user: Dict[str, Any],
    is_approved: bool,
    is_developer: bool,
    permissions: PermissionService,
) -> None:
    if not (is_approved or is_developer):
        await callback.answer("غير مصرح.", show_alert=True)
        return

    parts = callback.data.split(":")
    level_id, dept_id = int(parts[2]), int(parts[3])
    lvl = await db.fetchone("SELECT * FROM levels WHERE id = ?", (level_id,))
    dept = await db.fetchone("SELECT * FROM departments WHERE id = ?", (dept_id,))
    targets = await permissions.get_cohort_targets(
        level_id,
        dept_id,
        exclude_user_id=int(db_user["id"]),
    )

    if not targets:
        await callback.answer("لا يوجد مسؤولون آخرون معتمدون في هذه الدفعة حالياً.", show_alert=True)
        return

    if callback.message:
        await callback.message.edit_text(
            f"🎓 <b>مسؤولي دفعة {escape_html(dept['code'])}{lvl['level_number']}</b>\n"
            f"<i>{escape_html(dept['name'])} — {escape_html(lvl['name'])}</i>\n\n"
            "اختر الجهة التي تريد مراسلتها:",
            reply_markup=cohort_targets_kb(
                targets=targets,
                level_id=level_id,
                department_id=dept_id,
                back_cb=f"col:lvl:{level_id}",
            ),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data.startswith("col:org:"))
async def cb_college_org(
    callback: CallbackQuery,
    db: Database,
    db_user: Dict[str, Any],
    is_approved: bool,
    is_developer: bool,
) -> None:
    if not (is_approved or is_developer):
        await callback.answer("غير مصرح.", show_alert=True)
        return

    org_id = int(callback.data.split(":")[2])
    org = await db.fetchone("SELECT * FROM organizations WHERE id = ? AND is_active = 1", (org_id,))
    if not org:
        await callback.answer("هذه الجهة غير متاحة حالياً.", show_alert=True)
        return

    roles = await db.fetchall(
        """
        SELECT orl.*,
               (
                   SELECT COUNT(*) FROM role_assignments ra
                   WHERE ra.organization_role_id = orl.id AND ra.is_active = 1 AND ra.user_id != ?
               ) AS holders_count
        FROM organization_roles orl
        WHERE orl.organization_id = ? AND orl.is_active = 1
        ORDER BY orl.sort_order, orl.id
        """,
        (int(db_user["id"]), org_id),
    )
    if not roles:
        await callback.answer("لا توجد صفات مضافة لهذه الجهة بعد.", show_alert=True)
        return

    if callback.message:
        await callback.message.edit_text(
            f"🏛 <b>{escape_html(org['name'])}</b>\n\nاختر الصفة الإدارية التي تريد مراسلتها:",
            reply_markup=org_roles_kb(org_id, roles),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data.startswith("msg:or:"))
async def cb_select_org_role_target(
    callback: CallbackQuery,
    state: FSMContext,
    db: Database,
    db_user: Dict[str, Any],
    is_approved: bool,
    is_developer: bool,
    permissions: PermissionService,
) -> None:
    if not (is_approved or is_developer):
        await callback.answer("غير مصرح.", show_alert=True)
        return

    org_role_id = int(callback.data.split(":")[2])
    holders = await permissions.get_organization_role_holders(
        org_role_id,
        exclude_user_id=int(db_user["id"]),
    )
    if not holders:
        await callback.answer("لا يوجد مسؤول آخر معيّن لهذه الصفة حالياً.", show_alert=True)
        return

    role_name = holders[0]["role_name"]
    org_name = holders[0]["org_name"]
    org_id = int(holders[0]["organization_id"])
    label = f"{role_name} - {org_name}"

    prompt_id = None
    if callback.message:
        prompt_id = await show_or_edit_from_callback(
            callback,
            db,
            f"✉️ <b>إرسال رسالة إلى:</b> {escape_html(label)}\n\n"
            "أرسل رسالتك الآن (نص أو أي وسائط مدعومة):",
            reply_markup=cancel_kb("nav:cancel"),
            parse_mode="HTML",
        )
    await state.set_state(MessagingStates.waiting_message)
    await state.update_data(
        target_type="org_role",
        target_ref_id=org_role_id,
        target_label=label,
        recipient_user_ids=[int(h["user_id"]) for h in holders],
        target_org_id=org_id,
        category=None,
        prompt_message_id=prompt_id,
    )
    await callback.answer()


@router.callback_query(F.data == "col:bot_admin")
async def cb_bot_admin_menu(
    callback: CallbackQuery,
    db: Database,
    is_approved: bool,
    is_developer: bool,
) -> None:
    if not (is_approved or is_developer):
        await callback.answer("غير مصرح.", show_alert=True)
        return
    if callback.message:
        await show_or_edit_from_callback(
            callback,
            db,
            "🛠 <b>إدارة البوت (البلاغات والاقتراحات)</b>\n\nاختر تصنيف البلاغ:",
            reply_markup=report_categories_kb(),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data.startswith("msg:repcat:"))
async def cb_report_category(
    callback: CallbackQuery,
    state: FSMContext,
    db: Database,
    db_user: Dict[str, Any],
    is_approved: bool,
    is_developer: bool,
) -> None:
    if not (is_approved or is_developer):
        await callback.answer("غير مصرح.", show_alert=True)
        return

    cat_key = callback.data.split(":")[2]
    cat_label = REPORT_CAT_LABELS.get(cat_key, "بلاغ آخر")
    devs = await db.fetchall("SELECT id FROM users WHERE is_developer = 1 AND id != ?", (int(db_user["id"]),))
    if not devs:
        await callback.answer("لا يمكنك إرسال بلاغ لنفسك (أنت المطور الوحيد المسجل حالياً).", show_alert=True)
        return

    await state.set_state(MessagingStates.waiting_message)
    await state.update_data(
        target_type="bot_admin",
        target_ref_id=None,
        target_label=f"إدارة البوت ({cat_label})",
        recipient_user_ids=[int(d["id"]) for d in devs],
        target_org_id=None,
        category=cat_label,
        prompt_message_id=callback.message.message_id if callback.message else None,
    )
    if callback.message:
        await callback.message.edit_text(
            f"🛠 <b>إدارة البوت — {escape_html(cat_label)}</b>\n\n"
            "أرسل تفاصيل المشكلة أو الاقتراح الآن (يمكن إرفاق صور أو ملفات):",
            reply_markup=cancel_kb("nav:cancel"),
            parse_mode="HTML",
        )
    await callback.answer()
