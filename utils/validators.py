"""
أدوات التحقق من صحة المدخلات وتنظيف النصوص.
"""

from __future__ import annotations

import html
import re
from typing import Optional


_CODE_RE = re.compile(r"^[A-Za-z0-9_\-]{1,32}$")
_ACADEMIC_ID_RE = re.compile(r"^[A-Za-z0-9\-]{4,32}$")


def escape_html(text: object) -> str:
    return html.escape("" if text is None else str(text))


def normalize_gender(value: str | None) -> Optional[str]:
    if not value:
        return None
    v = str(value).strip().lower()
    if v in {"male", "m", "ذكر", "ذكور", "بنين", "طلاب"}:
        return "male"
    if v in {"female", "f", "أنثى", "انثى", "إناث", "اناث", "بنات", "طالبات"}:
        return "female"
    return None


def gender_label_ar(gender: str | None) -> str:
    if gender == "male":
        return "ذكور"
    if gender == "female":
        return "إناث"
    return "غير محدد"


def validate_full_name(name: str) -> tuple[bool, str]:
    cleaned = " ".join(name.strip().split())
    if len(cleaned) < 4 or len(cleaned) > 100:
        return False, "يرجى إدخال الاسم الكامل كما هو في البطاقة الجامعية (بين 4 و 100 حرف)."
    if len(cleaned.split()) < 2:
        return False, "يرجى إدخال الاسم الثنائي أو الثلاثي على الأقل كما هو في البطاقة الجامعية."
    return True, cleaned


def validate_academic_id(academic_id: str) -> tuple[bool, str]:
    cleaned = academic_id.strip()
    if not _ACADEMIC_ID_RE.match(cleaned):
        return False, "الرقم الأكاديمي غير صالح. يجب أن يتكون من 4 إلى 32 رقماً أو حرفاً إنجليزياً دون مسافات."
    return True, cleaned


def validate_code(code: str, field_label: str = "الرمز") -> tuple[bool, str]:
    cleaned = code.strip().upper()
    if not _CODE_RE.match(cleaned):
        return False, f"{field_label} غير صالح. استخدم حروفاً إنجليزية وأرقاماً وشرطة سفلية فقط (مثل CS أو CS2_G1)."
    return True, cleaned


def parse_telegram_id(raw: str) -> Optional[int]:
    cleaned = raw.strip()
    if cleaned.isdigit() and 5 <= len(cleaned) <= 15:
        return int(cleaned)
    return None
