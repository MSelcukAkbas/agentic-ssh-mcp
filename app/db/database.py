import asyncio
import aiosqlite
from pathlib import Path

_SCHEMA_PATH = Path(__file__).parent / "schema.sql"


class Database:
    def __init__(self, db_path: str) -> None:
        self._path = db_path
        self._conn: aiosqlite.Connection | None = None
        self._lock = asyncio.Lock()

    async def init_db(self) -> None:
        import os
        import shutil

        # Ensure directory exists
        db_dir = os.path.dirname(self._path)
        if db_dir and not os.path.exists(db_dir):
            os.makedirs(db_dir, exist_ok=True)

            # Auto-migrate old database files from project root
            old_base = "./ssh_mcp.db"
            if os.path.exists(old_base) and self._path == "./.data/ssh_mcp.db":
                for ext in ["", "-wal", "-shm"]:
                    old_file = f"{old_base}{ext}"
                    new_file = f"{self._path}{ext}"
                    if os.path.exists(old_file):
                        try:
                            shutil.move(old_file, new_file)
                        except Exception:
                            pass

        self._conn = await aiosqlite.connect(self._path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA journal_mode=WAL")
        await self._conn.execute("PRAGMA foreign_keys=ON")
        schema = _SCHEMA_PATH.read_text(encoding="utf-8")
        await self._conn.executescript(schema)
        await self._conn.commit()

    async def close(self) -> None:
        if self._conn:
            await self._conn.close()
            self._conn = None

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Database not initialised — call init_db() first")
        return self._conn

    @property
    def lock(self) -> asyncio.Lock:
        return self._lock
