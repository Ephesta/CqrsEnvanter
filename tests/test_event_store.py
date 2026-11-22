"""Olay deposu testleri: gerçek bir SQLite dosyasıyla (entegrasyon testi)."""

import pytest

from app.domain.exceptions import ConcurrencyError, DuplicateSkuError
from app.domain.product import Product
from app.write.event_store import EventStore


@pytest.fixture
def depo(tmp_path):
    """Her test için geçici klasörde yepyeni, boş bir veritabanı."""
    return EventStore(str(tmp_path / "write.db"))


def kaydet(depo, urun, beklenen_surum=0):
    kayitli = depo.append(urun.id, beklenen_surum, urun.pending_events)
    urun.clear_pending()
    return kayitli


def test_olaylar_kaydedilir_ve_geri_okunur(depo):
    urun = Product.register("KLV-01", "Klavye")
    urun.receive_stock(10, "açılış")
    kaydet(depo, urun)

    gecmis = depo.load_stream(urun.id)

    assert [e.version for e in gecmis] == [1, 2]
    assert gecmis[1].data["new_quantity"] == 10


def test_urun_depodan_yeniden_kurulur(depo):
    urun = Product.register("KLV-01", "Klavye")
    urun.receive_stock(10)
    urun.issue_stock(3)
    kaydet(depo, urun)

    yuklenen = Product.from_history(urun.id, depo.load_stream(urun.id))

    assert yuklenen.quantity == 7
    assert yuklenen.version == 3


def test_ayni_sku_iki_kez_kaydedilemez(depo):
    kaydet(depo, Product.register("KLV-01", "Klavye"))

    with pytest.raises(DuplicateSkuError):
        kaydet(depo, Product.register("klv-01", "Başka Klavye"))

    assert depo.count() == 1  # ikinci ürünün olayı yazılmadı


def test_eski_surumle_yazma_reddedilir(depo):
    """Ali ve Ayşe senaryosu: ikisi de sürüm 2'yi okuyup yazmaya çalışır."""
    urun = Product.register("KLV-01", "Klavye")
    urun.receive_stock(10)
    kaydet(depo, urun)                                     # sürüm 2

    ali = Product.from_history(urun.id, depo.load_stream(urun.id))
    ayse = Product.from_history(urun.id, depo.load_stream(urun.id))

    ali.issue_stock(8)
    kaydet(depo, ali, beklenen_surum=2)                    # başarılı, sürüm 3

    ayse.issue_stock(8)
    with pytest.raises(ConcurrencyError):
        kaydet(depo, ayse, beklenen_surum=2)               # reddedildi

    son_hal = Product.from_history(urun.id, depo.load_stream(urun.id))
    assert son_hal.quantity == 2                           # stok eksiye düşmedi


def test_read_all_genel_sirayla_okur(depo):
    a = Product.register("A-1", "A")
    b = Product.register("B-1", "B")
    kaydet(depo, a)
    kaydet(depo, b)

    olaylar = depo.read_all()

    assert [e.position for e in olaylar] == [1, 2]
    assert depo.read_all(after_position=1)[0].aggregate_id == b.id