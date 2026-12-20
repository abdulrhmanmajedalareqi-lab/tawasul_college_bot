"""
نقطة التشغيل الرئيسية لبوت التواصل الإداري والأكاديمي للكلية (Orihost Ready).
التشغيل عبر Long Polling مع قفل عملية واحدة وإغلاق آمن لقاعدة البيانات SQLite.
"""

from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

from config import load_settings
from database.db import Database
from database.fsm_storage import SQLiteFSMStorage
from handlers import register_all_routers
from middlewares.album import AlbumMiddleware
from middlewares.authentication import AuthMiddleware
from middlewares.error_handler import ErrorHandlerMiddleware
from services.backup_service import BackupService
from services.conversation_service import ConversationService
from services.delivery_service import DeliveryService
from services.excel_service import ExcelImportService
from services.message_service import MessageService
from services.permission_service import PermissionService
from services.registration_service import RegistrationService
from utils.lock import SingleInstanceLock
from utils.logger import setup_logging


async def main() -> None:
    settings = load_settings(require_token=True)
    logger = setup_logging(
        log_path=settings.log_path,
        level=settings.log_level,
        secret_token=settings.bot_token,
    )

    instance_lock = SingleInstanceLock(settings.lock_path)
    instance_lock.acquire()
    logger.info("تم تفعيل قفل العملية الواحدة بنجاح (%s).", settings.lock_path)

    db = Database(settings.db_path)
    await db.connect()
    await db.init_schema_and_seed(
        college_name=settings.college_name,
        timezone=settings.timezone,
        developer_ids=settings.developer_ids,
    )
    logger.info("تمت تهيئة قاعدة البيانات SQLite بنجاح (%s).", settings.db_path)

    # تهيئة طبقة الخدمات
    permissions = PermissionService(db, settings.developer_ids)
    registration = RegistrationService(db, permissions)
    conversations = ConversationService(db)
    delivery = DeliveryService(conversations)
    messaging = MessageService(db, permissions, conversations, delivery)
    excel_service = ExcelImportService(db, permissions)
    backup_service = BackupService(
        db=db,
        backups_dir=settings.backups_dir,
        permissions=permissions,
        disk_warn_percent=settings.disk_free_warn_percent,
    )

    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    storage = SQLiteFSMStorage(db)
    dp = Dispatcher(storage=storage)

    # حقن التبعيات في جميع المعالجات
    dp.workflow_data.update(
        {
            "settings": settings,
            "db": db,
            "permissions": permissions,
            "registration": registration,
            "conversations": conversations,
            "delivery": delivery,
            "messaging": messaging,
            "excel_service": excel_service,
            "backup_service": backup_service,
        }
    )

    # تسجيل الوسائط (Middlewares)
    err_mw = ErrorHandlerMiddleware(developer_ids=settings.developer_ids)
    auth_mw = AuthMiddleware(permissions=permissions)
    album_mw = AlbumMiddleware(latency=0.8)

    dp.message.outer_middleware(err_mw)
    dp.callback_query.outer_middleware(err_mw)
    dp.message.middleware(auth_mw)
    dp.callback_query.middleware(auth_mw)
    dp.message.middleware(album_mw)

    register_all_routers(dp)

    logger.info("بدء تشغيل البوت عبر Long Polling...")
    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        logger.info("إغلاق البوت واتصالات قاعدة البيانات بأمان...")
        await bot.session.close()
        await db.close()
        instance_lock.release()
        logger.info("تم الإغلاق بأمان.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logging.getLogger("college_bot").info("تم إيقاف البوت.")
