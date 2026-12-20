"""
خدمة الصلاحيات والمستخدمين والجهات الديناميكية وسجل العمليات الإدارية.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from database.db import Database
from utils.time_utils import utc_now_iso


class PermissionService:
    def __init__(self, db: Database, developer_ids: List[int]) -> None:
        self.db = db
        self.developer_ids = set(developer_ids)

    async def get_or_create_user(
        self,
        telegram_id: int,
        full_name: str = "",
        username: Optional[str] = None,
    ) -> Dict[str, Any]:
        user = await self.db.fetchone("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))
        now = utc_now_iso()
        if user is None:
            is_dev = 1 if telegram_id in self.developer_ids else 0
            user_id = await self.db.execute(
                """
                INSERT INTO users (telegram_id, full_name, username, is_developer, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (telegram_id, full_name or "", username, is_dev, now, now),
            )
            return (await self.db.fetchone("SELECT * FROM users WHERE id = ?", (user_id,))) or {}
        if username != user.get("username") or (telegram_id in self.developer_ids and not user.get("is_developer")):
            is_dev = 1 if (telegram_id in self.developer_ids or user.get("is_developer")) else 0
            await self.db.execute(
                "UPDATE users SET username = ?, is_developer = ?, updated_at = ? WHERE id = ?",
                (username, is_dev, now, user["id"]),
            )
            user["username"] = username
            user["is_developer"] = is_dev
        return user

    async def get_college(self) -> Dict[str, Any]:
        row = await self.db.fetchone("SELECT * FROM colleges LIMIT 1")
        return row or {}

    async def is_developer(self, telegram_id: int) -> bool:
        if telegram_id in self.developer_ids:
            return True
        row = await self.db.fetchone(
            "SELECT is_developer FROM users WHERE telegram_id = ?", (telegram_id,)
        )
        return bool(row and row["is_developer"])

    async def get_active_batch_roles(self, user_id: int) -> List[Dict[str, Any]]:
        return await self.db.fetchall(
            """
            SELECT ur.*, r.code AS role_code, r.name_ar AS role_name_ar, r.scope_type,
                   l.level_number, l.name AS level_name,
                   d.code AS department_code, d.name AS department_name,
                   g.code AS group_code, g.name AS group_name, g.gender AS group_gender
            FROM user_roles ur
            JOIN roles r ON r.id = ur.role_id
            JOIN levels l ON l.id = ur.level_id
            JOIN departments d ON d.id = ur.department_id
            LEFT JOIN groups g ON g.id = ur.group_id
            WHERE ur.user_id = ? AND ur.is_active = 1
            ORDER BY ur.id DESC
            """,
            (user_id,),
        )

    async def get_active_org_roles(self, user_id: int) -> List[Dict[str, Any]]:
        return await self.db.fetchall(
            """
            SELECT ra.*, orl.name AS org_role_name, orl.organization_id, orl.allow_multiple,
                   orl.gender AS role_gender, o.code AS org_code, o.name AS org_name
            FROM role_assignments ra
            JOIN organization_roles orl ON orl.id = ra.organization_role_id
            JOIN organizations o ON o.id = orl.organization_id
            WHERE ra.user_id = ? AND ra.is_active = 1 AND orl.is_active = 1 AND o.is_active = 1
            ORDER BY ra.id DESC
            """,
            (user_id,),
        )

    async def is_approved_official(self, telegram_id: int) -> bool:
        if await self.is_developer(telegram_id):
            return True
        user = await self.db.fetchone("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))
        if not user:
            return False
        if user.get("is_supervisor"):
            return True
        batch = await self.get_active_batch_roles(user["id"])
        if batch:
            return True
        org = await self.get_active_org_roles(user["id"])
        return len(org) > 0

    async def get_user_role_label(self, user_id: int) -> str:
        """إرجاع وصف مقروء للصفة الحالية للمستخدم لعرضه في الرسائل والأرشيف."""
        batch = await self.get_active_batch_roles(user_id)
        if batch:
            r = batch[0]
            cohort = f"{r['department_code']}{r['level_number']}"
            if r["role_code"] == "group_rep" and r.get("group_code"):
                prefix = "مندوبة المجموعة" if r.get("group_gender") == "female" else "مندوب المجموعة"
                return f"{prefix} {r['group_code']}"
            return f"{r['role_name_ar']} ({cohort})"

        org = await self.get_active_org_roles(user_id)
        if org:
            r = org[0]
            return f"{r['org_role_name']} - {r['org_name']}"

        user = await self.db.fetchone("SELECT is_developer, is_supervisor FROM users WHERE id = ?", (user_id,))
        if user and user.get("is_developer"):
            return "إدارة البوت / المطور"
        if user and user.get("is_supervisor"):
            return "مشرف الكلية"
        return "مستخدم"

    async def get_user_primary_cohort(self, user_id: int) -> Optional[Dict[str, Any]]:
        batch = await self.get_active_batch_roles(user_id)
        if batch:
            r = batch[0]
            return {
                "level_id": r["level_id"],
                "level_number": r["level_number"],
                "level_name": r["level_name"],
                "department_id": r["department_id"],
                "department_code": r["department_code"],
                "department_name": r["department_name"],
            }
        return None

    async def get_cohort_targets(
        self,
        level_id: int,
        department_id: int,
        exclude_user_id: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """
        توليد قائمة جهات المراسلة المتاحة فعلياً في دفعة محددة (مستوى + تخصص).
        - لا تُفرض أي قيود على الجنس.
        - يُستبعد المستخدم نفسه لمنع مراسلة النفس.
        """
        rows = await self.db.fetchall(
            """
            SELECT ur.id AS user_role_id, ur.user_id, u.telegram_id, u.full_name,
                   r.code AS role_code, r.name_ar AS role_name_ar,
                   g.id AS group_id, g.code AS group_code, g.name AS group_name, g.gender AS group_gender,
                   l.level_number, d.code AS department_code
            FROM user_roles ur
            JOIN users u ON u.id = ur.user_id
            JOIN roles r ON r.id = ur.role_id
            JOIN levels l ON l.id = ur.level_id
            JOIN departments d ON d.id = ur.department_id
            LEFT JOIN groups g ON g.id = ur.group_id
            WHERE ur.level_id = ? AND ur.department_id = ? AND ur.is_active = 1
              AND (g.id IS NULL OR g.is_active = 1)
            ORDER BY
                CASE r.code
                    WHEN 'batch_rep' THEN 1
                    WHEN 'group_rep' THEN 2
                    WHEN 'sci_male' THEN 3
                    WHEN 'sci_female' THEN 4
                    ELSE 5
                END,
                g.code ASC
            """,
            (level_id, department_id),
        )
        targets: List[Dict[str, Any]] = []
        for r in rows:
            if exclude_user_id is not None and int(r["user_id"]) == int(exclude_user_id):
                continue

            if r["role_code"] == "group_rep":
                prefix = "مندوبة" if r.get("group_gender") == "female" else "مندوب"
                label = f"{prefix} {r['group_code']}"
            elif r["role_code"] == "batch_rep":
                label = f"مندوب الدفعة ({r['department_code']}{r['level_number']})"
            elif r["role_code"] == "sci_male":
                label = "مسؤول اللجنة العلمية"
            elif r["role_code"] == "sci_female":
                label = "مسؤولة اللجنة العلمية"
            else:
                label = r["role_name_ar"]

            targets.append(
                {
                    "user_role_id": r["user_role_id"],
                    "user_id": r["user_id"],
                    "telegram_id": r["telegram_id"],
                    "full_name": r["full_name"],
                    "role_code": r["role_code"],
                    "label": label,
                    "level_id": level_id,
                    "department_id": department_id,
                }
            )
        return targets

    async def get_organization_role_holders(
        self,
        org_role_id: int,
        exclude_user_id: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        rows = await self.db.fetchall(
            """
            SELECT ra.id AS assignment_id, u.id AS user_id, u.telegram_id, u.full_name,
                   orl.name AS role_name, o.id AS organization_id, o.code AS org_code, o.name AS org_name
            FROM role_assignments ra
            JOIN users u ON u.id = ra.user_id
            JOIN organization_roles orl ON orl.id = ra.organization_role_id
            JOIN organizations o ON o.id = orl.organization_id
            WHERE ra.organization_role_id = ? AND ra.is_active = 1 AND orl.is_active = 1 AND o.is_active = 1
            """,
            (org_role_id,),
        )
        if exclude_user_id is not None:
            return [r for r in rows if int(r["user_id"]) != int(exclude_user_id)]
        return rows

    async def log_admin_action(
        self,
        actor_telegram_id: int,
        actor_name: str,
        action: str,
        target_type: Optional[str] = None,
        target_id: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        await self.db.execute(
            """
            INSERT INTO admin_logs (actor_telegram_id, actor_name, action, target_type, target_id, details_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                actor_telegram_id,
                actor_name or "",
                action,
                target_type,
                str(target_id) if target_id is not None else None,
                json.dumps(details or {}, ensure_ascii=False),
                utc_now_iso(),
            ),
        )
