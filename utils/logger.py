"""
إعداد نظام التسجيل (Logging) مع إخفاء توكن البوت تلقائياً من جميع السجلات.
"""

from __future__ import annotations

import logging
import re
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path


_TOKEN_RE = re.compile(r"\b\d{6,15}:[A-Za-z0-9_-]{20,}\b")


class TokenRedactionFilter(logging.Filter):
    """يمنع ظهور BOT_TOKEN في أي سجل نصي."""

    def __init__(self, secret_token: str = "") -> None:
        super().__init__()
        self._secret_token = secret_token

    def _redact(self, text: str) -> str:
        if self._secret_token and self._secret_token in text:
            text = text.replace(self._secret_token, "[REDACTED_TOKEN]")
        return _TOKEN_RE.sub("[REDACTED_TOKEN]", text)

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = self._redact(record.msg)
        if record.args:
            if isinstance(record.args, dict):
                record.args = {
                    k: self._redact(v) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
            elif isinstance(record.args, tuple):
                record.args = tuple(
                    self._redact(a) if isinstance(a, str) else a for a in record.args
                )
        return True


def setup_logging(log_path: Path, level: str = "INFO", secret_token: str = "") -> logging.Logger:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    numeric_level = getattr(logging, level.upper(), logging.INFO)

    root = logging.getLogger()
    root.setLevel(numeric_level)
    root.handlers.clear()

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    redactor = TokenRedactionFilter(secret_token=secret_token)

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(formatter)
    stream_handler.addFilter(redactor)

    file_handler = RotatingFileHandler(
        filename=str(log_path),
        maxBytes=5 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    file_handler.addFilter(redactor)

    root.addHandler(stream_handler)
    root.addHandler(file_handler)

    logging.getLogger("aiogram.event").setLevel(logging.WARNING)
    return logging.getLogger("college_bot")
