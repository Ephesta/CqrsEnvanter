"""Komut işleyicilerinin entegrasyon testleri (CommandBus + gerçek SQLite)."""

import pytest

from app.domain.exceptions import (
    ConcurrencyError,
    DuplicateSkuError,
    InsufficientStockError,
    ProductNotFoundError,
)
from app.write.commands import AdjustStock, IssueStock, ReceiveStock, RegisterProduct
from app.write.event_store import EventStore
from app.write.handlers import CommandBus


@pytest.fixture
def bus(tmp_path):
    return CommandBus(EventStore(str(tmp_path / "write.db")))


def test_acilis_stoklu_kayit_iki_olay_uretir(bus):
    sonuc = bus.dispatch(RegisterProduct("KLV-01", "Klavye", initial_quantity=10))

    assert sonuc.version == 2
    assert sonuc.events == ("ProductRegistered", "StockReceived")


def test_komut_sonucu_urun_verisi_icermez(bus):
    """CQRS kuralı: komutlar sadece kimlik, sürüm ve olay adlarını döndürür."""
    sonuc = bus.dispatch(RegisterProduct("KLV-01", "Klavye"))

    assert set(sonuc.to_dict()) == {"product_id", "version", "events"}


def test_giris_ve_cikis_stogu_gunceller(bus):
    urun_id = bus.dispatch(RegisterProduct("KLV-01", "Klavye", initial_quantity=10)).product_id

    bus.dispatch(IssueStock(urun_id, 4, "Sipariş #1"))
    bus.dispatch(ReceiveStock(urun_id, 2, "İade"))
    son = bus.dispatch(AdjustStock(urun_id, 7, "Sayım"))

    olaylar = bus.event_store.load_stream(urun_id)
    assert olaylar[-1].data["new_quantity"] == 7
    assert son.version == 5


def test_olmayan_urune_komut_404_hatasi_verir(bus):
    with pytest.raises(ProductNotFoundError):
        bus.dispatch(ReceiveStock("boyle-bir-urun-yok", 5))


def test_ayni_sku_reddedilir(bus):
    bus.dispatch(RegisterProduct("KLV-01", "Klavye"))
    with pytest.raises(DuplicateSkuError):
        bus.dispatch(RegisterProduct("klv-01", "Klavye 2"))


def test_basarisiz_komut_hicbir_olay_yazmaz(bus):
    urun_id = bus.dispatch(RegisterProduct("KLV-01", "Klavye", initial_quantity=3)).product_id
    once = bus.event_store.count()

    with pytest.raises(InsufficientStockError):
        bus.dispatch(IssueStock(urun_id, 10))

    assert bus.event_store.count() == once


def test_eski_surumle_gelen_komut_reddedilir(bus):
    urun_id = bus.dispatch(RegisterProduct("KLV-01", "Klavye", initial_quantity=10)).product_id  # sürüm 2

    bus.dispatch(IssueStock(urun_id, 1, expected_version=2))         # olur, sürüm 3
    with pytest.raises(ConcurrencyError):
        bus.dispatch(IssueStock(urun_id, 1, expected_version=2))     # eski sürüm, reddedilir


def test_aboneler_yeni_olaylardan_haberdar_edilir(bus):
    gelenler = []
    bus.subscribe(lambda olaylar: gelenler.extend(e.event_type for e in olaylar))

    bus.dispatch(RegisterProduct("KLV-01", "Klavye", initial_quantity=5))

    assert gelenler == ["ProductRegistered", "StockReceived"]