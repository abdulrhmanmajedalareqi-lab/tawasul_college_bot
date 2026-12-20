"""
لوحات المراسلات: تعرض الصفات فقط (دون عرض أسماء المسؤولين حفاظاً على الخصوصية التامة).
"""

from __future__ import annotations

from typing import Any, Dict, List

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from keyboards.common import nav_row


def cohort_targets_kb(
    targets: List[Dict[str, Any]],
    level_id: int,
    department_id: int,
    back_cb: str = "nav:home",
) -> InlineKeyboardMarkup:
    rows: List[List[InlineKeyboardButton]] = []
    for t in targets:
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"📨 {t['label']}",
                    callback_data=f"msg:ur:{t['user_role_id']}",
                )
            ]
        )
    if len(targets) > 1:
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"📢 الجميع ({len(targets)} مسؤولين)",
                    callback_data=f"msg:all:{level_id}:{department_id}",
                )
            ]
        )
    rows.append(nav_row(back_cb=back_cb, include_home=True))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def college_menu_kb(
    levels: List[Dict[str, Any]],
) -> InlineKeyboardMarkup:
    rows: List[List[InlineKeyboardButton]] = []
    for lvl in levels:
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"📚 {lvl['name']}",
                    callback_data=f"col:lvl:{lvl['id']}",
                )
            ]
        )
    rows.append(nav_row(back_cb="nav:home", include_home=False))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def forum_menu_kb(
    organizations: List[Dict[str, Any]],
) -> InlineKeyboardMarkup:
    rows: List[List[InlineKeyboardButton]] = []
    for org in organizations:
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"🏛 {org['name']}",
                    callback_data=f"col:org:{org['id']}",
                )
            ]
        )
    rows.append([InlineKeyboardButton(text="🛠 إدارة البوت", callback_data="col:bot_admin")])
    rows.append(nav_row(back_cb="nav:home", include_home=False))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def college_level_depts_kb(
    level_id: int,
    departments: List[Dict[str, Any]],
) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=f"🎓 {d['name']} ({d['code']})",
                callback_data=f"col:cohort:{level_id}:{d['id']}",
            )
        ]
        for d in departments
    ]
    rows.append(nav_row(back_cb="menu:college", include_home=True))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def org_roles_kb(
    org_id: int,
    roles_with_counts: List[Dict[str, Any]],
) -> InlineKeyboardMarkup:
    rows: List[List[InlineKeyboardButton]] = []
    for r in roles_with_counts:
        count = int(r.get("holders_count", 0))
        if count > 0:
            rows.append(
                [
                    InlineKeyboardButton(
                        text=f"📨 {r['name']}",
                        callback_data=f"msg:or:{r['id']}",
                    )
                ]
            )
        else:
            rows.append(
                [
                    InlineKeyboardButton(
                        text=f"⚪ {r['name']} (غير متاح حالياً)",
                        callback_data="noop:unavailable",
                    )
                ]
            )
    rows.append(nav_row(back_cb="menu:forum", include_home=True))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def report_categories_kb() -> InlineKeyboardMarkup:
    cats = [
        ("tech", "🐞 مشكلة تقنية"),
        ("account", "👤 مشكلة في الحساب"),
        ("suggestion", "💡 اقتراح تطوير"),
        ("other", "📌 بلاغ آخر"),
    ]
    rows = [
        [InlineKeyboardButton(text=label, callback_data=f"msg:repcat:{key}")]
        for key, label in cats
    ]
    rows.append(nav_row(back_cb="menu:forum", include_home=True))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def broadcast_confirm_kb(level_id: int, department_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ تأكيد الإرسال الجماعي",
                    callback_data=f"msg:all_ok:{level_id}:{department_id}",
                ),
                InlineKeyboardButton(text="❌ إلغاء", callback_data="nav:cancel"),
            ]
        ]
    )


def reply_button_kb(mapping_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="↩️ الرد على هذه الرسالة",
                    callback_data=f"reply:{mapping_id}",
                )
            ]
        ]
    )


def reply_cancel_kb(mapping_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="❌ إلغاء الرد",
                    callback_data=f"reply_cancel:{mapping_id}",
                )
            ]
        ]
    )


def after_send_kb(send_again_cb: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🏠 القائمة الرئيسية", callback_data="nav:home"),
                InlineKeyboardButton(text="✉️ إرسال رسالة أخرى", callback_data=send_again_cb),
            ]
        ]
    )
