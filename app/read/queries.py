"""Sorgu servisi (Query Side).

Sorgular YALNIZCA okuma veritabanına erişir; olay deposuna, aggregate'e veya
iş kurallarına dokunmaz. Döndürülen veriler ekranlara hazır (DTO) biçimdedir.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from typing import Any

from app.domain.exceptions import ProductNotFoundError

from .projections import connect_read_db, search_fold

PRODUCT_COLUMNS = (
    "product_id, sku, name, category, unit_price, min_stock, quantity, stock_value,"
    " is_low_stock, is_active, version, movement_count, created_at, updated_at"
)


def _escape_like(text: str) -> str:
    """LIKE joker karakterlerini (% ve _) düz karakter olarak aratır."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _product_dto(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    d["is_low_stock"] = bool(d["is_low_stock"])
    d["is_active"] = bool(d["is_active"])
    return d


class InventoryQueries:
    def __init__(self, read_db_path: str):
        self.read_db_path = read_db_path

    def list_products(
        self,
        search: str | None = None,
        category: str | None = None,
        low_stock_only: bool = False,
        include_inactive: bool = False,
    ) -> list[dict[str, Any]]:
        sql = f"SELECT {PRODUCT_COLUMNS} FROM product_view WHERE 1=1"
        params: list[Any] = []
        if not include_inactive:
            sql += " AND is_active = 1"
        search = (search or "").strip()
        if search:
            sql += (" AND (search_fold(name) LIKE ? ESCAPE '\\'"
                    " OR search_fold(sku) LIKE ? ESCAPE '\\')")
            like = f"%{_escape_like(search_fold(search))}%"
            params += [like, like]
        if category:
            sql += " AND category = ?"
            params.append(category)
        if low_stock_only:
            sql += " AND is_low_stock = 1"
        sql += " ORDER BY name COLLATE NOCASE"
        with closing(connect_read_db(self.read_db_path)) as conn:
            return [_product_dto(r) for r in conn.execute(sql, params).fetchall()]

    def get_product(self, product_id: str) -> dict[str, Any]:
        with closing(connect_read_db(self.read_db_path)) as conn:
            row = conn.execute(
                f"SELECT {PRODUCT_COLUMNS} FROM product_view WHERE product_id = ?",
                (product_id,),
            ).fetchone()
        if row is None:
            raise ProductNotFoundError(product_id)
        return _product_dto(row)

    def get_movements(self, product_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit), 500))
        sql = "SELECT * FROM stock_movement_view"
        params: list[Any] = []
        if product_id:
            sql += " WHERE product_id = ?"
            params.append(product_id)
        sql += " ORDER BY position DESC LIMIT ?"
        params.append(limit)
        with closing(connect_read_db(self.read_db_path)) as conn:
            return [dict(r) for r in conn.execute(sql, params).fetchall()]

    def category_summary(self) -> list[dict[str, Any]]:
        with closing(connect_read_db(self.read_db_path)) as conn:
            rows = conn.execute("SELECT * FROM category_view ORDER BY category").fetchall()
        return [dict(r) for r in rows]

    def dashboard(self) -> dict[str, Any]:
        with closing(connect_read_db(self.read_db_path)) as conn:
            row = conn.execute(
                """SELECT COUNT(*) AS product_count,
                          COALESCE(SUM(quantity), 0) AS total_quantity,
                          COALESCE(ROUND(SUM(stock_value), 2), 0) AS total_value,
                          COALESCE(SUM(is_low_stock), 0) AS low_stock_count
                   FROM product_view WHERE is_active = 1"""
            ).fetchone()
            movements = conn.execute("SELECT COUNT(*) FROM stock_movement_view").fetchone()[0]
        result = dict(row)
        result["movement_count"] = movements
        result["categories"] = self.category_summary()
        return result
