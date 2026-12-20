"""
لوحة القائمة الرئيسية البسيطة للمستخدم المعتمد.
"""

from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


def main_menu_kb(is_developer: bool = False) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text="👥 مسؤولي الدفعة", callback_data="menu:batch")],
        [InlineKeyboardButton(text="🏛 مسؤولي الكلية", callback_data="menu:college")],
        [InlineKeyboardButton(text="🎓 ملتقى الطالب الجامعي", callback_data="menu:forum")],
    ]
    if is_developer:
        rows.append([InlineKeyboardButton(text="⚙️ لوحة المطور", callback_data="dev:panel")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def start_registration_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📝 بدء التسجيل كمسؤول", callback_data="reg:start")]
        ]
    )
