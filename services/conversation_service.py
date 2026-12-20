"""
خدمة المحادثات وربط الرسائل (Message Mapping) وسجلات المراسلات.
تضمن عدم اختلاط المحادثات المتعددة بين نفس الطرفين وتوفر Idempotency لكل إرسال.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

from database.db import Database
from utils.time_utils import utc_now_iso


class ConversationService:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def create_conversation(
        self,
        initiator_user_id: int,
        initiator_role_label: str,
        target_type: str,
        target_label: str,
        target_ref_id: Optional[int] = None,
        category: Optional[str] = None,
    ) -> int:
        now = utc_now_iso()
        return await self.db.execute(
            """
            INSERT INTO conversations
            (initiator_user_id, initiator_role_label, target_type, target_ref_id, target_label, category, status, created_at, last_message_at)
            VALUES (?, ?, ?, ?, ?, ?, 'open', ?, ?)
            """,
            (
                initiator_user_id,
                initiator_role_label,
                target_type,
                target_ref_id,
                target_label,
                category,
                now,
                now,
            ),
        )

    async def get_conversation(self, conversation_id: int) -> Optional[Dict[str, Any]]:
        return await self.db.fetchone(
            "SELECT * FROM conversations WHERE id = ?", (conversation_id,)
        )

    async def record_message_with_recipients(
        self,
        idempotency_key: str,
        conversation_id: int,
        sender_user_id: int,
        sender_role_label: str,
        recipient_label: str,
        recipient_user_ids: List[int],
        message_type: str,
        text_content: Optional[str],
        file_id: Optional[str],
        file_name: Optional[str],
        file_size: Optional[int],
        media_group_id: Optional[str],
        original_chat_id: int,
        original_message_id: int,
        reply_to_message_id: Optional[int] = None,
    ) -> Tuple[int, bool]:
        """
        يسجل الرسالة ومستلميها وسجل الأرشيف المعلق داخل معاملة واحدة.
        يرجع (message_id, is_new). إذا كان idempotency_key موجوداً مسبقاً يرجع (existing_id, False).
        """
        existing = await self.db.fetchone(
            "SELECT id FROM messages WHERE idempotency_key = ?", (idempotency_key,)
        )
        if existing:
            return int(existing["id"]), False

        now = utc_now_iso()
        try:
            async with self.db.transaction(immediate=True) as tx:
                msg_id = await tx.execute(
                    """
                    INSERT INTO messages
                    (idempotency_key, conversation_id, sender_user_id, sender_role_label, recipient_label,
                     reply_to_message_id, message_type, text_content, file_id, file_name, file_size,
                     media_group_id, original_chat_id, original_message_id, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        idempotency_key,
                        conversation_id,
                        sender_user_id,
                        sender_role_label,
                        recipient_label,
                        reply_to_message_id,
                        message_type,
                        text_content,
                        file_id,
                        file_name,
                        file_size,
                        media_group_id,
                        original_chat_id,
                        original_message_id,
                        now,
                    ),
                )

                for rec_uid in dict.fromkeys(recipient_user_ids):
                    await tx.execute(
                        """
                        INSERT OR IGNORE INTO message_mappings
                        (message_id, conversation_id, sender_user_id, recipient_user_id,
                         original_message_id, reply_to_message_id, message_type, delivered, delivery_status, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, 0, 'pending', ?)
                        """,
                        (
                            msg_id,
                            conversation_id,
                            sender_user_id,
                            rec_uid,
                            original_message_id,
                            reply_to_message_id,
                            message_type,
                            now,
                        ),
                    )

                await tx.execute(
                    "UPDATE conversations SET last_message_at = ? WHERE id = ?",
                    (now, conversation_id),
                )
        except sqlite3.IntegrityError:
            dup = await self.db.fetchone(
                "SELECT id FROM messages WHERE idempotency_key = ?", (idempotency_key,)
            )
            if dup:
                return int(dup["id"]), False
            raise

        return msg_id, True

    async def get_mapping_for_reply(self, mapping_id: int) -> Optional[Dict[str, Any]]:
        """استرجاع سجل الربط للتحقق من هوية المستلم الأصلي عند الضغط على زر الرد."""
        return await self.db.fetchone(
            """
            SELECT mm.*, m.sender_role_label, m.recipient_label, m.text_content, m.message_type,
                   su.telegram_id AS sender_telegram_id, su.full_name AS sender_full_name,
                   ru.telegram_id AS recipient_telegram_id, ru.full_name AS recipient_full_name
            FROM message_mappings mm
            JOIN messages m ON m.id = mm.message_id
            JOIN users su ON su.id = mm.sender_user_id
            JOIN users ru ON ru.id = mm.recipient_user_id
            JOIN conversations c ON c.id = mm.conversation_id
            WHERE mm.id = ?
            """,
            (mapping_id,),
        )

    async def get_pending_mappings(self, message_id: int) -> List[Dict[str, Any]]:
        return await self.db.fetchall(
            """
            SELECT mm.*, u.telegram_id AS recipient_telegram_id, u.full_name AS recipient_full_name
            FROM message_mappings mm
            JOIN users u ON u.id = mm.recipient_user_id
            WHERE mm.message_id = ? AND mm.delivered = 0
            """,
            (message_id,),
        )

    async def mark_mapping_delivered(
        self,
        mapping_id: int,
        delivered_chat_id: int,
        delivered_message_id: int,
    ) -> None:
        await self.db.execute(
            """
            UPDATE message_mappings
            SET delivered = 1,
                delivery_status = 'delivered',
                delivered_chat_id = ?,
                delivered_message_id = ?,
                delivery_error = NULL,
                delivered_at = ?
            WHERE id = ?
            """,
            (delivered_chat_id, delivered_message_id, utc_now_iso(), mapping_id),
        )

    async def mark_mapping_failed(
        self,
        mapping_id: int,
        status: str,
        error_text: str,
    ) -> None:
        await self.db.execute(
            """
            UPDATE message_mappings
            SET delivered = 0,
                delivery_status = ?,
                delivery_error = ?,
                retry_count = retry_count + 1
            WHERE id = ?
            """,
            (status, error_text[:500], mapping_id),
        )

    async def get_sent_messages_for_user(self, user_id: int, limit: int = 20) -> List[Dict[str, Any]]:
        return await self.db.fetchall(
            """
            SELECT m.*
            FROM messages m
            WHERE m.sender_user_id = ?
            ORDER BY m.created_at DESC
            LIMIT ?
            """,
            (user_id, limit),
        )

    async def get_received_messages_for_user(self, user_id: int, limit: int = 20) -> List[Dict[str, Any]]:
        return await self.db.fetchall(
            """
            SELECT m.*, mm.delivery_status, mm.delivered,
                   su.full_name AS sender_full_name
            FROM message_mappings mm
            JOIN messages m ON m.id = mm.message_id
            JOIN users su ON su.id = m.sender_user_id
            WHERE mm.recipient_user_id = ?
            ORDER BY m.created_at DESC
            LIMIT ?
            """,
            (user_id, limit),
        )

    async def get_recent_conversations_for_user(self, user_id: int, limit: int = 10) -> List[Dict[str, Any]]:
        return await self.db.fetchall(
            """
            SELECT DISTINCT c.*
            FROM conversations c
            LEFT JOIN messages m ON m.conversation_id = c.id
            LEFT JOIN message_mappings mm ON mm.conversation_id = c.id
            WHERE c.initiator_user_id = ? OR m.sender_user_id = ? OR mm.recipient_user_id = ?
            ORDER BY c.last_message_at DESC
            LIMIT ?
            """,
            (user_id, user_id, user_id, limit),
        )
