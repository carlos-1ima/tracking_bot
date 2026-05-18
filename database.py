import aiosqlite
from datetime import datetime
from typing import Optional


class Database:
    def __init__(self, db_path: str):
        self.db_path = db_path

    async def init(self):
        async with aiosqlite.connect(self.db_path) as db:

            await db.execute("""
                CREATE TABLE IF NOT EXISTS packages (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id     INTEGER NOT NULL,
                    code        TEXT    NOT NULL,
                    name        TEXT,
                    carrier     TEXT,
                    last_status TEXT,
                    status      TEXT    DEFAULT 'pending',
                    created_at  TEXT    DEFAULT (datetime('now')),
                    updated_at  TEXT    DEFAULT (datetime('now')),
                    UNIQUE(user_id, code)
                )
            """)
            await db.execute("""
                CREATE TABLE IF NOT EXISTS events (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    package_id  INTEGER NOT NULL,
                    description TEXT,
                    location    TEXT,
                    date        TEXT,
                    created_at  TEXT DEFAULT (datetime('now')),
                    FOREIGN KEY(package_id) REFERENCES packages(id)
                )
            """)
            await db.commit()

    async def add_package(
        self,
        user_id: int,
        code: str,
        name: Optional[str] = None,
        carrier: Optional[str] = None,
    ) -> dict:
        code = code.upper().strip()

        async with aiosqlite.connect(self.db_path) as db:
            try:
                await db.execute(
                    """
                    INSERT INTO packages (user_id, code, name, carrier)
                    VALUES (?, ?, ?, ?)
                    """,
                    (user_id, code, name, carrier),
                )
                await db.commit()
                cursor = await db.execute(
                    "SELECT * FROM packages WHERE user_id=? AND code=?",
                    (user_id, code),
                )
                row = await cursor.fetchone()
                return dict(zip([c[0] for c in cursor.description], row))
            except aiosqlite.IntegrityError:
                return None

    async def get_user_packages(self, user_id: int) -> list:
        async with aiosqlite.connect(self.db_path) as db:

            cursor = await db.execute(
                "SELECT * FROM packages WHERE user_id=? ORDER BY created_at DESC",
                (user_id,),
            )
            rows = await cursor.fetchall()
            cols = [c[0] for c in cursor.description]
            return [dict(zip(cols, r)) for r in rows]

    async def get_package(self, user_id: int, code: str) -> Optional[dict]:
        code = code.upper().strip()

        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT * FROM packages WHERE user_id=? AND code=?",
                (user_id, code),
            )
            row = await cursor.fetchone()
            if row:
                return dict(zip([c[0] for c in cursor.description], row))
            return None

    async def get_all_active_packages(self) -> list:
        async with aiosqlite.connect(self.db_path) as db:

            cursor = await db.execute(
                "SELECT * FROM packages WHERE status != 'delivered'"
            )
            rows = await cursor.fetchall()
            cols = [c[0] for c in cursor.description]
            return [dict(zip(cols, r)) for r in rows]

    async def update_package_status(
        self, package_id: int, last_status: str, status: str
    ):
        async with aiosqlite.connect(self.db_path) as db:

            await db.execute(
                """
                UPDATE packages
                SET last_status=?, status=?, updated_at=datetime('now')
                WHERE id=?
                """,
                (last_status, status, package_id),
            )
            await db.commit()

    async def remove_package(self, user_id: int, code: str) -> bool:
        code = code.upper().strip()

        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "DELETE FROM packages WHERE user_id=? AND code=?",
                (user_id, code),
            )
            await db.commit()
            return cursor.rowcount > 0

    async def clear_user_packages(self, user_id: int) -> int:
        async with aiosqlite.connect(self.db_path) as db:

            cursor = await db.execute(
                "DELETE FROM packages WHERE user_id=?", (user_id,)
            )
            await db.commit()
            return cursor.rowcount

    async def count_user_packages(self, user_id: int) -> int:
        async with aiosqlite.connect(self.db_path) as db:

            cursor = await db.execute(
                "SELECT COUNT(*) FROM packages WHERE user_id=?", (user_id,)
            )
            row = await cursor.fetchone()
            return row[0]
