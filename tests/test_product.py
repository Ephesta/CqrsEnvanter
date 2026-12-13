"""Product aggregate'inin birim testleri (veritabanı yok, sadece iş kuralları)."""

import pytest

from app.domain import events as ev
from app.domain.exceptions import (
    InsufficientStockError,
    ProductInactiveError,
    ValidationError,
)
from app.domain.product import Product


def yeni_urun(stok: int = 0) -> Product:
    """Testlerde kullanılacak hazır bir ürün oluşturur."""
    urun = Product.register("klv-01", "Klavye", "Elektronik", 100, min_stock=5)
    if stok > 0:
        urun.receive_stock(stok, "açılış")
    return urun


def test_kayit_skuyu_buyuk_harfe_cevirir_ve_olay_uretir():
    urun = Product.register("  klv-01 ", " Klavye ")

    assert urun.sku == "KLV-01"
    assert urun.name == "Klavye"
    assert urun.category == "Genel"
    assert urun.active is True
    assert [e.event_type for e in urun.pending_events] == [ev.PRODUCT_REGISTERED]


@pytest.mark.parametrize("sku, ad", [("", "Klavye"), ("KLV-01", "   ")])
def test_bos_sku_veya_ad_reddedilir(sku, ad):
    with pytest.raises(ValidationError):
        Product.register(sku, ad)


def test_stok_girisi_miktari_artirir():
    urun = yeni_urun(stok=10)
    urun.receive_stock(5, "irsaliye")

    assert urun.quantity == 15
    assert urun.pending_events[-1].data["new_quantity"] == 15


@pytest.mark.parametrize("miktar", [0, -3])
def test_sifir_veya_negatif_giris_reddedilir(miktar):
    urun = yeni_urun()
    with pytest.raises(ValidationError):
        urun.receive_stock(miktar)


def test_stoktan_fazla_cikis_yapilamaz_ve_olay_uretilmez():
    urun = yeni_urun(stok=3)
    olay_sayisi = len(urun.pending_events)

    with pytest.raises(InsufficientStockError) as hata:
        urun.issue_stock(5, "satış")

    assert hata.value.available == 3
    assert hata.value.requested == 5
    assert urun.quantity == 3                          # stok değişmedi
    assert len(urun.pending_events) == olay_sayisi     # yeni olay yok


def test_sayim_duzeltmesi_farki_kaydeder():
    urun = yeni_urun(stok=10)
    urun.adjust_stock(7, "sayım")

    assert urun.quantity == 7
    assert urun.pending_events[-1].data["difference"] == -3


def test_sayim_duzeltmesi_aciklama_ister():
    urun = yeni_urun(stok=10)
    with pytest.raises(ValidationError):
        urun.adjust_stock(8, "  ")


def test_stoklu_urun_pasiflestirilemez():
    urun = yeni_urun(stok=2)
    with pytest.raises(ValidationError):
        urun.deactivate()


def test_pasif_urune_islem_yapilamaz():
    urun = yeni_urun()
    urun.deactivate()

    with pytest.raises(ProductInactiveError):
        urun.receive_stock(1)


def test_urun_olay_gecmisinden_yeniden_kurulur():
    """Event Sourcing'in kanıtı: aynı olaylar -> aynı durum."""
    orijinal = yeni_urun(stok=10)
    orijinal.issue_stock(4)
    gecmis = orijinal.pending_events

    yeniden = Product.from_history(orijinal.id, gecmis)

    assert yeniden.quantity == 6
    assert yeniden.version == 3
    assert yeniden.sku == "KLV-01"

def test_none_referans_ve_aciklama_cokertmez():
    urun = yeni_urun(stok=10)
    urun.receive_stock(1, None)
    urun.issue_stock(1, None)

    assert urun.pending_events[-1].data["reference"] == ""
    with pytest.raises(ValidationError):
        urun.adjust_stock(3, None)


@pytest.mark.parametrize("deger", ["5", 2.5, None, True])
def test_yanlis_tipte_miktar_validation_error_verir(deger):
    urun = yeni_urun(stok=10)
    with pytest.raises(ValidationError):
        urun.receive_stock(deger)
    with pytest.raises(ValidationError):
        urun.adjust_stock(deger, "sayım")


@pytest.mark.parametrize("fiyat", [float("nan"), float("inf"), "10", 10**12])
def test_gecersiz_birim_fiyat_reddedilir(fiyat):
    with pytest.raises(ValidationError):
        Product.register("A-1", "Ürün", unit_price=fiyat)


def test_ust_siniri_asan_miktar_reddedilir():
    from app.domain.product import MAX_QUANTITY

    urun = yeni_urun(stok=10)
    with pytest.raises(ValidationError):
        urun.receive_stock(MAX_QUANTITY)  # 10 + MAX_QUANTITY sınırı aşar
    with pytest.raises(ValidationError):
        urun.adjust_stock(MAX_QUANTITY + 1, "sayım")


def test_kritik_stok_kurali_yazma_modelinde_de_ayni():
    urun = yeni_urun(stok=6)  # min_stock = 5
    assert urun.is_low_stock is False

    urun.issue_stock(1)
    assert urun.is_low_stock is True  # eşit olduğunda kritik

    urun.issue_stock(5)
    urun.deactivate()
    assert urun.is_low_stock is False  # pasif ürün kritik sayılmaz
