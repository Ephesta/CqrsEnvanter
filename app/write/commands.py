"""Komutlar — sistemin durumunu değiştirme NİYETİNİ ifade eder.

Komutlar emir kipinde adlandırılır ve veri döndürmez; yalnızca sonucu bildirir.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RegisterProduct:
    sku: str
    name: str
    category: str = "Genel"
    unit_price: float = 0.0
    min_stock: int = 0
    initial_quantity: int = 0


@dataclass(frozen=True)
class ReceiveStock:
    product_id: str
    quantity: int
    reference: str = ""
    expected_version: int | None = None


@dataclass(frozen=True)
class IssueStock:
    product_id: str
    quantity: int
    reference: str = ""
    expected_version: int | None = None


@dataclass(frozen=True)
class AdjustStock:
    product_id: str
    counted_quantity: int
    reason: str
    expected_version: int | None = None


@dataclass(frozen=True)
class DeactivateProduct:
    product_id: str
    expected_version: int | None = None


@dataclass(frozen=True)
class CommandResult:
    """Komutun sonucu. Ürün verisi İÇERMEZ (CQRS)."""

    product_id: str
    version: int
    events: tuple[str, ...]

    def to_dict(self) -> dict:
        return {"product_id": self.product_id, "version": self.version, "events": list(self.events)}