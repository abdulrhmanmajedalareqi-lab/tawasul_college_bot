"""
معالج قسم "مسؤولي الدفعة":
- يستبعد المستخدم نفسه من القائمة لمنع مراسلة النفس.
- يعرض الصفات فقط دون أسماء أو أرقام أكاديمية حفاظاً على الخصوصية التامة.
"""

from __future__ import annotations

from typing import Any, Dict

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery

from database.db import Database
from handlers.states import MessagingStates
from keyboards.common import cancel_kb
from keyboards.messaging import broadcast_confirm_kb, cohort_targets_kb
from services.permission_service import PermissionService
from utils.ui_helpers import show_or_edit_from_callback
from utils.validators import escape_html


router = Router(name="representatives")


@router.callback_query(F.data == "menu:batch")
async def cb_batch_menu(
    callback: CallbackQuery,
    db_user: Dict[str, Any],
    is_approved: bool,
    is_developer: bool,
    permissions: PermissionService,
) -> None:
    if not (is_approved or is_developer):
        await callback.answer("هذا القسم متاح للمسؤولين المعتمدين فقط.", show_alert=True)
        return

    cohort = await permissions.get_user_primary_cohort(int(db_user["id"]))
    if not cohort:
        await callback.answer(
            "أنت معيّن في جهة على مستوى الكلية؛ استخدم قسم «مسؤولي الكلية» لاختيار أي دفعة.",
            show_alert=True,
        )
        return

    targets = await permissions.get_cohort_targets(
        cohort["level_id"],
        cohort["department_id"],
        exclude_user_id=int(db_user["id"]),
    )
    if not targets:
        await callback.answer("لا يوجد مسؤولون آخرون معتمدون في دفعتك حالياً.", show_alert=True)
        return

    title = (
        f"👥 <b>مسؤولي الدفعة — {escape_html(cohort['department_code'])}{cohort['level_number']}</b>\n"
        f"<i>{escape_html(cohort['department_name'])} | {escape_html(cohort['level_name'])}</i>\n\n"
        "اختر الجهة التي تريد مراسلتها:"
    )
    if callback.message:
        await callback.message.edit_text(
            title,
            reply_markup=cohort_targets_kb(
                targets=targets,
                level_id=cohort["level_id"],
                department_id=cohort["department_id"],
                back_cb="nav:home",
            ),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data.startswith("msg:ur:"))
async def cb_select_user_role_target(
    callback: CallbackQuery,
    state: FSMContext,
    db: Database,
    db_user: Dict[str, Any],
    is_approved: bool,
    is_developer: bool,
) -> None:
    if not (is_approved or is_developer):
        await callback.answer("حسابك غير معتمد للمراسلة.", show_alert=True)
        return

    user_role_id = int(callback.data.split(":")[2])
    row = await db.fetchone(
        """
        SELECT ur.id, ur.user_id, r.code AS role_code, r.name_ar AS role_name_ar,
               l.level_number, d.code AS department_code, g.code AS group_code, g.gender AS group_gender
        FROM user_roles ur
        JOIN roles r ON r.id = ur.role_id
        JOIN levels l ON l.id = ur.level_id
        JOIN departments d ON d.id = ur.department_id
        LEFT JOIN groups g ON g.id = ur.group_id
        WHERE ur.id = ? AND ur.is_active = 1
        """,
        (user_role_id,),
    )
    if not row:
        await callback.answer("لم يعد هذا المسؤول متاحاً حالياً.", show_alert=True)
        return

    if int(row["user_id"]) == int(db_user["id"]):
        await callback.answer("لا يمكنك مراسلة نفسك.", show_alert=True)
        return

    if row["role_code"] == "group_rep" and row.get("group_code"):
        prefix = "مندوبة المجموعة" if row.get("group_gender") == "female" else "مندوب المجموعة"
        label = f"{prefix} {row['group_code']}"
    else:
        label = f"{row['role_name_ar']} ({row['department_code']}{row['level_number']})"

    prompt_id = None
    if callback.message:
        prompt_id = await show_or_edit_from_callback(
            callback,
            db,
            f"✉️ <b>إرسال رسالة إلى:</b> {escape_html(label)}\n\n"
            "أرسل رسالتك الآن (نص، صورة، فيديو، ملف، صوت، ألبوم وسائط، ملصق، موقع أو جهة اتصال):",
            reply_markup=cancel_kb("nav:cancel"),
            parse_mode="HTML",
        )
    await state.set_state(MessagingStates.waiting_message)
    await state.update_data(
        target_type="user_role",
        target_ref_id=user_role_id,
        target_label=label,
        recipient_user_ids=[int(row["user_id"])],
        target_org_id=None,
        category=None,
        prompt_message_id=prompt_id,
    )
    await callback.answer()


@router.callback_query(F.data.startswith("msg:all:"))
async def cb_broadcast_confirm_prompt(
    callback: CallbackQuery,
    db: Database,
    db_user: Dict[str, Any],
    is_approved: bool,
    is_developer: bool,
    permissions: PermissionService,
) -> None:
    if not (is_approved or is_developer):
        await callback.answer("حسابك غير معتمد.", show_alert=True)
        return

    parts = callback.data.split(":")
    level_id, department_id = int(parts[2]), int(parts[3])
    targets = await permissions.get_cohort_targets(
        level_id,
        department_id,
        exclude_user_id=int(db_user["id"]),
    )
    if not targets:
        await callback.answer("لا يوجد مسؤولون آخرون معتمدون في هذه الدفعة.", show_alert=True)
        return

    roles_list = "\n".join(f"• {escape_html(t['label'])}" for t in targets)
    if callback.message:
        await show_or_edit_from_callback(
            callback,
            db,
            f"📢 <b>تأكيد الإرسال الجماعي (الجميع)</b>\n\n"
            f"سيتم إرسال رسالتك إلى <b>{len(targets)}</b> جهات معتمدة:\n{roles_list}\n\n"
            "هل تريد المتابعة؟",
            reply_markup=broadcast_confirm_kb(level_id, department_id),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data.startswith("msg:all_ok:"))
async def cb_broadcast_confirmed(
    callback: CallbackQuery,
    state: FSMContext,
    db_user: Dict[str, Any],
    is_approved: bool,
    is_developer: bool,
    permissions: PermissionService,
) -> None:
    if not (is_approved or is_developer):
        await callback.answer("حسابك غير معتمد.", show_alert=True)
        return

    parts = callback.data.split(":")
    level_id, department_id = int(parts[2]), int(parts[3])
    targets = await permissions.get_cohort_targets(
        level_id,
        department_id,
        exclude_user_id=int(db_user["id"]),
    )
    if not targets:
        await callback.answer("لا يوجد مسؤولون آخرون متاحون حالياً.", show_alert=True)
        return

    await state.set_state(MessagingStates.waiting_message)
    await state.update_data(
        target_type="broadcast",
        target_ref_id=level_id,
        broadcast_dept_id=department_id,
        target_label=f"جميع مسؤولي الدفعة ({len(targets)} مسؤولين)",
        recipient_user_ids=[int(t["user_id"]) for t in targets],
        target_org_id=None,
        category=None,
        prompt_message_id=callback.message.message_id if callback.message else None,
    )
    if callback.message:
        await callback.message.edit_text(
            f"📢 <b>الإرسال الجماعي مفعل ({len(targets)} مستلمين)</b>\n\n"
            "أرسل رسالتك الآن (نص أو وسائط أو ألبوم) وسيتم توجيهها للجميع:",
            reply_markup=cancel_kb("nav:cancel"),
            parse_mode="HTML",
        )
    await callback.answer()
