"""
خدمة النسخ الاحتياطي اليدوي والاستعادة وفحص السلامة (بدون أي جدولة أو نسخ دورية تلقائية).
تستخدم SQLite Online Backup API وتتحقق من مساحة التخزين على Orihost.
"""

from __future__ import annotations

import shutil
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from database.db import Database, SCHEMA_VERSION
from services.permission_service import PermissionService


REQUIRED_TABLES = {
    "colleges",
    "levels",
    "departments",
    "groups",
    "users",
    "roles",
    "user_roles",
    "registration_requests",
    "organizations",
    "organization_roles",
    "role_assignments",
    "conversations",
    "messages",
    "message_mappings",
    "admin_logs",
    "bot_settings",
    "schema_migrations",
}


@dataclass
class BackupValidation:
    ok: bool
    message: str
    schema_version: int = 0
    size_bytes: int = 0
    modified_utc: str = ""


class BackupService:
    def __init__(
        self,
        db: Database,
        backups_dir: Path,
        permissions: PermissionService,
        disk_warn_percent: float = 15.0,
    ) -> None:
        self.db = db
        self.backups_dir = Path(backups_dir)
        self.backups_dir.mkdir(parents=True, exist_ok=True)
        self.permissions = permissions
        self.disk_warn_percent = disk_warn_percent

    async def create_manual_backup(self, actor_telegram_id: int, actor_name: str) -> Path:
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d_%H%M%S")
        filename = f"college_backup_{stamp}.db"
        dest = self.backups_dir / filename
        await self.db.create_online_backup(dest)
        await self.permissions.log_admin_action(
            actor_telegram_id=actor_telegram_id,
            actor_name=actor_name,
            action="manual_backup_created",
            target_type="backup",
            target_id=filename,
            details={"size_bytes": dest.stat().st_size},
        )
        return dest

    def validate_backup_file(self, file_path: Path) -> BackupValidation:
        """التحقق من أن الملف نسخة SQLite صالحة ومتوافقة مع هيكل وإصدار المشروع."""
        if not file_path.exists() or file_path.stat().st_size < 100:
            return BackupValidation(False, "الملف فارغ أو غير موجود.")

        with open(file_path, "rb") as fp:
            header = fp.read(16)
        if header != b"SQLite format 3\x00":
            return BackupValidation(False, "الملف ليس قاعدة بيانات SQLite صالحة.")

        size_bytes = file_path.stat().st_size
        mtime = datetime.fromtimestamp(file_path.stat().st_mtime, tz=timezone.utc).strftime(
            "%Y-%m-%d %H:%M:%S UTC"
        )

        conn = None
        try:
            conn = sqlite3.connect(f"file:{file_path}?mode=ro", uri=True)
            check = [r[0] for r in conn.execute("PRAGMA integrity_check;").fetchall()]
            if check != ["ok"]:
                return BackupValidation(False, f"فشل فحص سلامة ملف النسخة: {check}")

            tables = {
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table';"
                ).fetchall()
            }
            missing = REQUIRED_TABLES - tables
            if missing:
                return BackupValidation(
                    False,
                    f"الملف لا يطابق هيكل قاعدة بيانات المشروع (جداول مفقودة: {', '.join(sorted(missing))}).",
                )

            row = conn.execute("SELECT MAX(version) FROM schema_migrations;").fetchone()
            version = int(row[0]) if row and row[0] is not None else 0
            if version > SCHEMA_VERSION:
                return BackupValidation(
                    False,
                    f"إصدار النسخة ({version}) أحدث من إصدار النظام الحالي ({SCHEMA_VERSION}).",
                )
            return BackupValidation(
                ok=True,
                message="ملف النسخة الاحتياطية سليم ومتوافق تماماً مع المشروع.",
                schema_version=version,
                size_bytes=size_bytes,
                modified_utc=mtime,
            )
        except sqlite3.DatabaseError as exc:
            return BackupValidation(False, f"ملف قاعدة البيانات تالف أو غير قابل للقراءة: {exc}")
        finally:
            if conn is not None:
                conn.close()

    async def restore_backup(
        self,
        backup_file: Path,
        actor_telegram_id: int,
        actor_name: str,
    ) -> BackupValidation:
        validation = self.validate_backup_file(backup_file)
        if not validation.ok:
            return validation

        await self.db.restore_from_backup(backup_file)
        await self.permissions.log_admin_action(
            actor_telegram_id=actor_telegram_id,
            actor_name=actor_name,
            action="manual_backup_restored",
            target_type="backup",
            target_id=backup_file.name,
            details={"schema_version": validation.schema_version, "size_bytes": validation.size_bytes},
        )
        return BackupValidation(
            ok=True,
            message="تمت استعادة النسخة الاحتياطية بنجاح والتحقق من سلامة قاعدة البيانات.",
            schema_version=validation.schema_version,
            size_bytes=validation.size_bytes,
            modified_utc=validation.modified_utc,
        )

    async def run_integrity_check(self) -> Dict[str, Any]:
        results = await self.db.integrity_check()
        ok = results == ["ok"]
        return {"ok": ok, "results": results}

    def list_backups(self) -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = []
        for f in sorted(self.backups_dir.glob("*.db"), key=lambda p: p.stat().st_mtime, reverse=True):
            st = f.stat()
            items.append(
                {
                    "name": f.name,
                    "path": f,
                    "size_kb": round(st.st_size / 1024, 1),
                    "mtime": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                }
            )
        return items

    def delete_backup_file(self, filename: str) -> bool:
        safe_name = Path(filename).name
        target = self.backups_dir / safe_name
        if target.exists() and target.is_file() and target.suffix == ".db":
            target.unlink()
            return True
        return False

    def get_storage_stats(self) -> Dict[str, Any]:
        db_bytes = self.db.db_path.stat().st_size if self.db.db_path.exists() else 0
        backups = self.list_backups()
        backups_bytes = sum(b["path"].stat().st_size for b in backups if b["path"].exists())

        usage = shutil.disk_usage(str(self.db.db_path.parent))
        free_pct = (usage.free / usage.total * 100.0) if usage.total > 0 else 100.0
        return {
            "db_size_mb": round(db_bytes / (1024 * 1024), 2),
            "backups_count": len(backups),
            "backups_size_mb": round(backups_bytes / (1024 * 1024), 2),
            "disk_total_mb": round(usage.total / (1024 * 1024), 1),
            "disk_free_mb": round(usage.free / (1024 * 1024), 1),
            "disk_free_percent": round(free_pct, 1),
            "low_space_warning": free_pct < self.disk_warn_percent,
        }
