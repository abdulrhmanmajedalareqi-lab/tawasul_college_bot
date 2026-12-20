"""
لوحة المطور وإدارة النظام وبطاقة الطالب والنسخ الاحتياطي اليدوي.
"""

from __future__ import annotations

from typing import Any, Dict, List

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from keyboards.common import nav_row


def developer_panel_kb() -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(text="🏛 إعدادات الكلية", callback_data="dev:college"),
            InlineKeyboardButton(text="📚 إدارة المستويات", callback_data="dev:levels"),
        ],
        [
            InlineKeyboardButton(text="🎓 إدارة التخصصات", callback_data="dev:depts"),
            InlineKeyboardButton(text="👥 إدارة المجموعات", callback_data="dev:groups"),
        ],
        [
            InlineKeyboardButton(text="🪪 إدارة المسؤولين", callback_data="dev:officials"),
            InlineKeyboardButton(text="🏢 الجهات والصفات", callback_data="dev:orgs"),
        ],
        [
            InlineKeyboardButton(text="📥 طلبات التسجيل", callback_data="dev:requests"),
        ],
        [
            InlineKeyboardButton(text="📊 استيراد Excel", callback_data="dev:excel"),
            InlineKeyboardButton(text="🔎 البحث عن الطلاب", callback_data="dev:search"),
        ],
        [
            InlineKeyboardButton(text="📈 الإحصائيات", callback_data="dev:stats"),
            InlineKeyboardButton(text="📜 سجل العمليات", callback_data="dev:logs"),
        ],
        [
            InlineKeyboardButton(text="📢 رسالة لجميع مسؤولي المستويات", callback_data="dev:broadcast_all"),
        ],
        [
            InlineKeyboardButton(text="💾 إدارة النسخ الاحتياطي", callback_data="dev:backups"),
        ],
        [InlineKeyboardButton(text="🏠 القائمة الرئيسية", callback_data="nav:home")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def backup_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📦 إنشاء نسخة احتياطية الآن", callback_data="bkp:create")],
            [InlineKeyboardButton(text="♻️ استعادة نسخة احتياطية", callback_data="bkp:restore")],
            [InlineKeyboardButton(text="🩺 التحقق من سلامة قاعدة البيانات", callback_data="bkp:check")],
            [InlineKeyboardButton(text="🗑 إدارة النسخ المحفوظة", callback_data="bkp:list")],
            nav_row(back_cb="dev:panel", include_home=False),
        ]
    )


def excel_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📥 تنزيل نموذج Excel الجاهز", callback_data="xls:template")],
            [InlineKeyboardButton(text="📤 رفع ملف Excel للاستيراد", callback_data="xls:upload")],
            nav_row(back_cb="dev:panel", include_home=False),
        ]
    )


def student_card_kb(user_id: int, has_active_role: bool = True) -> InlineKeyboardMarkup:
    rows: List[List[InlineKeyboardButton]] = []
    if has_active_role:
        rows.append(
            [InlineKeyboardButton(text="🚫 إزالة الصفة", callback_data=f"stu:revoke:{user_id}")]
        )
    rows.append([InlineKeyboardButton(text="⬅️ لوحة المطور", callback_data="dev:panel")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def confirm_revoke_kb(user_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ نعم، إزالة الصفة الآن",
                    callback_data=f"stu:revoke_ok:{user_id}",
                ),
                InlineKeyboardButton(text="❌ إلغاء", callback_data=f"stu:card:{user_id}"),
            ]
        ]
    )


def manage_levels_kb(levels: List[Dict[str, Any]]) -> InlineKeyboardMarkup:
    rows = []
    for lvl in levels:
        icon = "🟢" if lvl["is_active"] else "🔴"
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"{icon} {lvl['name']} (رقم {lvl['level_number']})",
                    callback_data=f"dev:lvl_toggle:{lvl['id']}",
                )
            ]
        )
    rows.append([InlineKeyboardButton(text="➕ إضافة مستوى جديد", callback_data="dev:lvl_add")])
    rows.append(nav_row(back_cb="dev:panel", include_home=False))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def manage_depts_kb(depts: List[Dict[str, Any]]) -> InlineKeyboardMarkup:
    rows = []
    for d in depts:
        icon = "🟢" if d["is_active"] else "🔴"
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"{icon} {d['code']} — {d['name']}",
                    callback_data=f"dev:dept_toggle:{d['id']}",
                )
            ]
        )
    rows.append([InlineKeyboardButton(text="➕ إضافة تخصص جديد", callback_data="dev:dept_add")])
    rows.append(nav_row(back_cb="dev:panel", include_home=False))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def manage_groups_kb(groups: List[Dict[str, Any]]) -> InlineKeyboardMarkup:
    rows = []
    for g in groups[:30]:
        icon = "🟢" if g["is_active"] else "🔴"
        gen = "👩" if g["gender"] == "female" else "👨"
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"{icon}{gen} {g['code']} ({g['department_code']}{g['level_number']})",
                    callback_data=f"dev:grp_toggle:{g['id']}",
                )
            ]
        )
    rows.append([InlineKeyboardButton(text="➕ إضافة مجموعة جديدة", callback_data="dev:grp_add")])
    rows.append(nav_row(back_cb="dev:panel", include_home=False))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def manage_orgs_kb(orgs: List[Dict[str, Any]]) -> InlineKeyboardMarkup:
    rows = []
    for o in orgs:
        icon = "🟢" if o["is_active"] else "🔴"
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"{icon} {o['name']}",
                    callback_data=f"dev:org_view:{o['id']}",
                )
            ]
        )
    rows.append([InlineKeyboardButton(text="➕ إنشاء جهة جديدة", callback_data="dev:org_add")])
    rows.append(nav_row(back_cb="dev:panel", include_home=False))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def org_detail_kb(org_id: int, org_roles: List[Dict[str, Any]], is_active: bool) -> InlineKeyboardMarkup:
    rows = []
    for r in org_roles:
        icon = "🟢" if r["is_active"] else "🔴"
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"{icon} {r['name']} (تعيين/إدارة)",
                    callback_data=f"dev:orole_view:{r['id']}",
                )
            ]
        )
    rows.append([InlineKeyboardButton(text="➕ إضافة صفة جديدة للجهة", callback_data=f"dev:orole_add:{org_id}")])
    toggle_text = "🔴 تعطيل الجهة" if is_active else "🟢 تفعيل الجهة"
    rows.append([InlineKeyboardButton(text=toggle_text, callback_data=f"dev:org_toggle:{org_id}")])
    rows.append(nav_row(back_cb="dev:orgs", include_home=False))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def org_role_detail_kb(org_id: int, role_id: int, is_active: bool) -> InlineKeyboardMarkup:
    toggle_text = "🔴 إيقاف الصفة" if is_active else "🟢 تفعيل الصفة"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="👤 ربط مسؤول بـ Telegram ID", callback_data=f"dev:orole_assign:{role_id}")],
            [InlineKeyboardButton(text="🚫 إزالة جميع المعينين حالياً", callback_data=f"dev:orole_clear:{role_id}")],
            [InlineKeyboardButton(text=toggle_text, callback_data=f"dev:orole_toggle:{role_id}")],
            nav_row(back_cb=f"dev:org_view:{org_id}", include_home=False),
        ]
    )
