"""
وسيط التحقق من الهوية والصلاحيات (Authentication Middleware):
يحقن سجل المستخدم وحالة اعتماده وصلاحية المطور في بيانات كل تحديث.
"""

from __future__ import annotations

from typing import Any, Awaitable, Callable, Dict

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject

from services.permission_service import PermissionService


class AuthMiddleware(BaseMiddleware):
    def __init__(self, permissions: PermissionService) -> None:
        self.permissions = permissions

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        from_user = getattr(event, "from_user", None)
        if from_user is not None:
            full_name = " ".join(
                p for p in [getattr(from_user, "first_name", ""), getattr(from_user, "last_name", "")] if p
            )
            db_user = await self.permissions.get_or_create_user(
                telegram_id=from_user.id,
                full_name=full_name,
                username=getattr(from_user, "username", None),
            )
            is_dev = await self.permissions.is_developer(from_user.id)
            is_approved = await self.permissions.is_approved_official(from_user.id)
            data["db_user"] = db_user
            data["is_developer"] = is_dev
            data["is_approved"] = is_approved

        return await handler(event, data)
