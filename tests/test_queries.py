"""Sorgu servisi testleri: okuma tarafı yalnızca read.db'den okur."""

import pytest

from app.domain.exceptions import ProductNotFoundError
from app.read.projections import InventoryProjector
from app.read.queries import InventoryQueries
from app.write.commands import DeactivateProduct, IssueStock, RegisterProduct
from app.write.event_store import EventStore
from app.write.handlers import CommandBus


@pytest.fixture
def sistem(tmp_path):
    depo = EventStore(str(tmp_path / "write.db"))
    bus = CommandBus(depo)
    bus.subscribe(InventoryProjector(depo, str(tmp_path / "read.db")))
    return bus, InventoryQueries(str(tmp_path / "read.db"))


def test_listeleme_arama_ve_filtreler(sistem):
    bus, sorgu = sistem
    bus.dispatch(RegisterProduct("KLV-01", "Klavye", "Elektronik", min_stock=5, initial_quantity=3))
    bus.dispatch(RegisterProduct("MOU-01", "Mouse", "Elektronik", initial_quantity=10))
    bus.dispatch(RegisterProduct("KLM-01", "Kalem", "Kırtasiye", initial_quantity=50))

    assert len(sorgu.list_products()) == 3
    assert [p["sku"] for p in sorgu.list_products(search="klav")] == ["KLV-01"]
    assert len(sorgu.list_products(category="Elektronik")) == 2
    assert [p["sku"] for p in sorgu.list_products(low_stock_only=True)] == ["KLV-01"]


@pytest.mark.parametrize("arama", ["ölçüm", "ÖLÇÜM", "ışığı", "IŞIĞI", "işiği", "monitör", "MONİTÖR", "çağ"])
def test_arama_turkce_harflerde_buyuk_kucuk_harf_ayirt_etmez(sistem, arama):
    bus, sorgu = sistem
    bus.dispatch(RegisterProduct("TR-01", "Çağrı Ölçüm Işığı Monitör"))
    bus.dispatch(RegisterProduct("XX-01", "Klavye"))

    assert [p["sku"] for p in sorgu.list_products(search=arama)] == ["TR-01"]


def test_ascii_arama_eskisi_gibi_calisir(sistem):
    bus, sorgu = sistem
    bus.dispatch(RegisterProduct("kit-01", "IPHONE Kılıf"))  # SKU büyük harfe çevrilir: KIT-01

    assert len(sorgu.list_products(search="kit")) == 1
    assert len(sorgu.list_products(search="iphone")) == 1
    assert len(sorgu.list_products(search="kılıf")) == 1


def test_pasif_urunler_varsayilan_olarak_gizlenir(sistem):
    bus, sorgu = sistem
    urun_id = bus.dispatch(RegisterProduct("KLV-01", "Klavye")).product_id
    bus.dispatch(DeactivateProduct(urun_id))

    assert sorgu.list_products() == []
    assert len(sorgu.list_products(include_inactive=True)) == 1


def test_urun_detayi_ve_olmayan_urun(sistem):
    bus, sorgu = sistem
    urun_id = bus.dispatch(RegisterProduct("KLV-01", "Klavye", initial_quantity=5)).product_id

    assert sorgu.get_product(urun_id)["quantity"] == 5
    with pytest.raises(ProductNotFoundError):
        sorgu.get_product("yok")


def test_hareketler_en_yeniden_eskiye(sistem):
    bus, sorgu = sistem
    urun_id = bus.dispatch(RegisterProduct("KLV-01", "Klavye", initial_quantity=10)).product_id
    bus.dispatch(IssueStock(urun_id, 4))

    assert [m["movement_type"] for m in sorgu.get_movements(urun_id)] == ["OUT", "IN"]


def test_gosterge_paneli_ozeti(sistem):
    bus, sorgu = sistem
    bus.dispatch(RegisterProduct("A-1", "A", "X", unit_price=10, min_stock=5, initial_quantity=2))
    bus.dispatch(RegisterProduct("B-1", "B", "Y", unit_price=1, initial_quantity=8))

    ozet = sorgu.dashboard()

    assert ozet["product_count"] == 2
    assert ozet["total_quantity"] == 10
    assert ozet["total_value"] == 28.0
    assert ozet["low_stock_count"] == 1
    assert len(ozet["categories"]) == 2
