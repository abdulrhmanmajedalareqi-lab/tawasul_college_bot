"""
خدمة تسليم الرسائل والوسائط والألبومات إلى المستلمين كرسالة واحدة مدمجة:
- تعرض الصفة فقط (دون الاسم أو الرقم الأكاديمي أو رقم المراسلة حفاظاً على الخصوصية التامة).
- تدمج بيانات المرسل ومقتطف الرسالة الأصلية (عند الرد) أعلى الرسالة في رسالة واحدة للنصوص والوسائط الداعمة للـ caption.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any, List, Optional

from services.conversation_service import ConversationService
from utils.telegram_retry import tg_call
from utils.validators import escape_html


logger = logging.getLogger(__name__)

CAPTION_SUPPORTED_TYPES = {"photo", "video", "document", "audio", "voice", "animation"}


@dataclass
class DeliverySummary:
    total: int
    delivered: int
    failed: int
    errors: List[str]


def _build_combined_caption(header_html: str, orig_caption: Optional[str]) -> str:
    if orig_caption:
        combined = f"{header_html}\n\n{escape_html(orig_caption)}"
    else:
        combined = header_html
    if len(combined) > 1020:
        combined = combined[:1017] + "..."
    return combined


class DeliveryService:
    def __init__(self, conversations: ConversationService) -> None:
        self.conversations = conversations

    @staticmethod
    def _classify_telegram_error(exc: Exception) -> str:
        msg = str(exc).lower()
        if "blocked" in msg or "deactivated" in msg or "forbidden" in msg:
            return "blocked"
        if "chat not found" in msg or "can't initiate conversation" in msg:
            return "not_started"
        return "failed"

    async def deliver_message_to_recipients(
        self,
        bot: Any,
        message_db_id: int,
        conversation_id: int,
        sender_role_label: str,
        sender_full_name: str,
        source_chat_id: int,
        source_message_ids: List[int],
        message_type: str = "text",
        text_content: Optional[str] = None,
        is_reply: bool = False,
        reply_snippet: Optional[str] = None,
        reply_button_factory: Any = None,
    ) -> DeliverySummary:
        """
        يسلّم الرسالة للمستلمين كرسالة واحدة تحتوي على الصفة فقط أعلى المحتوى (دون الاسم أو رقم المراسلة).
        """
        pending = await self.conversations.get_pending_mappings(message_db_id)
        delivered_count = 0
        failed_count = 0
        errors: List[str] = []

        title = "↩️ <b>رد جديد</b>" if is_reply else "📩 <b>رسالة جديدة</b>"
        header_lines = [title, f"<b>من:</b> {escape_html(sender_role_label)}"]
        if is_reply and reply_snippet:
            header_lines.append(f"<blockquote>💬 رداً على: {escape_html(reply_snippet)}</blockquote>")
        header_text = "\n".join(header_lines)

        for idx, mapping in enumerate(pending):
            recipient_chat_id = int(mapping["recipient_telegram_id"])
            mapping_id = int(mapping["id"])
            reply_markup = reply_button_factory(mapping_id) if reply_button_factory else None

            if idx > 0:
                await asyncio.sleep(0.05)

            try:
                if len(source_message_ids) == 1 and message_type == "text":
                    # رسالة نصية واحدة مدمجة (البيانات أعلاها + النص)
                    full_text = f"{header_text}\n\n{escape_html(text_content or '')}"
                    sent = await tg_call(
                        lambda rc=recipient_chat_id, ft=full_text, rm=reply_markup: bot.send_message(
                            chat_id=rc,
                            text=ft,
                            reply_markup=rm,
                            parse_mode="HTML",
                        )
                    )
                    delivered_msg_id = int(getattr(sent, "message_id", sent))

                elif len(source_message_ids) == 1 and message_type in CAPTION_SUPPORTED_TYPES:
                    # وسائط تدعم التعليق (صورة/فيديو/ملف/صوت/GIF): رسالة واحدة مدمجة
                    combined_cap = _build_combined_caption(header_text, text_content)
                    copied = await tg_call(
                        lambda rc=recipient_chat_id, cap=combined_cap, rm=reply_markup: bot.copy_message(
                            chat_id=rc,
                            from_chat_id=source_chat_id,
                            message_id=source_message_ids[0],
                            caption=cap,
                            parse_mode="HTML",
                            reply_markup=rm,
                        )
                    )
                    delivered_msg_id = int(getattr(copied, "message_id", copied))

                elif len(source_message_ids) == 1:
                    # وسائط لا تدعم caption في Telegram (ملصق/فيديو دائري/موقع/جهة اتصال)
                    await tg_call(
                        lambda rc=recipient_chat_id: bot.send_message(
                            chat_id=rc,
                            text=header_text,
                            parse_mode="HTML",
                        )
                    )
                    copied = await tg_call(
                        lambda rc=recipient_chat_id, rm=reply_markup: bot.copy_message(
                            chat_id=rc,
                            from_chat_id=source_chat_id,
                            message_id=source_message_ids[0],
                            reply_markup=rm,
                        )
                    )
                    delivered_msg_id = int(getattr(copied, "message_id", copied))

                else:
                    # ألبوم متعدد الوسائط
                    copied_list = await tg_call(
                        lambda rc=recipient_chat_id: bot.copy_messages(
                            chat_id=rc,
                            from_chat_id=source_chat_id,
                            message_ids=sorted(source_message_ids),
                        )
                    )
                    ctrl_text = f"{header_text}\n📎 ألبوم ({len(source_message_ids)} وسائط)"
                    ctrl = await tg_call(
                        lambda rc=recipient_chat_id, ct=ctrl_text, rm=reply_markup: bot.send_message(
                            chat_id=rc,
                            text=ct,
                            reply_markup=rm,
                            parse_mode="HTML",
                        )
                    )
                    delivered_msg_id = int(
                        getattr(ctrl, "message_id", getattr(copied_list[0], "message_id", 0))
                    )

                await self.conversations.mark_mapping_delivered(
                    mapping_id=mapping_id,
                    delivered_chat_id=recipient_chat_id,
                    delivered_message_id=delivered_msg_id,
                )
                delivered_count += 1
            except Exception as exc:
                status = self._classify_telegram_error(exc)
                await self.conversations.mark_mapping_failed(mapping_id, status, str(exc))
                failed_count += 1
                errors.append(f"{mapping.get('recipient_full_name') or recipient_chat_id}: {status}")
                logger.warning("فشل تسليم الرسالة %s إلى %s: %s", message_db_id, recipient_chat_id, exc)

        return DeliverySummary(
            total=len(pending),
            delivered=delivered_count,
            failed=failed_count,
            errors=errors,
        )
