# CQRS Tabanlı Envanter Yönetim Sistemi

Stok takibi yapan bir web uygulaması. **CQRS (Command Query Responsibility Segregation)** desenine göre
yazma (komut) ve okuma (sorgu) modelleri birbirinden tamamen ayrıştırılmıştır.

- **Yazma modeli:** `Product` aggregate'i iş kurallarını uygular. Her değişiklik **olay deposuna** (`data/write.db`) değiştirilemez bir olay olarak yazılır (Event Sourcing).
- **Okuma modeli:** **Projektör** olayları işleyerek ayrı bir veritabanında (`data/read.db`) ekranlara hazır tablolar üretir.
- **Projeksiyon:** Okuma modeli istenen an silinip tüm olaylardan baştan üretilebilir (rebuild). Manuel modda nihai tutarlılık (eventual consistency) canlı gösterilebilir.

## Mimari

```
 POST /api/commands/*                                GET /api/queries/*
        │                                                    ▲
        ▼                                                    │
 ┌──────────── YAZMA TARAFI ────────────┐      ┌──────────── OKUMA TARAFI ────────────┐
 │ Komut → CommandBus → İşleyici        │      │ InventoryQueries                     │
 │            │                         │      │      ▲                               │
 │            ▼                         │      │      │ read.db                       │
 │ Product (iş kuralları) → yeni olaylar│      │  product_view                        │
 │            │                         │      │  stock_movement_view                 │
 │            ▼                         │olay  │  category_view                       │
 │ EventStore → write.db (events) ──────┼─────►│ InventoryProjector (checkpoint)      │
 └──────────────────────────────────────┘      └──────────────────────────────────────┘
```

| Klasör | Sorumluluk |
|---|---|
| `app/domain` | `Product` aggregate, olaylar, hata sınıfları |
| `app/write` | Komutlar, komut işleyicileri (CommandBus), olay deposu |
| `app/read` | Projektör ve sorgu servisi |
| `app/api` | Flask uç noktaları ve merkezi hata yönetimi |
| `app/web` | Web arayüzü (HTML/CSS/JS) |
| `tests` | pytest testleri |

## Kullanılan teknolojiler

- **Python 3.10+** ve **Flask**: REST API ve web arayüzü
- **SQLite**: iki ayrı veritabanı dosyası (yazma ve okuma)
- **pytest**: otomatik testler
- **Git / GitHub**: sürüm kontrolü

## Kurulum

```powershell
git clone <depo-adresi>
cd CqrsEnvanter
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

## Çalıştırma

```powershell
python run.py --seed
```

Tarayıcıda **http://localhost:5000** adresini açın. `--seed` parametresi yalnızca olay deposu boşken 6 örnek ürün yükler.
Veriler `data/` klasöründe tutulur; sıfırdan başlamak için bu klasörü silmeniz yeterlidir.

İsteğe bağlı ortam değişkenleri:

| Değişken | Varsayılan | Açıklama |
|---|---|---|
| `ENVANTER_DATA_DIR` | `data/` | `write.db` ve `read.db` dosyalarının klasörü |
| `ENVANTER_PROJECTION_MODE` | `sync` | Başlangıç projeksiyon modu: `sync` veya `manual` |

## Testler

```powershell
python -m pytest -v
```

| Dosya | Tür | Neyi doğrular |
|---|---|---|
| `test_product.py` | Birim | İş kuralları: negatif stok yasağı, sayım düzeltme, pasifleştirme, olaylardan yeniden kurma |
| `test_event_store.py` | Entegrasyon | Olay deposu, SKU tekilliği, iyimser eşzamanlılık |
| `test_commands.py` | Entegrasyon | Komut işleyicileri, başarısız komutun olay yazmaması, abonelik |
| `test_projections.py` | Entegrasyon | Okuma modeli, kritik stok, idempotent catch-up, rebuild, nihai tutarlılık |
| `test_queries.py` | Entegrasyon | Arama, filtreler, hareket geçmişi, gösterge paneli |
| `test_api.py` | Uçtan uca | HTTP durum kodları (201/400/404/409), JSON hata yanıtları, kötü veride 400, tam akış |

## API

### Komutlar (yazma) — veri döndürmez, yalnızca `product_id`, `version`, `events`

| Yöntem | Uç nokta | Gövde |
|---|---|---|
| POST | `/api/commands/products` | `{sku, name, category, unit_price, min_stock, initial_quantity}` |
| POST | `/api/commands/products/<id>/receive` | `{quantity, reference, expected_version?}` |
| POST | `/api/commands/products/<id>/issue` | `{quantity, reference, expected_version?}` |
| POST | `/api/commands/products/<id>/adjust` | `{counted_quantity, reason, expected_version?}` |
| POST | `/api/commands/products/<id>/deactivate` | `{expected_version?}` (isteğe bağlı) |

### Sorgular (okuma)

| Yöntem | Uç nokta |
|---|---|
| GET | `/api/queries/products?q=&category=&low_stock=1&include_inactive=1` |
| GET | `/api/queries/products/<id>` |
| GET | `/api/queries/products/<id>/movements?limit=50` |
| GET | `/api/queries/movements?limit=20` |
| GET | `/api/queries/dashboard` |

### Yönetim

| Yöntem | Uç nokta | Açıklama |
|---|---|---|
| GET | `/api/admin/events?limit=30` | Olay deposundaki son olaylar (en fazla 500) |
| GET | `/api/admin/projections/status` | Checkpoint, gecikme (lag), mod |
| POST | `/api/admin/projections/catch-up` | Bekleyen olayları okuma modeline işle |
| POST | `/api/admin/projections/rebuild` | Okuma modelini sil, olaylardan baştan üret |
| POST | `/api/admin/projections/mode` | `{"mode": "sync" \| "manual"}` |

### Hata yanıtları

```json
{ "error": "insufficient_stock", "message": "Yetersiz stok: mevcut 3, istenen 10" }
```

| Kod | HTTP | Durum |
|---|---|---|
| `validation_error` | 400 | Eksik/geçersiz alan, bozuk JSON |
| `product_not_found` | 404 | Ürün yok |
| `insufficient_stock` | 409 | Stoktan fazla çıkış |
| `duplicate_sku` | 409 | Aynı stok kodu zaten var |
| `concurrency_conflict` | 409 | Ürün başkası tarafından güncellenmiş |
| `product_inactive` | 409 | Pasif ürüne işlem |
| `internal_error` | 500 | Beklenmeyen sunucu hatası |

`/api/` altındaki bilinmeyen adres veya yanlış yöntem gibi HTTP hataları da aynı biçimde döner
(ör. `not_found` 404, `method_not_allowed` 405).

Sayısal alanlar tam sayı olmalıdır (`"5"` kabul edilir, `"5.5"` veya `"abc"` reddedilir);
miktarlar ve kritik stok en fazla 1.000.000.000, birim fiyat sonlu ve 0–1.000.000.000 aralığında olmalıdır.
Metin alanlarına (`reference`, `reason` vb.) liste veya nesne gönderilirse `validation_error` döner.

## Sunum demo senaryosu

1. `python run.py --seed` ile başlatın. Ekranın solu **komut**, sağı **sorgu** tarafıdır.
2. Yeni ürün kaydedin → olay deposunda `ProductRegistered` + `StockReceived` belirir, ürün tabloya düşer.
3. Stoktan fazla çıkış deneyin → `Yetersiz stok` hatası; olay deposuna hiçbir şey yazılmaz.
4. İki sekme açın; birinde çıkış yapın, diğerinde yenilemeden çıkış yapın → eşzamanlılık çakışması.
5. Projeksiyonu **Manuel** yapın, giriş yapın → komut kabul edilir ama tablo değişmez ("1 olay geride"). **Yetiş** ile güncellenir.
   *Not:* Manuel modda aynı ürüne **Yetiş** demeden ikinci bir komut gönderilirse, "İyimser eşzamanlılık kontrolü"
   işaretliyken komut `409 concurrency_conflict` ile reddedilir: arayüz sürümü geride kalmış okuma modelinden alır.
   Bu bir hata değil, nihai tutarlılık ile iyimser kilidin birlikte çalıştığının kanıtıdır. Çakışmasız göstermek için
   kutuyu kaldırın ya da her ürüne tek komut gönderin.
6. **Baştan Oluştur** → okuma veritabanı silinip olaylardan aynen yeniden üretilir.
7. `python -m pytest -v` ile testleri gösterin.
