"""Olay deposu (Event Store) — yazma tarafının tek kalıcı veri kaynağı.

Olaylar yalnızca eklenir (append-only); asla güncellenmez veya silinmez.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from typing import Iterable

from app.domain.events import PRODUCT_REGISTERED, DomainEvent
from app.domain.exceptions import ConcurrencyError, DuplicateSkuError

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    position     INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id     TEXT    NOT NULL UNIQUE,
    aggregate_id TEXT    NOT NULL,
    version      INTEGER NOT NULL,
    event_type   TEXT    NOT NULL,
    data         TEXT    NOT NULL,
    occurred_at  TEXT    NOT NULL,
    UNIQUE (aggregate_id, version)
);

CREATE TABLE IF NOT EXISTS sku_registry (
    sku          TEXT PRIMARY KEY,
    aggregate_id TEXT NOT NULL
);
"""


class EventStore:
    def __init__(self, db_path: str):
        self.db_path = db_path
        with closing(self._connect()) as conn:
            conn.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=10, isolation_level=None)
        conn.row_factory = sqlite3.Row
        return conn

    # ------------------------------------------------------------------
    # Yazma
    # ------------------------------------------------------------------
    def append(self, aggregate_id: str, expected_version: int,
               new_events: Iterable[DomainEvent]) -> list[DomainEvent]:
        """Olayları tek bir işlem (transaction) içinde ekler.

        expected_version: ürün yüklendiğinde okunan sürüm. Arada başka bir
        işlem olay eklediyse ConcurrencyError fırlatılır.
        """
        new_events = list(new_events)
        if not new_events:
            return []

        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")  # yazma kilidini hemen al
            current = conn.execute(
                "SELECT COALESCE(MAX(version), 0) FROM events WHERE aggregate_id = ?",
                (aggregate_id,),
            ).fetchone()[0]
            if current != expected_version:
                raise ConcurrencyError(aggregate_id, expected_version, current)

            stored = []
            for event in new_events:
                if event.event_type == PRODUCT_REGISTERED:
                    self._reserve_sku(conn, event.data["sku"], aggregate_id)
                cur = conn.execute(
                    "INSERT INTO events (event_id, aggregate_id, version, event_type, data, occurred_at)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    (event.event_id, event.aggregate_id, event.version, event.event_type,
                     json.dumps(event.data, ensure_ascii=False), event.occurred_at),
                )
                stored.append(_with_position(event, cur.lastrowid))
            conn.execute("COMMIT")
            return stored
        except sqlite3.IntegrityError as exc:
            # (aggregate_id, version) çakışması: araya başka bir yazma girmiş.
            conn.execute("ROLLBACK")
            actual = conn.execute(
                "SELECT COALESCE(MAX(version), 0) FROM events WHERE aggregate_id = ?",
                (aggregate_id,),
            ).fetchone()[0]
            raise ConcurrencyError(aggregate_id, expected_version, actual) from exc
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    @staticmethod
    def _reserve_sku(conn: sqlite3.Connection, sku: str, aggregate_id: str) -> None:
        if conn.execute("SELECT 1 FROM sku_registry WHERE sku = ?", (sku,)).fetchone():
            raise DuplicateSkuError(sku)
        conn.execute("INSERT INTO sku_registry (sku, aggregate_id) VALUES (?, ?)", (sku, aggregate_id))

    # ------------------------------------------------------------------
    # Okuma (sadece yazma tarafı ve projektör kullanır)
    # ------------------------------------------------------------------
    def load_stream(self, aggregate_id: str) -> list[DomainEvent]:
        """Bir ürünün tüm olaylarını sırasıyla getirir."""
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT * FROM events WHERE aggregate_id = ? ORDER BY version", (aggregate_id,)
            ).fetchall()
        return [_row_to_event(r) for r in rows]

    def read_all(self, after_position: int = 0, limit: int = 1000) -> list[DomainEvent]:
        """Tüm ürünlerin olaylarını depoya yazılma sırasıyla getirir."""
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT * FROM events WHERE position > ? ORDER BY position LIMIT ?",
                (after_position, limit),
            ).fetchall()
        return [_row_to_event(r) for r in rows]

    def last_position(self) -> int:
        with closing(self._connect()) as conn:
            return conn.execute("SELECT COALESCE(MAX(position), 0) FROM events").fetchone()[0]

    def count(self) -> int:
        with closing(self._connect()) as conn:
            return conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]


def _with_position(event: DomainEvent, position: int) -> DomainEvent:
    return DomainEvent(
        event_type=event.event_type, aggregate_id=event.aggregate_id, data=event.data,
        version=event.version, occurred_at=event.occurred_at, event_id=event.event_id,
        position=position,
    )


def _row_to_event(row: sqlite3.Row) -> DomainEvent:
    return DomainEvent(
        event_type=row["event_type"], aggregate_id=row["aggregate_id"],
        data=json.loads(row["data"]), version=row["version"],
        occurred_at=row["occurred_at"], event_id=row["event_id"], position=row["position"],
    )