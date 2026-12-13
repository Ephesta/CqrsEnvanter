"""Uçtan uca API testleri: HTTP istekleri, durum kodları ve JSON hata yanıtları."""


def kaydet(client, sku="KLV-01", qty=10, min_stock=0):
    res = client.post("/api/commands/products", json={
        "sku": sku, "name": f"Ürün {sku}", "category": "Test",
        "unit_price": 10, "min_stock": min_stock, "initial_quantity": qty,
    })
    assert res.status_code == 201
    return res.get_json()["product_id"]


def test_kayit_201_doner_ama_urun_verisi_dondurmez(client):
    res = client.post("/api/commands/products", json={"sku": "A-1", "name": "Klavye", "initial_quantity": 5})
    body = res.get_json()

    assert res.status_code == 201
    assert body["version"] == 2
    assert "quantity" not in body  # CQRS: komut veri döndürmez


def test_komutlar_sonra_sorgular(client):
    urun_id = kaydet(client, qty=10, min_stock=3)

    assert client.post(f"/api/commands/products/{urun_id}/issue", json={"quantity": 8, "reference": "Sipariş"}).status_code == 200
    assert client.post(f"/api/commands/products/{urun_id}/receive", json={"quantity": 1}).status_code == 200

    urun = client.get(f"/api/queries/products/{urun_id}").get_json()
    assert urun["quantity"] == 3
    assert urun["is_low_stock"] is True

    hareket = client.get(f"/api/queries/products/{urun_id}/movements").get_json()
    assert len(hareket["items"]) == 3

    panel = client.get("/api/queries/dashboard").get_json()
    assert panel["low_stock_count"] == 1


def test_yetersiz_stok_409(client):
    urun_id = kaydet(client, qty=2)
    res = client.post(f"/api/commands/products/{urun_id}/issue", json={"quantity": 5})

    assert res.status_code == 409
    assert res.get_json()["error"] == "insufficient_stock"


def test_eksik_alan_400(client):
    urun_id = kaydet(client)
    res = client.post(f"/api/commands/products/{urun_id}/receive", json={"reference": "x"})

    assert res.status_code == 400
    assert res.get_json()["error"] == "validation_error"


def test_gecersiz_sayi_400(client):
    res = client.post("/api/commands/products", json={"sku": "A", "name": "B", "unit_price": "abc"})
    assert res.status_code == 400


def test_bozuk_json_400(client):
    res = client.post("/api/commands/products", data="{ bozuk", content_type="application/json")
    assert res.status_code == 400


def test_olmayan_urun_404(client):
    assert client.post("/api/commands/products/yok/receive", json={"quantity": 1}).status_code == 404
    assert client.get("/api/queries/products/yok").status_code == 404


def test_eski_surum_409(client):
    urun_id = kaydet(client)  # sürüm 2
    ilk = client.post(f"/api/commands/products/{urun_id}/issue", json={"quantity": 1, "expected_version": 2})
    ikinci = client.post(f"/api/commands/products/{urun_id}/issue", json={"quantity": 1, "expected_version": 2})

    assert ilk.status_code == 200
    assert ikinci.status_code == 409
    assert ikinci.get_json()["error"] == "concurrency_conflict"


def test_manuel_mod_nihai_tutarlilik(client):
    assert client.post("/api/admin/projections/mode", json={"mode": "manual"}).status_code == 200
    urun_id = kaydet(client, qty=4)

    assert client.get(f"/api/queries/products/{urun_id}").status_code == 404  # okuma modeli geride
    assert client.get("/api/admin/projections/status").get_json()["lag"] == 2

    client.post("/api/admin/projections/catch-up")

    assert client.get(f"/api/queries/products/{urun_id}").get_json()["quantity"] == 4


def test_rebuild_ve_olay_listesi(client):
    kaydet(client, qty=3)
    res = client.post("/api/admin/projections/rebuild").get_json()

    assert res["processed"] == 2
    assert client.get("/api/admin/events").get_json()["total"] == 2


def test_ana_sayfa_acilir(client):
    res = client.get("/")
    assert res.status_code == 200
    assert "CQRS" in res.get_data(as_text=True)
