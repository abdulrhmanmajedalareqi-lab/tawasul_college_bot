"""
أزرار تنقل مشتركة (رجوع، إلغاء، القائمة الرئيسية، تأكيد/إلغاء العملية).
"""

from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


def nav_row(back_cb: str | None = None, include_home: bool = True) -> list[InlineKeyboardButton]:
    row: list[InlineKeyboardButton] = []
    if back_cb:
        row.append(InlineKeyboardButton(text="⬅️ رجوع", callback_data=back_cb))
    if include_home:
        row.append(InlineKeyboardButton(text="🏠 القائمة الرئيسية", callback_data="nav:home"))
    return row


def cancel_kb(cancel_cb: str = "nav:cancel") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="❌ إلغاء العملية", callback_data=cancel_cb)]
        ]
    )


def confirm_cancel_kb(
    confirm_cb: str,
    cancel_cb: str = "nav:cancel",
    confirm_text: str = "✅ تأكيد",
    cancel_text: str = "❌ إلغاء العملية",
) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=confirm_text, callback_data=confirm_cb),
                InlineKeyboardButton(text=cancel_text, callback_data=cancel_cb),
            ]
        ]
    )
