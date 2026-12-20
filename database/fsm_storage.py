"""
تخزين حالات FSM داخل SQLite بدلاً من الذاكرة حتى لا تفقد الجلسات عند إعادة تشغيل البوت على Orihost.
"""

from __future__ import annotations

import json
from typing import Any, Dict, Optional

from aiogram.fsm.state import State
from aiogram.fsm.storage.base import BaseStorage, StateType, StorageKey

from database.db import Database
from utils.time_utils import utc_now_iso


class SQLiteFSMStorage(BaseStorage):
    def __init__(self, db: Database) -> None:
        self.db = db

    @staticmethod
    def _thread_id(key: StorageKey) -> int:
        return int(key.thread_id or 0)

    async def set_state(self, key: StorageKey, state: StateType = None) -> None:
        state_str = state.state if isinstance(state, State) else state
        now = utc_now_iso()
        await self.db.execute(
            """
            INSERT INTO fsm_states (bot_id, chat_id, user_id, thread_id, state, data_json, updated_at)
            VALUES (?, ?, ?, ?, ?, '{}', ?)
            ON CONFLICT (bot_id, chat_id, user_id, thread_id)
            DO UPDATE SET state = excluded.state, updated_at = excluded.updated_at
            """,
            (key.bot_id, key.chat_id, key.user_id, self._thread_id(key), state_str, now),
        )

    async def get_state(self, key: StorageKey) -> Optional[str]:
        row = await self.db.fetchone(
            """
            SELECT state FROM fsm_states
            WHERE bot_id = ? AND chat_id = ? AND user_id = ? AND thread_id = ?
            """,
            (key.bot_id, key.chat_id, key.user_id, self._thread_id(key)),
        )
        return row["state"] if row else None

    async def set_data(self, key: StorageKey, data: Dict[str, Any]) -> None:
        now = utc_now_iso()
        payload = json.dumps(data, ensure_ascii=False)
        await self.db.execute(
            """
            INSERT INTO fsm_states (bot_id, chat_id, user_id, thread_id, state, data_json, updated_at)
            VALUES (?, ?, ?, ?, NULL, ?, ?)
            ON CONFLICT (bot_id, chat_id, user_id, thread_id)
            DO UPDATE SET data_json = excluded.data_json, updated_at = excluded.updated_at
            """,
            (key.bot_id, key.chat_id, key.user_id, self._thread_id(key), payload, now),
        )

    async def get_data(self, key: StorageKey) -> Dict[str, Any]:
        row = await self.db.fetchone(
            """
            SELECT data_json FROM fsm_states
            WHERE bot_id = ? AND chat_id = ? AND user_id = ? AND thread_id = ?
            """,
            (key.bot_id, key.chat_id, key.user_id, self._thread_id(key)),
        )
        if not row or not row["data_json"]:
            return {}
        try:
            loaded = json.loads(row["data_json"])
            return loaded if isinstance(loaded, dict) else {}
        except json.JSONDecodeError:
            return {}

    async def close(self) -> None:
        # إدارة إغلاق قاعدة البيانات تتم مركزياً في main.py
        return None
