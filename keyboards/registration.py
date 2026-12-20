"""
لوحات التسجيل واعتماد/رفض الطلبات من لوحة الإدارة.
"""

from __future__ import annotations

from typing import Any, Dict, List

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


def levels_kb(levels: List[Dict[str, Any]]) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=f"📚 {lvl['name']}", callback_data=f"reg:lvl:{lvl['id']}")]
        for lvl in levels
    ]
    rows.append([InlineKeyboardButton(text="❌ إلغاء", callback_data="reg:cancel")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def departments_kb(departments: List[Dict[str, Any]]) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=f"🎓 {d['name']} ({d['code']})",
                callback_data=f"reg:dept:{d['id']}",
            )
        ]
        for d in departments
    ]
    rows.append(
        [
            InlineKeyboardButton(text="⬅️ رجوع", callback_data="reg:back:level"),
            InlineKeyboardButton(text="❌ إلغاء", callback_data="reg:cancel"),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def roles_kb() -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text="⭐ مندوب الدفعة", callback_data="reg:role:batch_rep")],
        [InlineKeyboardButton(text="👤 مندوب مجموعة", callback_data="reg:role:group_rep")],
        [InlineKeyboardButton(text="📘 مسؤول اللجنة العلمية (ذكور)", callback_data="reg:role:sci_male")],
        [InlineKeyboardButton(text="📗 مسؤولة اللجنة العلمية (إناث)", callback_data="reg:role:sci_female")],
        [
            InlineKeyboardButton(text="⬅️ رجوع", callback_data="reg:back:dept"),
            InlineKeyboardButton(text="❌ إلغاء", callback_data="reg:cancel"),
        ],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def gender_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="👨 ذكر", callback_data="reg:gender:male"),
                InlineKeyboardButton(text="👩 أنثى", callback_data="reg:gender:female"),
            ],
            [
                InlineKeyboardButton(text="⬅️ رجوع", callback_data="reg:back:role"),
                InlineKeyboardButton(text="❌ إلغاء", callback_data="reg:cancel"),
            ],
        ]
    )


def groups_kb(groups: List[Dict[str, Any]]) -> InlineKeyboardMarkup:
    rows = []
    for g in groups:
        tag = "👩" if g["gender"] == "female" else "👨"
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"{tag} {g['code']} — {g['name']}",
                    callback_data=f"reg:grp:{g['id']}",
                )
            ]
        )
    rows.append(
        [
            InlineKeyboardButton(text="⬅️ رجوع", callback_data="reg:back:role"),
            InlineKeyboardButton(text="❌ إلغاء", callback_data="reg:cancel"),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def review_registration_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ تأكيد وإرسال الطلب", callback_data="reg:confirm"),
                InlineKeyboardButton(text="❌ إلغاء", callback_data="reg:cancel"),
            ]
        ]
    )


def approval_kb(request_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ قبول", callback_data=f"appr:yes:{request_id}"),
                InlineKeyboardButton(text="❌ رفض", callback_data=f"appr:no:{request_id}"),
            ]
        ]
    )


def reject_reason_kb(request_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🚫 رفض بدون سبب إضافي",
                    callback_data=f"appr:no_skip:{request_id}",
                )
            ]
        ]
    )
