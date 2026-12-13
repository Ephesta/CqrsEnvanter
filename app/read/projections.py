"""Projeksiyonlar — olaylardan okuma modelleri üretir.

Okuma veritabanı (read.db), yazma veritabanından (write.db) tamamen ayrıdır:
  * product_view        : ürün listesi / detay (stok, değer, kritik stok)
  * stock_movement_view : stok hareket geçmişi
  * category_view       : kategori özeti
  * projection_state    : işlenen son olayın konumu (checkpoint)

Projektör, checkpoint'ten sonraki olayları olay deposundan çekip uygular.
Böylece aynı olay iki kez işlenmez ve okuma modeli baştan üretilebilir.
"""

from __future__ import annotations

import logging
import sqlite3
import threading
from contextlib import closing
from typing import Any

from app.domain import events as ev
from app.domain.events import DomainEvent
from app.domain.product import is_low_stock  # kritik stok kuralının tek kaynağı
from app.write.event_store import EventStore

log = logging.getLogger(__name__)

READ_SCHEMA = """
CREATE TABLE IF NOT EXISTS product_view (
    product_id     TEXT PRIMARY KEY,
    sku            TEXT NOT NULL,
    name           TEXT NOT NULL,
    category       TEXT NOT NULL,
    unit_price     REAL NOT NULL,
    min_stock      INTEGER NOT NULL,
    quantity       INTEGER NOT NULL,
    stock_value    REAL NOT NULL,
    is_low_stock   INTEGER NOT NULL,
    is_active      INTEGER NOT NULL,
    version        INTEGER NOT NULL,
    movement_count INTEGER NOT NULL DEFAULT 0,
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS stock_movement_view (
    event_id      TEXT PRIMARY KEY,
    position      INTEGER NOT NULL,
    product_id    TEXT NOT NULL,
    sku           TEXT NOT NULL,
    product_name  TEXT NOT NULL,
    movement_type TEXT NOT NULL,     -- IN / OUT / ADJUST
    quantity      INTEGER NOT NULL,  -- işaretli değişim (+/-)
    balance_after INTEGER NOT NULL,
    note          TEXT NOT NULL,
    occurred_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS category_view (
    category        TEXT PRIMARY KEY,
    product_count   INTEGER NOT NULL,
    total_quantity  INTEGER NOT NULL,
    total_value     REAL NOT NULL,
    low_stock_count INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS projection_state (
    name          TEXT PRIMARY KEY,
    last_position INTEGER NOT NULL
);
"""

PROJECTION_NAME = "inventory"


def search_fold(text: str | None) -> str | None:
    """Arama için Türkçe uyumlu harf katlama.

    SQLite LIKE yalnızca ASCII harflerde büyük/küçük harf ayırt etmez; "Ölçüm"
    "ölçüm" ile eşleşmez. Bu fonksiyon metni küçük harfe çevirir ve I/İ/ı/i
    harflerini aynı harf sayar; böylece "MONİTÖR", "monitör", "IŞIK" ve "ışık"
    aramaları da bulunur.
    """
    if text is None:
        return None
    return text.replace("İ", "i").replace("I", "i").replace("ı", "i").lower()


def connect_read_db(db_path: str) -> sqlite3.Connection:
    """Okuma veritabanına bağlantı açar. Çağıran taraf bağlantıyı kapatmalıdır
    (ör. `with closing(connect_read_db(...)) as conn, conn:`)."""
    conn = sqlite3.connect(db_path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.create_function("search_fold", 1, search_fold, deterministic=True)
    return conn


class InventoryProjector:
    def __init__(self, event_store: EventStore, read_db_path: str):
        self.event_store = event_store
        self.read_db_path = read_db_path
        # RLock: rebuild(), kilidi bırakmadan catch_up() çağırabilsin diye.
        self._lock = threading.RLock()
        with closing(connect_read_db(read_db_path)) as conn, conn:
            conn.executescript(READ_SCHEMA)
            conn.execute(
                "INSERT OR IGNORE INTO projection_state (name, last_position) VALUES (?, 0)",
                (PROJECTION_NAME,),
            )

    # ------------------------------------------------------------------
    # Genel arayüz
    # ------------------------------------------------------------------
    def __call__(self, _new_events: list[DomainEvent]) -> None:
        """CommandBus aboneliği: yeni olay bildirimi gelince yetiş."""
        self.catch_up()

    def catch_up(self, batch_size: int = 500) -> int:
        """Checkpoint'ten sonraki tüm olayları işler; işlenen olay sayısını döner."""
        processed = 0
        with self._lock:
            while True:
                batch = self.event_store.read_all(after_position=self.checkpoint(), limit=batch_size)
                if not batch:
                    return processed
                # Tek işlem: olaylar + checkpoint birlikte yazılır. Bir olay hata
                # verirse tüm parti geri alınır ve checkpoint ilerlemez.
                with closing(connect_read_db(self.read_db_path)) as conn, conn:
                    for event in batch:
                        self._project(conn, event)
                    conn.execute(
                        "UPDATE projection_state SET last_position = ? WHERE name = ?",
                        (batch[-1].position, PROJECTION_NAME),
                    )
                    self._refresh_category_view(conn)
                processed += len(batch)

    def rebuild(self) -> int:
        """Okuma modelini siler ve tüm olayları baştan oynatır.

        Silme ve yeniden oynatma aynı kilit altında yapılır; arada başka bir
        catch_up çalışıp yarım bir okuma modeli göremez.
        """
        with self._lock:
            with closing(connect_read_db(self.read_db_path)) as conn, conn:
                conn.execute("DELETE FROM product_view")
                conn.execute("DELETE FROM stock_movement_view")
                conn.execute("DELETE FROM category_view")
                conn.execute(
                    "UPDATE projection_state SET last_position = 0 WHERE name = ?",
                    (PROJECTION_NAME,),
                )
            return self.catch_up()

    def checkpoint(self) -> int:
        """Okuma modeline işlenmiş son olayın konumu (position)."""
        with closing(connect_read_db(self.read_db_path)) as conn:
            row = conn.execute(
                "SELECT last_position FROM projection_state WHERE name = ?", (PROJECTION_NAME,)
            ).fetchone()
        return row["last_position"] if row else 0

    def status(self) -> dict[str, Any]:
        last = self.event_store.last_position()
        cp = self.checkpoint()
        return {
            "projection": PROJECTION_NAME,
            "checkpoint": cp,
            "event_store_position": last,
            "lag": last - cp,
            "up_to_date": last == cp,
        }

    # ------------------------------------------------------------------
    # Olay -> okuma tablosu eşlemeleri
    # ------------------------------------------------------------------
    def _project(self, conn: sqlite3.Connection, event: DomainEvent) -> None:
        if event.event_type == ev.PRODUCT_REGISTERED:
            self._on_registered(conn, event)
        elif event.event_type in (ev.STOCK_RECEIVED, ev.STOCK_ISSUED, ev.STOCK_ADJUSTED):
            self._on_stock_changed(conn, event)
        elif event.event_type == ev.PRODUCT_DEACTIVATED:
            # is_low_stock(..., active=False) her zaman False'tur: pasif ürün kritik sayılmaz.
            conn.execute(
                "UPDATE product_view SET is_active = 0, is_low_stock = 0, version = ?, updated_at = ?"
                " WHERE product_id = ?",
                (event.version, event.occurred_at, event.aggregate_id),
            )

    @staticmethod
    def _on_registered(conn: sqlite3.Connection, e: DomainEvent) -> None:
        d = e.data
        conn.execute(
            """INSERT OR REPLACE INTO product_view
               (product_id, sku, name, category, unit_price, min_stock, quantity, stock_value,
                is_low_stock, is_active, version, movement_count, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, 0, 0, ?, 1, ?, 0, ?, ?)""",
            (e.aggregate_id, d["sku"], d["name"], d["category"], d["unit_price"], d["min_stock"],
             int(is_low_stock(0, d["min_stock"])), e.version, e.occurred_at, e.occurred_at),
        )

    @staticmethod
    def _on_stock_changed(conn: sqlite3.Connection, e: DomainEvent) -> None:
        product = conn.execute(
            "SELECT * FROM product_view WHERE product_id = ?", (e.aggregate_id,)
        ).fetchone()
        if product is None:
            log.warning("Ürün okuma modelinde yok, olay atlandı: %s (%s)", e.event_id, e.event_type)
            return
        d = e.data
        new_qty = d["new_quantity"]
        if e.event_type == ev.STOCK_RECEIVED:
            mtype, delta, note = "IN", d["quantity"], d.get("reference", "")
        elif e.event_type == ev.STOCK_ISSUED:
            mtype, delta, note = "OUT", -d["quantity"], d.get("reference", "")
        else:
            mtype, delta, note = "ADJUST", d["difference"], d.get("reason", "")

        conn.execute(
            """UPDATE product_view
               SET quantity = ?, stock_value = ?, is_low_stock = ?, version = ?,
                   movement_count = movement_count + 1, updated_at = ?
               WHERE product_id = ?""",
            (new_qty, round(new_qty * product["unit_price"], 2),
             int(is_low_stock(new_qty, product["min_stock"])), e.version, e.occurred_at, e.aggregate_id),
        )
        conn.execute(
            """INSERT OR IGNORE INTO stock_movement_view
               (event_id, position, product_id, sku, product_name, movement_type,
                quantity, balance_after, note, occurred_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (e.event_id, e.position, e.aggregate_id, product["sku"], product["name"],
             mtype, delta, new_qty, note, e.occurred_at),
        )

    @staticmethod
    def _refresh_category_view(conn: sqlite3.Connection) -> None:
        """Kategori özeti, ürün görünümünden türetilir."""
        conn.execute("DELETE FROM category_view")
        conn.execute(
            """INSERT INTO category_view
               (category, product_count, total_quantity, total_value, low_stock_count)
               SELECT category, COUNT(*), SUM(quantity), ROUND(SUM(stock_value), 2), SUM(is_low_stock)
               FROM product_view WHERE is_active = 1 GROUP BY category"""
        )
