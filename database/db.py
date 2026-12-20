"""
محرك قاعدة بيانات SQLite غير متزامن (Async) مصمم خصيصاً لبيئة Orihost:
- يعمل عبر خيط مخصص واحد (Single-Worker ThreadPoolExecutor) لمنع أخطاء القفل المتزامن.
- يفعّل Foreign Keys وWAL Mode وbusy_timeout.
- يدعم المعاملات الذرية (BEGIN IMMEDIATE) لمنع السباقات عند اعتماد المناصب.
- يدعم النسخ الاحتياطي اليدوي عبر SQLite Online Backup API والاستعادة الآمنة.
"""

from __future__ import annotations

import asyncio
import logging
import shutil
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator, Callable, Dict, Iterable, List, Optional, Sequence

from utils.time_utils import utc_now_iso


logger = logging.getLogger(__name__)

SCHEMA_VERSION = 1
DATABASE_DIR = Path(__file__).resolve().parent
SCHEMA_PATH = DATABASE_DIR / "schema.sql"
MIGRATIONS_DIR = DATABASE_DIR / "migrations"


class DatabaseTransaction:
    """واجهة تنفيذ استعلامات داخل معاملة SQLite ذرية واحدة."""

    def __init__(self, db: "Database") -> None:
        self._db = db

    async def execute(self, sql: str, params: Sequence[Any] = ()) -> int:
        return await self._db._run_in_thread(self._db._sync_execute_no_commit, sql, params)

    async def fetchone(self, sql: str, params: Sequence[Any] = ()) -> Optional[Dict[str, Any]]:
        return await self._db._run_in_thread(self._db._sync_fetchone, sql, params)

    async def fetchall(self, sql: str, params: Sequence[Any] = ()) -> List[Dict[str, Any]]:
        return await self._db._run_in_thread(self._db._sync_fetchall, sql, params)


class Database:
    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self._executor: Optional[ThreadPoolExecutor] = None
        self._conn: Optional[sqlite3.Connection] = None
        self._tx_lock = asyncio.Lock()
        self._maintenance_lock = asyncio.Lock()

    async def connect(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        if self._executor is None:
            self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="sqlite-db")
        await self._run_in_thread(self._sync_open)

    def _sync_open(self) -> None:
        conn = sqlite3.connect(
            str(self.db_path),
            timeout=15.0,
            isolation_level=None,  # التحكم اليدوي الكامل في المعاملات
            check_same_thread=False,
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA busy_timeout = 10000;")
        try:
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute("PRAGMA synchronous = NORMAL;")
        except sqlite3.DatabaseError:
            logger.warning("تعذر تفعيل WAL Mode؛ سيتم الاستمرار بالوضع الافتراضي.")
        self._conn = conn

    async def close(self) -> None:
        if self._conn is not None and self._executor is not None:
            await self._run_in_thread(self._sync_close)
        if self._executor is not None:
            self._executor.shutdown(wait=True)
            self._executor = None

    def _sync_close(self) -> None:
        if self._conn is not None:
            try:
                self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
            except sqlite3.DatabaseError:
                pass
            self._conn.close()
            self._conn = None

    async def _run_in_thread(self, func: Callable[..., Any], *args: Any) -> Any:
        if self._executor is None:
            raise RuntimeError("قاعدة البيانات غير متصلة.")
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(self._executor, func, *args)

    def _ensure_conn(self) -> sqlite3.Connection:
        if self._conn is None:
            raise RuntimeError("اتصال قاعدة البيانات مغلق.")
        return self._conn

    def _sync_execute_no_commit(self, sql: str, params: Sequence[Any] = ()) -> int:
        conn = self._ensure_conn()
        cur = conn.execute(sql, params)
        return cur.lastrowid if cur.lastrowid is not None else 0

    def _sync_execute_autocommit(self, sql: str, params: Sequence[Any] = ()) -> int:
        conn = self._ensure_conn()
        cur = conn.execute(sql, params)
        return cur.lastrowid if cur.lastrowid is not None else 0

    def _sync_fetchone(self, sql: str, params: Sequence[Any] = ()) -> Optional[Dict[str, Any]]:
        conn = self._ensure_conn()
        cur = conn.execute(sql, params)
        row = cur.fetchone()
        return dict(row) if row is not None else None

    def _sync_fetchall(self, sql: str, params: Sequence[Any] = ()) -> List[Dict[str, Any]]:
        conn = self._ensure_conn()
        cur = conn.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]

    def _sync_executescript(self, script: str) -> None:
        conn = self._ensure_conn()
        conn.executescript(script)
        conn.execute("PRAGMA foreign_keys = ON;")

    async def execute(self, sql: str, params: Sequence[Any] = ()) -> int:
        async with self._maintenance_lock:
            async with self._tx_lock:
                return await self._run_in_thread(self._sync_execute_autocommit, sql, params)

    async def fetchone(self, sql: str, params: Sequence[Any] = ()) -> Optional[Dict[str, Any]]:
        async with self._maintenance_lock:
            return await self._run_in_thread(self._sync_fetchone, sql, params)

    async def fetchall(self, sql: str, params: Sequence[Any] = ()) -> List[Dict[str, Any]]:
        async with self._maintenance_lock:
            return await self._run_in_thread(self._sync_fetchall, sql, params)

    @asynccontextmanager
    async def transaction(self, immediate: bool = True) -> AsyncIterator[DatabaseTransaction]:
        """معاملة ذرية محمية بقفل لمنع السباقات أثناء الاعتماد والتحديث."""
        async with self._maintenance_lock:
            async with self._tx_lock:
                begin_stmt = "BEGIN IMMEDIATE;" if immediate else "BEGIN;"
                await self._run_in_thread(self._sync_execute_no_commit, begin_stmt, ())
                tx = DatabaseTransaction(self)
                try:
                    yield tx
                except Exception:
                    await self._run_in_thread(self._sync_execute_no_commit, "ROLLBACK;", ())
                    raise
                else:
                    await self._run_in_thread(self._sync_execute_no_commit, "COMMIT;", ())

    async def init_schema_and_seed(self, college_name: str, timezone: str, developer_ids: Iterable[int]) -> None:
        schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
        async with self._maintenance_lock:
            async with self._tx_lock:
                await self._run_in_thread(self._sync_executescript, schema_sql)

        # تطبيق ملفات الترحيل بالترتيب
        if MIGRATIONS_DIR.exists():
            migration_files = sorted(MIGRATIONS_DIR.glob("*.sql"))
            for mf in migration_files:
                version = int(mf.stem.split("_")[0])
                existing = await self.fetchone(
                    "SELECT version FROM schema_migrations WHERE version = ?", (version,)
                )
                if existing is None:
                    sql = mf.read_text(encoding="utf-8")
                    async with self._maintenance_lock:
                        async with self._tx_lock:
                            await self._run_in_thread(self._sync_executescript, sql)
                    await self.execute(
                        "INSERT OR IGNORE INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
                        (version, mf.name, utc_now_iso()),
                    )

        now = utc_now_iso()

        # تهيئة سجل الكلية الافتراضي إن لم يكن موجوداً
        college = await self.fetchone("SELECT id FROM colleges LIMIT 1")
        if college is None:
            await self.execute(
                "INSERT INTO colleges (name, timezone, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (college_name, timezone, now, now),
            )
        else:
            await self.execute(
                "UPDATE colleges SET name = 'كلية الحاسوب وتكنولوجيا المعلومات', updated_at = ? WHERE name = 'كلية الحاسوب وتقنية المعلومات'",
                (now,),
            )

        # تهيئة الجهات الأساسية للكلية (قابلة للتعديل بالكامل من لوحة المطور)
        await self._seed_default_organizations(now)

        # تسجيل معرفات المطورين من الإعدادات
        for dev_id in developer_ids:
            existing_dev = await self.fetchone("SELECT id FROM users WHERE telegram_id = ?", (dev_id,))
            if existing_dev is None:
                await self.execute(
                    """
                    INSERT INTO users (telegram_id, full_name, is_developer, created_at, updated_at)
                    VALUES (?, ?, 1, ?, ?)
                    """,
                    (dev_id, "المطور", now, now),
                )
            else:
                await self.execute(
                    "UPDATE users SET is_developer = 1, updated_at = ? WHERE telegram_id = ?",
                    (now, dev_id),
                )

    async def _seed_default_organizations(self, now: str) -> None:
        orgs = [
            ("student_forum", "مناديب ملتقى الطالب الجامعي", 10),
            ("college_sci", "مسؤولي اللجنة العلمية", 20),
            ("forum_officials", "مسؤولي ملتقى الطالب الجامعي", 30),
        ]
        for code, name, order in orgs:
            await self.execute(
                """
                INSERT OR IGNORE INTO organizations (code, name, is_active, sort_order, created_at)
                VALUES (?, ?, 1, ?, ?)
                """,
                (code, name, order, now),
            )

        # ترقية تلقائية آمنة لقواعد البيانات القائمة دون فقدان أي صفات أو مسؤولين معيّنين:
        # جميع الصفات السابقة تحت "ملتقى الطالب الجامعي" تنتقل تلقائياً داخل "مناديب ملتقى الطالب الجامعي"
        await self.execute(
            """
            UPDATE organizations
            SET name = 'مناديب ملتقى الطالب الجامعي', sort_order = 10
            WHERE code = 'student_forum'
              AND name IN ('الملتقى الطلابي للكلية', 'ملتقى الطالب الجامعي')
            """
        )

    # -------------------------------------------------------------------------
    # النسخ الاحتياطي اليدوي، فحص السلامة، والاستعادة الآمنة
    # -------------------------------------------------------------------------
    async def integrity_check(self) -> List[str]:
        rows = await self.fetchall("PRAGMA integrity_check;")
        return [str(next(iter(r.values()))) for r in rows]

    async def get_schema_version(self) -> int:
        row = await self.fetchone("SELECT MAX(version) AS v FROM schema_migrations")
        return int(row["v"]) if row and row["v"] is not None else 0

    async def create_online_backup(self, dest_path: Path) -> Path:
        """إنشاء نسخة احتياطية متسقة عبر SQLite Backup API أثناء تشغيل البوت."""
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = dest_path.with_suffix(".tmp.db")

        def _do_backup() -> None:
            conn = self._ensure_conn()
            if temp_path.exists():
                temp_path.unlink()
            dst = sqlite3.connect(str(temp_path))
            try:
                conn.backup(dst)
                dst.commit()
            finally:
                dst.close()
            shutil.move(str(temp_path), str(dest_path))

        async with self._maintenance_lock:
            async with self._tx_lock:
                await self._run_in_thread(_do_backup)
        return dest_path

    async def restore_from_backup(self, backup_file: Path) -> None:
        """استعادة آمنة لقاعدة البيانات مع إيقاف مؤقت للكتابة والاحتفاظ بنسخة تراجع."""
        safety_copy = self.db_path.with_suffix(".pre_restore_safety.db")

        def _do_restore() -> None:
            # 1. إغلاق الاتصال الحالي
            self._sync_close()

            # 2. حفظ نسخة أمان من القاعدة الحالية قبل الاستبدال
            if self.db_path.exists():
                shutil.copy2(str(self.db_path), str(safety_copy))

            try:
                # حذف ملفات WAL/SHM القديمة حتى لا تتداخل مع النسخة المستعادة
                for suffix in ("-wal", "-shm"):
                    sidecar = Path(str(self.db_path) + suffix)
                    if sidecar.exists():
                        sidecar.unlink()

                shutil.copy2(str(backup_file), str(self.db_path))
                self._sync_open()

                # التحقق من عمل القاعدة الجديدة وسلامتها
                check_rows = self._sync_fetchall("PRAGMA integrity_check;")
                results = [str(next(iter(r.values()))) for r in check_rows]
                if results != ["ok"]:
                    raise RuntimeError(f"فشل فحص السلامة بعد الاستعادة: {results}")
            except Exception:
                # التراجع الفوري والحفاظ على قاعدة البيانات الأصلية
                self._sync_close()
                if safety_copy.exists():
                    shutil.copy2(str(safety_copy), str(self.db_path))
                self._sync_open()
                raise
            finally:
                if safety_copy.exists():
                    safety_copy.unlink()

        async with self._maintenance_lock:
            async with self._tx_lock:
                await self._run_in_thread(_do_restore)
