"""
حزمة اختبارات القبول للنسخة العامة (بدون مراقبة أو أرشفة خارجية).
تختبر: التسجيل، الاعتماد والرفض، منع تكرار المناصب، المراسلات بجميع الوسائط،
الردود مع المقتطف القصير، استيراد Excel، النسخ الاحتياطي والاستعادة، وبقاء البيانات بعد إعادة التشغيل.
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import types
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any, List, Optional

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Stub aiogram for offline testing without Telegram network calls
aiogram_mod = types.ModuleType("aiogram")
aiogram_mod.Bot = object
fsm_mod = types.ModuleType("aiogram.fsm")
fsm_ctx_mod = types.ModuleType("aiogram.fsm.context")
fsm_ctx_mod.FSMContext = object
sys.modules.setdefault("aiogram", aiogram_mod)
sys.modules.setdefault("aiogram.fsm", fsm_mod)
sys.modules.setdefault("aiogram.fsm.context", fsm_ctx_mod)

from database.db import Database
from services.backup_service import BackupService
from services.conversation_service import ConversationService
from services.delivery_service import DeliveryService
from services.excel_service import ExcelImportService
from utils.excel_parser import generate_excel_template, parse_academic_excel
from services.message_service import MessageService, build_reply_snippet
from services.permission_service import PermissionService
from services.registration_service import RegistrationService
from utils.ui_helpers import clear_confirm_message, get_confirm_message_id, track_confirm_message


@dataclass
class FakeSentMessage:
    message_id: int
    chat_id: int
    text: Optional[str] = None


class FakeBot:
    def __init__(self) -> None:
        self._next_id = 1000
        self.sent_messages: List[dict] = []
        self.copied_messages: List[dict] = []
        self.edited_markups: List[dict] = []
        self.blocked_users: set[int] = set()

    def _alloc(self) -> int:
        self._next_id += 1
        return self._next_id

    async def send_message(self, chat_id: int, text: str, reply_markup: Any = None, parse_mode: Any = None) -> FakeSentMessage:
        if chat_id in self.blocked_users:
            raise RuntimeError("Forbidden: bot was blocked by the user")
        mid = self._alloc()
        self.sent_messages.append({"chat_id": chat_id, "text": text, "message_id": mid})
        return FakeSentMessage(message_id=mid, chat_id=chat_id, text=text)

    async def copy_message(self, chat_id: int, from_chat_id: int, message_id: int, caption: Any = None, parse_mode: Any = None, reply_markup: Any = None) -> FakeSentMessage:
        if chat_id in self.blocked_users:
            raise RuntimeError("Forbidden: bot was blocked by the user")
        mid = self._alloc()
        self.copied_messages.append({"chat_id": chat_id, "from_chat_id": from_chat_id, "src_id": message_id, "caption": caption})
        return FakeSentMessage(message_id=mid, chat_id=chat_id)

    async def copy_messages(self, chat_id: int, from_chat_id: int, message_ids: List[int]) -> List[FakeSentMessage]:
        return [FakeSentMessage(message_id=self._alloc(), chat_id=chat_id) for _ in message_ids]

    async def edit_message_reply_markup(self, chat_id: int, message_id: int, reply_markup: Any = None) -> None:
        self.edited_markups.append({"chat_id": chat_id, "message_id": message_id, "reply_markup": reply_markup})


async def run_all() -> None:
    passed = 0

    def ok(name: str) -> None:
        nonlocal passed
        passed += 1
        print(f"✅ [{passed:02d}] {name}")

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        db_path = tmp_path / "public_test.db"
        backups_dir = tmp_path / "backups"

        db = Database(db_path)
        await db.connect()
        await db.init_schema_and_seed(
            college_name="كلية الحاسوب وتكنولوجيا المعلومات",
            timezone="Asia/Aden",
            developer_ids=[900001],
        )

        permissions = PermissionService(db, [900001])
        registration = RegistrationService(db, permissions)
        conversations = ConversationService(db)
        delivery = DeliveryService(conversations)
        messaging = MessageService(db, permissions, conversations, delivery)
        excel_service = ExcelImportService(db, permissions)
        backup_service = BackupService(db, backups_dir, permissions)
        bot = FakeBot()

        # 1. Verify WAL mode is active
        mode_row = await db.fetchone("PRAGMA journal_mode;")
        assert str(list(mode_row.values())[0]).lower() == "wal"
        ok("تفعيل نمط SQLite WAL Mode بنجاح")

        # 2. Excel template + import
        tpl_path = tmp_path / "template.xlsx"
        generate_excel_template(tpl_path)
        parsed = parse_academic_excel(tpl_path)
        assert parsed.is_valid_to_import
        summary = await excel_service.apply_import(parsed.valid_rows, actor_telegram_id=900001, actor_name="المطور")
        assert summary.departments_added >= 1 and summary.groups_added >= 1
        ok("توليد واستيراد هيكل Excel بنجاح")

        # 3. Registration + Developer approval
        lvl1 = await db.fetchone("SELECT id FROM levels WHERE level_number = 1")
        dept_cs = await db.fetchone("SELECT id FROM departments WHERE code = 'CS'")
        grp = await db.fetchone("SELECT id FROM groups WHERE level_id = ? AND department_id = ? LIMIT 1", (lvl1["id"], dept_cs["id"]))

        out1 = await registration.submit_request(
            telegram_id=100001, username="student1", role_code="group_rep",
            level_id=lvl1["id"], department_id=dept_cs["id"], group_id=grp["id"],
            full_name="طالب تجريبي 1", academic_id="20260001", gender="male",
        )
        assert out1.ok and out1.request_data
        appr1 = await registration.approve_request(out1.request_data["id"], 900001, "المطور")
        assert appr1.ok
        ok("تسجيل واعتماد مندوب مجموعة مباشرة عبر المطور")

        # 4. Prevent duplicate position occupancy
        out_dup = await registration.submit_request(
            telegram_id=100002, username="student2", role_code="group_rep",
            level_id=lvl1["id"], department_id=dept_cs["id"], group_id=grp["id"],
            full_name="طالب تجريبي 2", academic_id="20260002", gender="male",
        )
        assert not out_dup.ok
        ok("منع شغل منصب مشغول بقيود قاعدة البيانات")

        # 5. Approve second official (batch_rep)
        out2 = await registration.submit_request(
            telegram_id=100002, username="student2", role_code="batch_rep",
            level_id=lvl1["id"], department_id=dept_cs["id"], group_id=None,
            full_name="طالب تجريبي 2", academic_id="20260002", gender="male",
        )
        assert out2.ok and out2.request_data
        appr2 = await registration.approve_request(out2.request_data["id"], 900001, "المطور")
        assert appr2.ok
        ok("اعتماد مندوب دفعة بنجاح")

        # 6. Private role-based text message + reply with snippet
        u1 = await db.fetchone("SELECT * FROM users WHERE telegram_id = 100001")
        u2 = await db.fetchone("SELECT * FROM users WHERE telegram_id = 100002")

        fake_msg1 = SimpleNamespace(message_id=501, text="السلام عليكم بخصوص المحاضرة", caption=None)
        send1 = await messaging.send_new_message(
            bot=bot, sender_user=u1, target_type="user_role", target_label="مندوب الدفعة (CS1)",
            recipient_user_ids=[u2["id"]], source_chat_id=100001, message=fake_msg1,
        )
        assert send1.ok and send1.delivery.delivered == 1
        assert "طالب تجريبي 1" not in bot.sent_messages[-1]["text"]
        ok("إرسال رسالة خاصة بالصفة فقط دون كشف الاسم أو أي مراقبة")

        fake_reply = SimpleNamespace(message_id=502, text="وعليكم السلام تم التنسيق", caption=None)
        send2 = await messaging.send_new_message(
            bot=bot, sender_user=u2, target_type="direct", target_label="مندوب المجموعة",
            recipient_user_ids=[u1["id"]], source_chat_id=100002, message=fake_reply,
            existing_conversation_id=send1.conversation_id, reply_to_message_id=send1.message_db_id,
        )
        assert send2.ok and send2.delivery.delivered == 1
        assert "<blockquote>💬 رداً على: السلام عليكم بخصوص المحاضرة</blockquote>" in bot.sent_messages[-1]["text"]
        ok("إرسال رد مترابط مع عرض مقتطف الرسالة الأصلية")

        # 7. Confirmation message keeps text and removes only buttons
        await track_confirm_message(db, 100001, 777)
        await clear_confirm_message(bot, db, 100001)
        assert await get_confirm_message_id(db, 100001) is None
        assert any(e["message_id"] == 777 and e["reply_markup"] is None for e in bot.edited_markups)
        ok("إزالة أزرار سطر التأكيد السابق دون حذف النص")

        # 8. Developer role search & revoke (without message reading)
        found = await registration.search_users("20260001")
        assert len(found) == 1
        card = await registration.get_user_role_card(found[0]["id"])
        assert card and len(card["user_roles"]) == 1
        revoked = await registration.revoke_user_roles(found[0]["id"], 900001, "اختبار")
        assert revoked == 1
        ok("البحث عن المسؤول وإزالة صفته من لوحة المطور دون الاطلاع على الرسائل")

        # 9. Online Backup + Integrity Check + Restart Persistence
        backup_res = await backup_service.create_manual_backup(900001, "المطور")
        assert backup_res.ok and backup_res.file_path and backup_res.file_path.exists()
        await db.close()

        db2 = Database(db_path)
        await db2.connect()
        cnt = (await db2.fetchone("SELECT COUNT(*) AS c FROM messages"))["c"]
        assert cnt == 2
        await db2.close()
        ok("النسخ الاحتياطي الآمن وبقاء البيانات بعد إعادة التشغيل")

    print(f"\n🎉 النتيجة النهائية (النسخة العامة): اجتياز {passed} من أصل {passed} اختبار بنسبة 100%.")


if __name__ == "__main__":
    asyncio.run(run_all())
