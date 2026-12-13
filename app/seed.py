"""Sunum için örnek veri. Yalnızca olay deposu boşken çalışır."""

from __future__ import annotations

from app.write.commands import AdjustStock, IssueStock, ReceiveStock, RegisterProduct
from app.write.handlers import CommandBus

PRODUCTS = [
    ("ELK-001", "Mekanik Klavye", "Elektronik", 1250.0, 5, 24),
    ("ELK-002", "Kablosuz Mouse", "Elektronik", 450.0, 10, 8),
    ("ELK-003", '27" Monitör', "Elektronik", 7800.0, 3, 6),
    ("KRT-001", "A4 Fotokopi Kağıdı (500'lü)", "Kırtasiye", 180.0, 20, 75),
    ("KRT-002", "Tükenmez Kalem (Mavi)", "Kırtasiye", 12.5, 50, 40),
    ("MOB-001", "Ofis Sandalyesi", "Mobilya", 4200.0, 2, 5),
]


def seed(bus: CommandBus) -> int:
    if bus.event_store.count() > 0:
        return 0

    ids = [
        bus.dispatch(RegisterProduct(sku, name, cat, price, min_stock, qty)).product_id
        for sku, name, cat, price, min_stock, qty in PRODUCTS
    ]
    bus.dispatch(IssueStock(ids[0], 6, "Sipariş #1001"))
    bus.dispatch(ReceiveStock(ids[1], 15, "İrsaliye A-2231"))
    bus.dispatch(IssueStock(ids[3], 30, "Muhasebe birimi"))
    bus.dispatch(AdjustStock(ids[4], 36, "Yıl sonu sayımı: 4 adet eksik"))
    bus.dispatch(IssueStock(ids[5], 3, "Yeni personel"))
    return len(PRODUCTS)
