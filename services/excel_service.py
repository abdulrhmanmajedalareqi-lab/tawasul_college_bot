"""
خدمة استيراد الهيكل الأكاديمي من Excel بأمان (Upsert دون حذف المستخدمين أو المراسلات).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List

from database.db import Database
from services.permission_service import PermissionService
from utils.excel_parser import ParsedRow
from utils.time_utils import utc_now_iso


@dataclass
class ImportSummary:
    levels_added: int = 0
    departments_added: int = 0
    groups_added: int = 0
    groups_updated: int = 0


class ExcelImportService:
    def __init__(self, db: Database, permissions: PermissionService) -> None:
        self.db = db
        self.permissions = permissions

    async def apply_import(
        self,
        rows: List[ParsedRow],
        actor_telegram_id: int,
        actor_name: str,
    ) -> ImportSummary:
        """تحديث آمن للهيكل الأكاديمي داخل معاملة واحدة دون المساس بالمستخدمين أو الرسائل."""
        summary = ImportSummary()
        now = utc_now_iso()
        college = await self.permissions.get_college()
        college_id = int(college["id"])

        async with self.db.transaction(immediate=True) as tx:
            for r in rows:
                # 1. المستوى
                lvl = await tx.fetchone(
                    "SELECT id FROM levels WHERE level_number = ?", (r.level_number,)
                )
                if lvl is None:
                    lvl_id = await tx.execute(
                        """
                        INSERT INTO levels (college_id, level_number, name, is_active, created_at)
                        VALUES (?, ?, ?, 1, ?)
                        """,
                        (college_id, r.level_number, r.level_name, now),
                    )
                    summary.levels_added += 1
                else:
                    lvl_id = int(lvl["id"])
                    await tx.execute("UPDATE levels SET is_active = 1 WHERE id = ?", (lvl_id,))

                # 2. التخصص
                dept = await tx.fetchone(
                    "SELECT id FROM departments WHERE code = ?", (r.department_code,)
                )
                if dept is None:
                    dept_id = await tx.execute(
                        """
                        INSERT INTO departments (college_id, code, name, is_active, created_at)
                        VALUES (?, ?, ?, 1, ?)
                        """,
                        (college_id, r.department_code, r.department_name, now),
                    )
                    summary.departments_added += 1
                else:
                    dept_id = int(dept["id"])
                    await tx.execute(
                        "UPDATE departments SET name = ?, is_active = 1 WHERE id = ?",
                        (r.department_name, dept_id),
                    )

                # 3. المجموعة
                grp = await tx.fetchone(
                    "SELECT id FROM groups WHERE code = ?", (r.group_code,)
                )
                if grp is None:
                    await tx.execute(
                        """
                        INSERT INTO groups (level_id, department_id, code, name, gender, is_active, created_at)
                        VALUES (?, ?, ?, ?, ?, 1, ?)
                        """,
                        (lvl_id, dept_id, r.group_code, r.group_name, r.gender, now),
                    )
                    summary.groups_added += 1
                else:
                    await tx.execute(
                        """
                        UPDATE groups
                        SET level_id = ?, department_id = ?, name = ?, gender = ?, is_active = 1
                        WHERE id = ?
                        """,
                        (lvl_id, dept_id, r.group_name, r.gender, grp["id"]),
                    )
                    summary.groups_updated += 1

        await self.permissions.log_admin_action(
            actor_telegram_id=actor_telegram_id,
            actor_name=actor_name,
            action="excel_import",
            target_type="academic_structure",
            target_id="excel",
            details={
                "levels_added": summary.levels_added,
                "departments_added": summary.departments_added,
                "groups_added": summary.groups_added,
                "groups_updated": summary.groups_updated,
            },
        )
        return summary
