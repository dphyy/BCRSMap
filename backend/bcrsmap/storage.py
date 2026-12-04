"""SQLite-backed cache and atomic limits shared across workers on one host."""

import json
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .models import now_ms


class Store:
    def __init__(self, filename: str = ":memory:"):
        if filename != ":memory:":
            Path(filename).parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(filename, check_same_thread=False, timeout=2)
        self.connection.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        self.connection.execute("PRAGMA journal_mode=WAL")
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations (name TEXT PRIMARY KEY)"
        )
        for migration in sorted((Path(__file__).parents[1] / "migrations").glob("*.sql")):
            if not self.connection.execute(
                "SELECT 1 FROM schema_migrations WHERE name=?", (migration.name,)
            ).fetchone():
                self.connection.executescript("BEGIN IMMEDIATE;\n" + migration.read_text())
                self.connection.execute(
                    "INSERT INTO schema_migrations VALUES(?)", (migration.name,)
                )
                self.connection.commit()

    def close(self):
        self.connection.close()

    def get(self, key: str, now: int | None = None) -> Any:
        with self.lock:
            row = self.connection.execute(
                "SELECT value FROM cache WHERE key=? AND expires>?",
                (key, now if now is not None else now_ms()),
            ).fetchone()
        return json.loads(row[0]) if row else None

    def set(self, key: str, value: Any, expires: int):
        with self.lock, self.connection:
            self.connection.execute(
                "INSERT INTO cache VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value,expires=excluded.expires",
                (key, json.dumps(value), expires),
            )

    def claim(self, key: str, owner: str, expires: int, now: int) -> bool:
        with self.lock, self.connection:
            row = self.connection.execute(
                "INSERT INTO leases VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET owner=excluded.owner,expires=excluded.expires WHERE leases.expires<=? RETURNING owner",
                (key, owner, expires, now),
            ).fetchone()
        return row is not None

    def unclaim(self, key: str, owner: str):
        with self.lock, self.connection:
            self.connection.execute("DELETE FROM leases WHERE key=? AND owner=?", (key, owner))

    def state(self, key: str) -> dict:
        with self.lock:
            row = self.connection.execute(
                "SELECT * FROM provider_control WHERE key=?", (key,)
            ).fetchone()
        return dict(row) if row else {}

    def acquire(
        self, key: str, interval: int, concurrency: int, budget: int, now: int, lease: float
    ) -> bool:
        day = datetime.fromtimestamp(now / 1000, UTC).date().isoformat()
        with self.lock, self.connection:
            self.connection.execute("INSERT OR IGNORE INTO provider_control(key) VALUES(?)", (key,))
            row = self.connection.execute(
                """UPDATE provider_control SET next_at=?, day=?,
              count=CASE WHEN day=? THEN count+1 ELSE 1 END,
              slot0=CASE WHEN slot0<=? THEN ? ELSE slot0 END,
              slot1=CASE WHEN slot0>? THEN ? ELSE slot1 END
              WHERE key=? AND next_at<=? AND cooldown<=? AND (day!=? OR count<?)
              AND (slot0<=? OR (?=2 AND slot1<=?)) RETURNING key""",
                (
                    now + interval,
                    day,
                    day,
                    now,
                    lease,
                    now,
                    lease,
                    key,
                    now,
                    now,
                    day,
                    budget,
                    now,
                    concurrency,
                    now,
                ),
            ).fetchone()
        return row is not None

    def release(self, key: str, lease: float):
        with self.lock, self.connection:
            self.connection.execute(
                "UPDATE provider_control SET slot0=CASE WHEN slot0=? THEN 0 ELSE slot0 END,slot1=CASE WHEN slot1=? THEN 0 ELSE slot1 END WHERE key=?",
                (lease, lease, key),
            )

    def cooldown(self, key: str, until: int):
        with self.lock, self.connection:
            self.connection.execute(
                "INSERT INTO provider_control(key,cooldown) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET cooldown=MAX(cooldown,excluded.cooldown)",
                (key, until),
            )

    def prune(self):
        with self.lock, self.connection:
            self.connection.execute("DELETE FROM cache WHERE expires<?", (now_ms() - 86400000,))
            self.connection.execute("DELETE FROM leases WHERE expires<?", (now_ms(),))
