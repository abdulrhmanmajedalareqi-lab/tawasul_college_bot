"""
أدوات التوقيت: التخزين الداخلي دائماً بصيغة UTC ISO-8601 والعرض بالتوقيت المحلي.
"""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


DEFAULT_TZ = "Asia/Aden"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc(iso_str: str | None) -> datetime | None:
    if not iso_str:
        return None
    text = iso_str.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def format_local(iso_str: str | None, tz_name: str = DEFAULT_TZ) -> str:
    dt = parse_utc(iso_str)
    if dt is None:
        return "غير محدد"
    try:
        local_dt = dt.astimezone(ZoneInfo(tz_name))
    except ZoneInfoNotFoundError:
        local_dt = dt.astimezone(timezone.utc)
    hour_12 = local_dt.strftime("%I:%M")
    period = "صباحاً" if local_dt.hour < 12 else "مساءً"
    return f"{local_dt.strftime('%Y-%m-%d')} | {hour_12} {period}"


def format_time_only(iso_str: str | None, tz_name: str = DEFAULT_TZ) -> str:
    dt = parse_utc(iso_str)
    if dt is None:
        return "--:--"
    try:
        local_dt = dt.astimezone(ZoneInfo(tz_name))
    except ZoneInfoNotFoundError:
        local_dt = dt.astimezone(timezone.utc)
    hour_12 = local_dt.strftime("%I:%M")
    period = "صباحاً" if local_dt.hour < 12 else "مساءً"
    return f"{hour_12} {period}"
