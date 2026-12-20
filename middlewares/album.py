"""
وسيط تجميع الألبومات (Media Group Middleware):
يجمع الرسائل التي تحمل نفس media_group_id لفترة قصيرة ثم يمررها مرة واحدة كقائمة album.
"""

from __future__ import annotations

import asyncio
from typing import Any, Awaitable, Callable, Dict, List

from aiogram import BaseMiddleware
from aiogram.types import Message


class AlbumMiddleware(BaseMiddleware):
    def __init__(self, latency: float = 0.8) -> None:
        self.latency = latency
        self._albums: Dict[str, List[Message]] = {}

    async def __call__(
        self,
        handler: Callable[[Message, Dict[str, Any]], Awaitable[Any]],
        event: Message,
        data: Dict[str, Any],
    ) -> Any:
        if not isinstance(event, Message) or not event.media_group_id:
            return await handler(event, data)

        mg_id = str(event.media_group_id)
        if mg_id in self._albums:
            self._albums[mg_id].append(event)
            return None

        self._albums[mg_id] = [event]
        await asyncio.sleep(self.latency)
        album = sorted(self._albums.pop(mg_id, [event]), key=lambda m: m.message_id)
        data["album"] = album
        return await handler(event, data)
