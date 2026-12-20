"""
قفل عملية واحد (Single-Instance Lock) لمنع تشغيل نسختي Long Polling متزامنتين على Orihost.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import IO, Optional

try:
    import fcntl
except ImportError:  # Windows fallback
    fcntl = None  # type: ignore


class SingleInstanceLock:
    def __init__(self, lock_path: Path) -> None:
        self.lock_path = lock_path
        self._fp: Optional[IO[str]] = None

    def acquire(self) -> None:
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        self._fp = open(self.lock_path, "w", encoding="utf-8")
        if fcntl is not None:
            try:
                fcntl.flock(self._fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                self._fp.close()
                self._fp = None
                raise RuntimeError(
                    "يوجد مثيل آخر للبوت يعمل حالياً بالفعل (تم منع تشغيل Polling مكرر)."
                ) from exc
        self._fp.write(str(os.getpid()))
        self._fp.flush()

    def release(self) -> None:
        if self._fp is None:
            return
        try:
            if fcntl is not None:
                fcntl.flock(self._fp.fileno(), fcntl.LOCK_UN)
        finally:
            self._fp.close()
            self._fp = None
