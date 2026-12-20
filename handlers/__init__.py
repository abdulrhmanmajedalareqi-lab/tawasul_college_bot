"""تسجيل جميع موجهات المعالجات (Routers) بالترتيب الصحيح."""

from __future__ import annotations

from aiogram import Dispatcher

from handlers import (
    college_admins,
    developer,
    excel,
    messaging,
    registration,
    replies,
    representatives,
    start,
)


def register_all_routers(dp: Dispatcher) -> None:
    dp.include_router(start.router)
    dp.include_router(developer.router)
    dp.include_router(excel.router)
    dp.include_router(registration.router)
    dp.include_router(representatives.router)
    dp.include_router(college_admins.router)
    dp.include_router(replies.router)
    dp.include_router(messaging.router)
