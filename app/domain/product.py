"""Product (Ürün) aggregate'i — yazma modelinin kalbi.

İş kuralları YALNIZCA burada uygulanır. Ürünün durumu bir tablodan okunmaz;
kendisine ait olaylar baştan oynatılarak (replay) yeniden kurulur.
"""

from __future__ import annotations

import uuid
from typing import Iterable

from . import events as ev
from .events import DomainEvent
from .exceptions import InsufficientStockError, ProductInactiveError, ValidationError


def _require_positive_int(value, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"'{field_name}' tam sayı olmalıdır")
    if value <= 0:
        raise ValidationError(f"'{field_name}' sıfırdan büyük olmalıdır")
    return value


class Product:
    def __init__(self, product_id: str):
        self.id = product_id
        self.sku = ""
        self.name = ""
        self.category = ""
        self.unit_price = 0.0
        self.min_stock = 0
        self.quantity = 0
        self.active = False
        self.version = 0          # Uygulanmış son olayın sürümü
        self._pending: list[DomainEvent] = []  # Henüz kaydedilmemiş yeni olaylar

    # ------------------------------------------------------------------
    # Olaylardan yeniden kurma
    # ------------------------------------------------------------------
    @classmethod
    def from_history(cls, product_id: str, history: Iterable[DomainEvent]) -> "Product":
        product = cls(product_id)
        for event in history:
            product._apply(event)
            product.version = event.version
        return product

    @property
    def pending_events(self) -> list[DomainEvent]:
        return list(self._pending)

    def clear_pending(self) -> None:
        self._pending.clear()

    # ------------------------------------------------------------------
    # İş kuralları (komut davranışları)
    # ------------------------------------------------------------------
    @classmethod
    def register(cls, sku: str, name: str, category: str = "Genel",
                 unit_price: float = 0.0, min_stock: int = 0) -> "Product":
        sku = (sku or "").strip().upper()
        name = (name or "").strip()
        category = (category or "").strip() or "Genel"

        if not sku:
            raise ValidationError("Stok kodu (SKU) boş olamaz")
        if not name:
            raise ValidationError("Ürün adı boş olamaz")
        if unit_price < 0:
            raise ValidationError("Birim fiyat negatif olamaz")
        if min_stock < 0:
            raise ValidationError("Kritik stok seviyesi negatif olamaz")

        product = cls(str(uuid.uuid4()))
        product._record(ev.PRODUCT_REGISTERED, {
            "sku": sku,
            "name": name,
            "category": category,
            "unit_price": round(float(unit_price), 2),
            "min_stock": min_stock,
        })
        return product

    def receive_stock(self, quantity: int, reference: str = "") -> None:
        """Stok girişi (satın alma, iade vb.)."""
        self._ensure_active()
        _require_positive_int(quantity, "quantity")
        self._record(ev.STOCK_RECEIVED, {
            "quantity": quantity,
            "new_quantity": self.quantity + quantity,
            "reference": reference.strip(),
        })

    def issue_stock(self, quantity: int, reference: str = "") -> None:
        """Stok çıkışı. Stok asla eksiye düşemez."""
        self._ensure_active()
        _require_positive_int(quantity, "quantity")
        if quantity > self.quantity:
            raise InsufficientStockError(self.quantity, quantity)
        self._record(ev.STOCK_ISSUED, {
            "quantity": quantity,
            "new_quantity": self.quantity - quantity,
            "reference": reference.strip(),
        })

    def adjust_stock(self, counted_quantity: int, reason: str) -> None:
        """Sayım düzeltmesi: fiili sayım sonucunu sisteme işler."""
        self._ensure_active()
        if counted_quantity < 0:
            raise ValidationError("Sayılan miktar negatif olamaz")
        if not (reason or "").strip():
            raise ValidationError("Sayım düzeltmesi için açıklama zorunludur")
        if counted_quantity == self.quantity:
            raise ValidationError("Sayılan miktar mevcut stokla aynı, düzeltme gerekmiyor")
        self._record(ev.STOCK_ADJUSTED, {
            "old_quantity": self.quantity,
            "new_quantity": counted_quantity,
            "difference": counted_quantity - self.quantity,
            "reason": reason.strip(),
        })

    def deactivate(self) -> None:
        """Ürünü pasifleştirir. Stokta ürün varken pasifleştirilemez."""
        self._ensure_active()
        if self.quantity > 0:
            raise ValidationError(f"Stokta {self.quantity} adet ürün varken pasifleştirilemez")
        self._record(ev.PRODUCT_DEACTIVATED, {})

    # ------------------------------------------------------------------
    # Yardımcılar
    # ------------------------------------------------------------------
    def _ensure_active(self) -> None:
        if not self.active:
            raise ProductInactiveError(self.id)

    def _record(self, event_type: str, data: dict) -> None:
        """Yeni olay üretir, duruma uygular ve kaydedilmek üzere bekletir."""
        event = DomainEvent(
            event_type=event_type,
            aggregate_id=self.id,
            data=data,
            version=self.version + len(self._pending) + 1,
        )
        self._apply(event)
        self._pending.append(event)

    def _apply(self, event: DomainEvent) -> None:
        """Olayı duruma uygular. Burada kural KONTROL EDİLMEZ; olay zaten olmuştur."""
        d = event.data
        if event.event_type == ev.PRODUCT_REGISTERED:
            self.sku = d["sku"]
            self.name = d["name"]
            self.category = d["category"]
            self.unit_price = d["unit_price"]
            self.min_stock = d["min_stock"]
            self.active = True
        elif event.event_type in (ev.STOCK_RECEIVED, ev.STOCK_ISSUED, ev.STOCK_ADJUSTED):
            self.quantity = d["new_quantity"]
        elif event.event_type == ev.PRODUCT_DEACTIVATED:
            self.active = False