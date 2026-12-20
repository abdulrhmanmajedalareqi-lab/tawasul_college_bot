"""
خدمة التسجيل واعتماد المسؤولين وإدارة المناصب:
- تمنع تكرار المناصب باستخدام معاملات BEGIN IMMEDIATE وقيود SQLite الجزئية.
- تسمح للمطورين المعتمدين بقبول أو رفض طلبات التسجيل مع تسجيل هوية المراجع.
- تحتفظ بسجل المستخدم والمراسلات عند إلغاء الصفة (Soft Delete).
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from database.db import Database
from services.permission_service import PermissionService
from utils.time_utils import utc_now_iso


@dataclass
class ApprovalOutcome:
    ok: bool
    message: str
    request_data: Optional[Dict[str, Any]] = None


class RegistrationService:
    def __init__(self, db: Database, permissions: PermissionService) -> None:
        self.db = db
        self.permissions = permissions


    async def get_pending_request_for_user(self, user_id: int) -> Optional[Dict[str, Any]]:
        return await self.db.fetchone(
            "SELECT * FROM registration_requests WHERE user_id = ? AND status = 'pending'",
            (user_id,),
        )

    async def is_position_occupied(
        self,
        role_id: int,
        level_id: int,
        department_id: int,
        group_id: Optional[int] = None,
    ) -> Optional[Dict[str, Any]]:
        if group_id is not None:
            return await self.db.fetchone(
                """
                SELECT ur.*, u.full_name, u.telegram_id
                FROM user_roles ur
                JOIN users u ON u.id = ur.user_id
                WHERE ur.role_id = ? AND ur.group_id = ? AND ur.is_active = 1
                """,
                (role_id, group_id),
            )
        return await self.db.fetchone(
            """
            SELECT ur.*, u.full_name, u.telegram_id
            FROM user_roles ur
            JOIN users u ON u.id = ur.user_id
            WHERE ur.role_id = ? AND ur.level_id = ? AND ur.department_id = ?
              AND ur.group_id IS NULL AND ur.is_active = 1
            """,
            (role_id, level_id, department_id),
        )

    async def submit_request(
        self,
        telegram_id: int,
        username: Optional[str],
        role_code: str,
        level_id: int,
        department_id: int,
        group_id: Optional[int],
        full_name: str,
        academic_id: str,
        gender: str,
    ) -> ApprovalOutcome:
        user = await self.permissions.get_or_create_user(telegram_id, full_name, username)
        role = await self.db.fetchone("SELECT * FROM roles WHERE code = ?", (role_code,))
        if not role:
            return ApprovalOutcome(False, "الصفة المختارة غير موجودة في النظام.")

        # التحقق من أن المجموعة (إن وجدت) تنتمي فعلياً للمستوى والتخصص المختارين
        if role["scope_type"] == "group":
            if group_id is None:
                return ApprovalOutcome(False, "يجب اختيار المجموعة لهذه الصفة.")
            grp = await self.db.fetchone(
                "SELECT * FROM groups WHERE id = ? AND level_id = ? AND department_id = ? AND is_active = 1",
                (group_id, level_id, department_id),
            )
            if not grp:
                return ApprovalOutcome(False, "المجموعة المختارة لا تتبع المستوى أو التخصص المحدد.")
            gender = grp["gender"]
        else:
            group_id = None
            if role_code in {"batch_rep", "sci_male"}:
                gender = "male"
            elif role_code == "sci_female":
                gender = "female"

        # فحص مسبق لعدم شغل المنصب
        occupied = await self.is_position_occupied(role["id"], level_id, department_id, group_id)
        if occupied:
            return ApprovalOutcome(
                False,
                "عذراً، هذا المنصب مشغول حالياً بمسؤول معتمد. يرجى التواصل مع الإدارة إذا كان هناك تغيير.",
            )

        # فحص تعارض الرقم الأكاديمي مع مستخدم آخر
        other_acad = await self.db.fetchone(
            "SELECT id FROM users WHERE academic_id = ? AND id != ?",
            (academic_id, user["id"]),
        )
        if other_acad:
            return ApprovalOutcome(False, "هذا الرقم الأكاديمي مسجل لحساب آخر بالفعل.")

        now = utc_now_iso()
        try:
            async with self.db.transaction(immediate=True) as tx:
                await tx.execute(
                    "UPDATE users SET full_name = ?, academic_id = ?, gender = ?, updated_at = ? WHERE id = ?",
                    (full_name, academic_id, gender, now, user["id"]),
                )
                req_id = await tx.execute(
                    """
                    INSERT INTO registration_requests
                    (user_id, role_id, level_id, department_id, group_id, full_name, academic_id, gender, status, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)
                    """,
                    (user["id"], role["id"], level_id, department_id, group_id, full_name, academic_id, gender, now),
                )
        except sqlite3.IntegrityError:
            return ApprovalOutcome(False, "لديك طلب تسجيل قيد المراجعة بالفعل ولا يمكن إرسال طلب مكرر.")

        req_full = await self.get_request_details(req_id)
        return ApprovalOutcome(True, "تم إرسال طلب التسجيل بنجاح وهو الآن قيد المراجعة.", req_full)

    async def get_request_details(self, request_id: int) -> Optional[Dict[str, Any]]:
        return await self.db.fetchone(
            """
            SELECT rr.*, u.telegram_id, u.username,
                   r.code AS role_code, r.name_ar AS role_name_ar,
                   l.level_number, l.name AS level_name,
                   d.code AS department_code, d.name AS department_name,
                   g.code AS group_code, g.name AS group_name
            FROM registration_requests rr
            JOIN users u ON u.id = rr.user_id
            JOIN roles r ON r.id = rr.role_id
            JOIN levels l ON l.id = rr.level_id
            JOIN departments d ON d.id = rr.department_id
            LEFT JOIN groups g ON g.id = rr.group_id
            WHERE rr.id = ?
            """,
            (request_id,),
        )

    async def attach_topic_message(self, request_id: int, thread_id: int, message_id: int) -> None:
        await self.db.execute(
            "UPDATE registration_requests SET topic_thread_id = ?, topic_message_id = ? WHERE id = ?",
            (thread_id, message_id, request_id),
        )

    async def approve_request(
        self,
        request_id: int,
        reviewer_telegram_id: int,
        reviewer_name: str,
    ) -> ApprovalOutcome:
        """اعتماد ذري للطلب مع التحقق المزدوج + قيد قاعدة البيانات لمنع السباقات."""
        now = utc_now_iso()
        try:
            async with self.db.transaction(immediate=True) as tx:
                req = await tx.fetchone(
                    "SELECT * FROM registration_requests WHERE id = ?", (request_id,)
                )
                if not req:
                    return ApprovalOutcome(False, "الطلب غير موجود.")
                if req["status"] != "pending":
                    return ApprovalOutcome(False, f"تمت معالجة هذا الطلب مسبقاً (الحالة: {req['status']}).")

                # التحقق مرة أخرى من خلو المنصب داخل المعاملة الذرية
                if req["group_id"] is not None:
                    occupied = await tx.fetchone(
                        "SELECT id FROM user_roles WHERE role_id = ? AND group_id = ? AND is_active = 1",
                        (req["role_id"], req["group_id"]),
                    )
                else:
                    occupied = await tx.fetchone(
                        """
                        SELECT id FROM user_roles
                        WHERE role_id = ? AND level_id = ? AND department_id = ?
                          AND group_id IS NULL AND is_active = 1
                        """,
                        (req["role_id"], req["level_id"], req["department_id"]),
                    )

                if occupied:
                    return ApprovalOutcome(False, "تعذر الاعتماد: المنصب أصبح مشغولاً بمسؤول آخر.")

                # إدراج الصفة النشطة (محمي أيضاً بفهرس UNIQUE الجزئي في SQLite)
                await tx.execute(
                    """
                    INSERT INTO user_roles
                    (user_id, role_id, level_id, department_id, group_id, is_active, approved_by_telegram_id, approved_at)
                    VALUES (?, ?, ?, ?, ?, 1, ?, ?)
                    """,
                    (
                        req["user_id"],
                        req["role_id"],
                        req["level_id"],
                        req["department_id"],
                        req["group_id"],
                        reviewer_telegram_id,
                        now,
                    ),
                )

                await tx.execute(
                    """
                    UPDATE registration_requests
                    SET status = 'approved',
                        reviewed_by_telegram_id = ?,
                        reviewed_by_name = ?,
                        reviewed_at = ?
                    WHERE id = ?
                    """,
                    (reviewer_telegram_id, reviewer_name, now, request_id),
                )
        except sqlite3.IntegrityError:
            return ApprovalOutcome(False, "تعذر الاعتماد: قيد قاعدة البيانات منع تكرار المنصب المشغول.")

        details = await self.get_request_details(request_id)
        await self.permissions.log_admin_action(
            actor_telegram_id=reviewer_telegram_id,
            actor_name=reviewer_name,
            action="approve_registration",
            target_type="registration_request",
            target_id=str(request_id),
            details={"user_id": details["user_id"] if details else None},
        )
        return ApprovalOutcome(True, "تم اعتماد المسؤول بنجاح.", details)

    async def reject_request(
        self,
        request_id: int,
        reviewer_telegram_id: int,
        reviewer_name: str,
        reason: Optional[str] = None,
    ) -> ApprovalOutcome:
        now = utc_now_iso()
        async with self.db.transaction(immediate=True) as tx:
            req = await tx.fetchone(
                "SELECT * FROM registration_requests WHERE id = ?", (request_id,)
            )
            if not req:
                return ApprovalOutcome(False, "الطلب غير موجود.")
            if req["status"] != "pending":
                return ApprovalOutcome(False, f"تمت معالجة هذا الطلب مسبقاً (الحالة: {req['status']}).")

            await tx.execute(
                """
                UPDATE registration_requests
                SET status = 'rejected',
                    reviewed_by_telegram_id = ?,
                    reviewed_by_name = ?,
                    reject_reason = ?,
                    reviewed_at = ?
                WHERE id = ?
                """,
                (reviewer_telegram_id, reviewer_name, reason, now, request_id),
            )

        details = await self.get_request_details(request_id)
        await self.permissions.log_admin_action(
            actor_telegram_id=reviewer_telegram_id,
            actor_name=reviewer_name,
            action="reject_registration",
            target_type="registration_request",
            target_id=str(request_id),
            details={"reason": reason or ""},
        )
        return ApprovalOutcome(True, "تم رفض الطلب.", details)

    async def revoke_user_roles(
        self,
        user_id: int,
        actor_telegram_id: int,
        actor_name: str,
        reason: str = "إزالة صفة من الإدارة",
    ) -> int:
        """إزالة الصفات النشطة للمستخدم (Soft Delete) مع الاحتفاظ الكامل بسجله ومراسلاته."""
        now = utc_now_iso()
        async with self.db.transaction(immediate=True) as tx:
            active_batch = await tx.fetchall(
                "SELECT id FROM user_roles WHERE user_id = ? AND is_active = 1", (user_id,)
            )
            active_org = await tx.fetchall(
                "SELECT id FROM role_assignments WHERE user_id = ? AND is_active = 1", (user_id,)
            )
            if active_batch:
                await tx.execute(
                    """
                    UPDATE user_roles
                    SET is_active = 0, revoked_by_telegram_id = ?, revoked_at = ?, revoke_reason = ?
                    WHERE user_id = ? AND is_active = 1
                    """,
                    (actor_telegram_id, now, reason, user_id),
                )
            if active_org:
                await tx.execute(
                    """
                    UPDATE role_assignments
                    SET is_active = 0, revoked_by_telegram_id = ?, revoked_at = ?
                    WHERE user_id = ? AND is_active = 1
                    """,
                    (actor_telegram_id, now, user_id),
                )

        total_revoked = len(active_batch) + len(active_org)
        if total_revoked > 0:
            await self.permissions.log_admin_action(
                actor_telegram_id=actor_telegram_id,
                actor_name=actor_name,
                action="revoke_official_roles",
                target_type="user",
                target_id=str(user_id),
                details={"revoked_count": total_revoked, "reason": reason},
            )
        return total_revoked

    async def search_users(self, query: str, limit: int = 10) -> List[Dict[str, Any]]:
        """البحث عن المستخدمين المسجلين (بالاسم أو الرقم الأكاديمي أو Telegram ID) لإدارة الصفات فقط."""
        q = query.strip()
        if not q:
            return []
        like = f"%{q}%"
        return await self.db.fetchall(
            """
            SELECT * FROM users
            WHERE full_name LIKE ? OR academic_id LIKE ? OR CAST(telegram_id AS TEXT) = ?
            ORDER BY updated_at DESC
            LIMIT ?
            """,
            (like, like, q, limit),
        )

    async def get_user_role_card(self, user_id: int) -> Optional[Dict[str, Any]]:
        """بطاقة بيانات المستخدم وصفاته النشطة (دون أي وصول لمحتوى الرسائل)."""
        user = await self.db.fetchone("SELECT * FROM users WHERE id = ?", (user_id,))
        if not user:
            return None
        user_roles = await self.db.fetchall(
            """
            SELECT ur.*, r.name_ar AS role_name, l.name AS level_name, d.code AS dept_code, g.code AS group_code
            FROM user_roles ur
            JOIN roles r ON r.id = ur.role_id
            JOIN levels l ON l.id = ur.level_id
            JOIN departments d ON d.id = ur.department_id
            LEFT JOIN groups g ON g.id = ur.group_id
            WHERE ur.user_id = ? AND ur.is_active = 1
            """,
            (user_id,),
        )
        org_roles = await self.db.fetchall(
            """
            SELECT ra.*, orl.name AS role_name, o.name AS org_name
            FROM role_assignments ra
            JOIN organization_roles orl ON orl.id = ra.organization_role_id
            JOIN organizations o ON o.id = orl.organization_id
            WHERE ra.user_id = ? AND ra.is_active = 1
            """,
            (user_id,),
        )
        return {
            "user": user,
            "user_roles": user_roles,
            "org_roles": org_roles,
        }
