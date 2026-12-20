"""
خدمة تنسيق إرسال الرسائل والردود بالكامل:
- تمنع تماماً مراسلة المستخدم لنفسه.
- تمرر نوع الرسالة والنص ومقتطف الرسالة الأصلية (عند الرد) لدمج البيانات والمحتوى في رسالة واحدة.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from database.db import Database
from services.conversation_service import ConversationService
from services.delivery_service import DeliveryService, DeliverySummary
from services.permission_service import PermissionService


_MEDIA_SNIPPET_LABELS: Dict[str, str] = {
    "photo": "📷 صورة",
    "video": "🎥 فيديو",
    "document": "📄 ملف",
    "voice": "🎤 رسالة صوتية",
    "audio": "🎵 ملف صوتي",
    "sticker": "🧩 ملصق",
    "animation": "🎞 صورة متحركة",
    "video_note": "📹 رسالة مرئية",
    "media_group": "📎 ألبوم وسائط",
    "contact": "👤 جهة اتصال",
    "location": "📍 موقع",
}


def build_reply_snippet(
    message_type: Optional[str],
    text_content: Optional[str],
    file_name: Optional[str] = None,
    max_len: int = 45,
) -> Optional[str]:
    """يبني مقتطفاً قصيراً من الرسالة التي تم الرد عليها لعرضه داخل بطاقة الرد."""
    cleaned = " ".join(str(text_content or "").split()).strip()
    if cleaned:
        if len(cleaned) > max_len:
            return cleaned[: max_len - 3].rstrip() + "..."
        return cleaned

    mtype = str(message_type or "").strip().lower()
    base = _MEDIA_SNIPPET_LABELS.get(mtype)
    if not base:
        return None

    if mtype == "document" and file_name:
        fname = " ".join(str(file_name).split()).strip()
        combined = f"{base}: {fname}"
        if len(combined) > max_len:
            return combined[: max_len - 3].rstrip() + "..."
        return combined
    return base


@dataclass
class SendResult:
    ok: bool
    conversation_id: int
    message_db_id: int
    is_duplicate: bool
    delivery: DeliverySummary
    self_message_blocked: bool = False


def extract_message_metadata(message: Any, album_messages: Optional[List[Any]] = None) -> Dict[str, Any]:
    if album_messages and len(album_messages) > 1:
        first = album_messages[0]
        caption = next((m.caption for m in album_messages if getattr(m, "caption", None)), None)
        file_id = None
        if getattr(first, "photo", None):
            file_id = first.photo[-1].file_id
        elif getattr(first, "video", None):
            file_id = first.video.file_id
        elif getattr(first, "document", None):
            file_id = first.document.file_id
        return {
            "message_type": "media_group",
            "text_content": caption,
            "file_id": file_id,
            "file_name": None,
            "file_size": None,
            "media_group_id": getattr(first, "media_group_id", None),
            "source_message_ids": [int(m.message_id) for m in album_messages],
        }

    msg_type = "text"
    text_content = getattr(message, "text", None) or getattr(message, "caption", None)
    file_id = None
    file_name = None
    file_size = None

    if getattr(message, "photo", None):
        msg_type = "photo"
        largest = message.photo[-1]
        file_id = largest.file_id
        file_size = getattr(largest, "file_size", None)
    elif getattr(message, "video", None):
        msg_type = "video"
        file_id = message.video.file_id
        file_name = getattr(message.video, "file_name", None)
        file_size = getattr(message.video, "file_size", None)
    elif getattr(message, "document", None):
        msg_type = "document"
        file_id = message.document.file_id
        file_name = getattr(message.document, "file_name", None)
        file_size = getattr(message.document, "file_size", None)
    elif getattr(message, "voice", None):
        msg_type = "voice"
        file_id = message.voice.file_id
        file_size = getattr(message.voice, "file_size", None)
    elif getattr(message, "audio", None):
        msg_type = "audio"
        file_id = message.audio.file_id
        file_name = getattr(message.audio, "file_name", None)
        file_size = getattr(message.audio, "file_size", None)
    elif getattr(message, "sticker", None):
        msg_type = "sticker"
        file_id = message.sticker.file_id
        file_size = getattr(message.sticker, "file_size", None)
    elif getattr(message, "animation", None):
        msg_type = "animation"
        file_id = message.animation.file_id
        file_name = getattr(message.animation, "file_name", None)
        file_size = getattr(message.animation, "file_size", None)
    elif getattr(message, "video_note", None):
        msg_type = "video_note"
        file_id = message.video_note.file_id
        file_size = getattr(message.video_note, "file_size", None)
    elif getattr(message, "contact", None):
        msg_type = "contact"
        c = message.contact
        text_content = f"جهة اتصال: {getattr(c, 'first_name', '')} {getattr(c, 'phone_number', '')}".strip()
    elif getattr(message, "location", None):
        msg_type = "location"
        loc = message.location
        text_content = f"موقع: {getattr(loc, 'latitude', '')}, {getattr(loc, 'longitude', '')}"
    elif getattr(message, "text", None) is None:
        msg_type = "unsupported"

    return {
        "message_type": msg_type,
        "text_content": text_content,
        "file_id": file_id,
        "file_name": file_name,
        "file_size": file_size,
        "media_group_id": getattr(message, "media_group_id", None),
        "source_message_ids": [int(message.message_id)],
    }


class MessageService:
    def __init__(
        self,
        db: Database,
        permissions: PermissionService,
        conversations: ConversationService,
        delivery: DeliveryService,
    ) -> None:
        self.db = db
        self.permissions = permissions
        self.conversations = conversations
        self.delivery = delivery

    async def send_new_message(
        self,
        bot: Any,
        sender_user: Dict[str, Any],
        target_type: str,
        target_label: str,
        recipient_user_ids: List[int],
        source_chat_id: int,
        message: Any,
        album_messages: Optional[List[Any]] = None,
        target_ref_id: Optional[int] = None,
        target_org_id: Optional[int] = None,
        category: Optional[str] = None,
        existing_conversation_id: Optional[int] = None,
        reply_to_message_id: Optional[int] = None,
        reply_button_factory: Any = None,
    ) -> SendResult:
        meta = extract_message_metadata(message, album_messages)
        sender_user_id = int(sender_user["id"])
        sender_role_label = await self.permissions.get_user_role_label(sender_user_id)
        sender_full_name = sender_user.get("full_name") or f"ID:{sender_user['telegram_id']}"

        # منع مراسلة المستخدم لنفسه منعاً باتاً
        clean_recipients = [uid for uid in dict.fromkeys(recipient_user_ids) if int(uid) != sender_user_id]
        if not clean_recipients:
            return SendResult(
                ok=False,
                conversation_id=0,
                message_db_id=0,
                is_duplicate=False,
                delivery=DeliverySummary(total=0, delivered=0, failed=0, errors=[]),
                self_message_blocked=True,
            )

        if existing_conversation_id is not None:
            conversation_id = existing_conversation_id
        else:
            conversation_id = await self.conversations.create_conversation(
                initiator_user_id=sender_user_id,
                initiator_role_label=sender_role_label,
                target_type=target_type,
                target_label=target_label,
                target_ref_id=target_ref_id,
                category=category,
            )

        mg_id = meta["media_group_id"]
        idempotency_key = (
            f"mg:{source_chat_id}:{mg_id}"
            if mg_id
            else f"msg:{source_chat_id}:{meta['source_message_ids'][0]}"
        )

        msg_db_id, is_new = await self.conversations.record_message_with_recipients(
            idempotency_key=idempotency_key,
            conversation_id=conversation_id,
            sender_user_id=sender_user_id,
            sender_role_label=sender_role_label,
            recipient_label=target_label,
            recipient_user_ids=clean_recipients,
            message_type=meta["message_type"],
            text_content=meta["text_content"],
            file_id=meta["file_id"],
            file_name=meta["file_name"],
            file_size=meta["file_size"],
            media_group_id=mg_id,
            original_chat_id=source_chat_id,
            original_message_id=meta["source_message_ids"][0],
            reply_to_message_id=reply_to_message_id,
        )

        if not is_new:
            return SendResult(
                ok=True,
                conversation_id=conversation_id,
                message_db_id=msg_db_id,
                is_duplicate=True,
                delivery=DeliverySummary(total=0, delivered=0, failed=0, errors=[]),
            )

        is_reply = reply_to_message_id is not None
        reply_snippet: Optional[str] = None
        if is_reply:
            orig_row = await self.db.fetchone(
                "SELECT message_type, text_content, file_name FROM messages WHERE id = ?",
                (int(reply_to_message_id),),
            )
            if orig_row:
                reply_snippet = build_reply_snippet(
                    orig_row.get("message_type"),
                    orig_row.get("text_content"),
                    orig_row.get("file_name"),
                )

        delivery_summary = await self.delivery.deliver_message_to_recipients(
            bot=bot,
            message_db_id=msg_db_id,
            conversation_id=conversation_id,
            sender_role_label=sender_role_label,
            sender_full_name=sender_full_name,
            source_chat_id=source_chat_id,
            source_message_ids=meta["source_message_ids"],
            message_type=meta["message_type"],
            text_content=meta["text_content"],
            is_reply=is_reply,
            reply_snippet=reply_snippet,
            reply_button_factory=reply_button_factory,
        )

        return SendResult(
            ok=delivery_summary.delivered > 0,
            conversation_id=conversation_id,
            message_db_id=msg_db_id,
            is_duplicate=False,
            delivery=delivery_summary,
        )
