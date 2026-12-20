"""
وحدة تحميل إعدادات النظام.
تقرأ الإعدادات من config_local.py أولاً (مناسب لمدير ملفات Orihost بدون SSH)،
أو من متغيرات البيئة (Environment Variables) إذا كانت مضبوطة في لوحة الاستضافة.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import List


BASE_DIR = Path(__file__).resolve().parent


def _parse_dev_ids(raw: object) -> List[int]:
    if isinstance(raw, (list, tuple, set)):
        return [int(x) for x in raw if str(x).strip().isdigit()]
    if isinstance(raw, int):
        return [raw]
    if isinstance(raw, str):
        return [int(part.strip()) for part in raw.split(",") if part.strip().isdigit()]
    return []


@dataclass(frozen=True)
class Settings:
    bot_token: str
    developer_ids: List[int] = field(default_factory=list)
    college_name: str = "كلية الحاسوب وتكنولوجيا المعلومات"
    timezone: str = "Asia/Aden"
    data_dir: Path = BASE_DIR / "data"
    db_path: Path = BASE_DIR / "data" / "college_bot.db"
    backups_dir: Path = BASE_DIR / "data" / "backups"
    lock_path: Path = BASE_DIR / "data" / "bot.lock"
    log_path: Path = BASE_DIR / "data" / "bot.log"
    log_level: str = "INFO"
    disk_free_warn_percent: float = 15.0

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.backups_dir.mkdir(parents=True, exist_ok=True)


def load_settings(require_token: bool = True) -> Settings:
    local_mod = None
    try:
        import config_local as local_mod  # type: ignore
    except ImportError:
        local_mod = None

    def _get(name: str, default: object) -> object:
        env_val = os.getenv(name)
        if env_val is not None and env_val != "":
            return env_val
        if local_mod is not None and hasattr(local_mod, name):
            return getattr(local_mod, name)
        return default

    bot_token = str(_get("BOT_TOKEN", "")).strip()
    if require_token and (not bot_token or bot_token == "PUT_YOUR_BOT_TOKEN_HERE"):
        raise RuntimeError(
            "لم يتم ضبط BOT_TOKEN. انسخ config.example.py إلى config_local.py وضع توكن البوت."
        )

    dev_ids = _parse_dev_ids(_get("DEVELOPER_IDS", []))
    college_name = str(_get("COLLEGE_NAME", "كلية الحاسوب وتكنولوجيا المعلومات")).strip()
    timezone = str(_get("TIMEZONE", "Asia/Aden")).strip() or "Asia/Aden"

    raw_data_dir = str(_get("DATA_DIR", "data")).strip() or "data"
    data_dir = Path(raw_data_dir)
    if not data_dir.is_absolute():
        data_dir = BASE_DIR / data_dir

    db_filename = str(_get("DB_FILENAME", "college_bot.db")).strip() or "college_bot.db"
    backups_subdir = str(_get("BACKUPS_SUBDIR", "backups")).strip() or "backups"
    log_level = str(_get("LOG_LEVEL", "INFO")).strip().upper() or "INFO"
    disk_warn = float(_get("DISK_FREE_WARN_PERCENT", 15.0))

    settings = Settings(
        bot_token=bot_token,
        developer_ids=dev_ids,
        college_name=college_name,
        timezone=timezone,
        data_dir=data_dir,
        db_path=data_dir / db_filename,
        backups_dir=data_dir / backups_subdir,
        lock_path=data_dir / "bot.lock",
        log_path=data_dir / "bot.log",
        log_level=log_level,
        disk_free_warn_percent=disk_warn,
    )
    settings.ensure_dirs()
    return settings
