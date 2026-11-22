"""Alan olayları (domain events).

Yazma tarafında gerçekleşen her durum değişikliği değiştirilemez bir olay
olarak kaydedilir. Okuma tarafı bu olayları dinleyip kendi modellerini günceller.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

# Olay türleri — tek yerde tanımlı, yazım hatası riskini azaltır.
PRODUCT_REGISTERED = "ProductRegistered"
STOCK_RECEIVED = "StockReceived"
STOCK_ISSUED = "StockIssued"
STOCK_ADJUSTED = "StockAdjusted"
PRODUCT_DEACTIVATED = "ProductDeactivated"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass(frozen=True)
class DomainEvent:
    event_type: str
    aggregate_id: str
    data: dict[str, Any]
    version: int = 0
    occurred_at: str = field(default_factory=utc_now)
    event_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    position: int | None = None  # Olay deposuna yazılınca verilecek sıra numarası

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "position": self.position,
            "event_type": self.event_type,
            "aggregate_id": self.aggregate_id,
            "version": self.version,
            "occurred_at": self.occurred_at,
            "data": self.data,
        }