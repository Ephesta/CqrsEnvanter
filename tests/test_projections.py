"""Projeksiyon testleri: olaylardan okuma modelinin doğru üretilmesi."""

from contextlib import closing

import pytest

from app.read.projections import InventoryProjector, connect_read_db
from app.write.commands import AdjustStock, DeactivateProduct, IssueStock, RegisterProduct
from app.write.event_store import EventStore
from app.write.handlers import CommandBus


@pytest.fixture
def sistem(tmp_path):
    """Yazma ve okuma tarafı: iki AYRI veritabanı dosyası."""
    depo = EventStore(str(tmp_path / "write.db"))
    bus = CommandBus(depo)
    projektor = InventoryProjector(depo, str(tmp_path / "read.db"))
    bus.subscribe(projektor)  # her komuttan sonra okuma modeli güncellenir
    return bus, projektor


def urun_satiri(projektor, urun_id):
    with closing(connect_read_db(projektor.read_db_path)) as conn:
        return conn.execute("SELECT * FROM product_view WHERE product_id = ?", (urun_id,)).fetchone()


def hareketler(projektor, urun_id):
    with closing(connect_read_db(projektor.read_db_path)) as conn:
        return conn.execute(
            "SELECT * FROM stock_movement_view WHERE product_id = ? ORDER BY position", (urun_id,)
        ).fetchall()


def test_urun_gorunumu_stok_ve_degeri_gosterir(sistem):
    bus, projektor = sistem
    urun_id = bus.dispatch(RegisterProduct("KLV-01", "Klavye", unit_price=12.5, initial_quantity=10)).product_id
    bus.dispatch(IssueStock(urun_id, 4))

    satir = urun_satiri(projektor, urun_id)

    assert satir["quantity"] == 6
    assert satir["stock_value"] == 75.0
    assert satir["version"] == 3


def test_kritik_stok_bayragi(sistem):
    bus, projektor = sistem
    urun_id = bus.dispatch(RegisterProduct("KLV-01", "Klavye", min_stock=5, initial_quantity=10)).product_id
    assert urun_satiri(projektor, urun_id)["is_low_stock"] == 0

    bus.dispatch(IssueStock(urun_id, 5))  # 5 <= 5 -> kritik

    assert urun_satiri(projektor, urun_id)["is_low_stock"] == 1


def test_hareketler_isaretli_kaydedilir(sistem):
    bus, projektor = sistem
    urun_id = bus.dispatch(RegisterProduct("KLV-01", "Klavye", initial_quantity=10)).product_id
    bus.dispatch(IssueStock(urun_id, 3))
    bus.dispatch(AdjustStock(urun_id, 5, "sayım"))

    kayitlar = hareketler(projektor, urun_id)

    assert [h["movement_type"] for h in kayitlar] == ["IN", "OUT", "ADJUST"]
    assert [h["quantity"] for h in kayitlar] == [10, -3, -2]
    assert kayitlar[-1]["balance_after"] == 5


def test_kategori_ozeti_sadece_aktif_urunleri_sayar(sistem):
    bus, projektor = sistem
    bus.dispatch(RegisterProduct("E-1", "Mouse", "Elektronik", unit_price=100, initial_quantity=2))
    bus.dispatch(RegisterProduct("E-2", "Kablo", "Elektronik", unit_price=50, initial_quantity=4))
    k = bus.dispatch(RegisterProduct("K-1", "Kalem", "Kırtasiye")).product_id
    bus.dispatch(DeactivateProduct(k))

    with closing(connect_read_db(projektor.read_db_path)) as conn:
        ozet = conn.execute("SELECT * FROM category_view").fetchall()

    assert len(ozet) == 1
    assert ozet[0]["category"] == "Elektronik"
    assert ozet[0]["total_quantity"] == 6
    assert ozet[0]["total_value"] == 400.0


def test_catch_up_ayni_olayi_iki_kez_islemez(sistem):
    bus, projektor = sistem
    urun_id = bus.dispatch(RegisterProduct("KLV-01", "Klavye", initial_quantity=10)).product_id

    assert projektor.catch_up() == 0  # yeni olay yok
    assert projektor.catch_up() == 0

    assert len(hareketler(projektor, urun_id)) == 1
    assert projektor.status()["up_to_date"] is True


def test_rebuild_ayni_okuma_modelini_uretir(sistem):
    bus, projektor = sistem
    urun_id = bus.dispatch(RegisterProduct("KLV-01", "Klavye", unit_price=3, initial_quantity=10)).product_id
    bus.dispatch(IssueStock(urun_id, 2))
    once = dict(urun_satiri(projektor, urun_id))

    islenen = projektor.rebuild()

    assert islenen == 3
    assert dict(urun_satiri(projektor, urun_id)) == once


def test_abone_olmayan_projektor_geride_kalir(tmp_path):
    """Nihai tutarlılık: yazma tarafı başarılı, okuma tarafı henüz habersiz."""
    depo = EventStore(str(tmp_path / "write.db"))
    bus = CommandBus(depo)
    projektor = InventoryProjector(depo, str(tmp_path / "read.db"))  # abone DEĞİL

    urun_id = bus.dispatch(RegisterProduct("KLV-01", "Klavye", initial_quantity=10)).product_id

    assert urun_satiri(projektor, urun_id) is None
    assert projektor.status()["lag"] == 2

    projektor.catch_up()

    assert urun_satiri(projektor, urun_id)["quantity"] == 10
