"""Alan (domain) katmanı hata sınıfları.

Her hata bir `code` ve bir HTTP durum kodu taşır; API katmanı bunu
kullanarak tutarlı bir JSON hata yanıtı üretir.
"""


class DomainError(Exception):
    """Tüm iş kuralı hatalarının temel sınıfı."""

    code = "domain_error"
    http_status = 400

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class ValidationError(DomainError):
    """Geçersiz veri: boş ad, negatif miktar vb."""

    code = "validation_error"
    http_status = 400


class ProductNotFoundError(DomainError):
    """İstenen kimlikte ürün yok."""

    code = "product_not_found"
    http_status = 404

    def __init__(self, product_id: str):
        super().__init__(f"Ürün bulunamadı: {product_id}")
        self.product_id = product_id


class InsufficientStockError(DomainError):
    """Stokta olandan fazla çıkış yapılmak istendi."""

    code = "insufficient_stock"
    http_status = 409

    def __init__(self, available: int, requested: int):
        super().__init__(f"Yetersiz stok: mevcut {available}, istenen {requested}")
        self.available = available
        self.requested = requested


class DuplicateSkuError(DomainError):
    """Aynı stok kodu (SKU) ile ikinci bir ürün kaydedilmek istendi."""

    code = "duplicate_sku"
    http_status = 409

    def __init__(self, sku: str):
        super().__init__(f"Bu stok kodu (SKU) zaten kayıtlı: {sku}")


class ProductInactiveError(DomainError):
    """Pasifleştirilmiş ürün üzerinde işlem yapılmak istendi."""

    code = "product_inactive"
    http_status = 409

    def __init__(self, product_id: str):
        super().__init__(f"Ürün pasif durumda, işlem yapılamaz: {product_id}")


class ConcurrencyError(DomainError):
    """İki işlem aynı ürünü aynı anda güncellemeye çalıştı."""

    code = "concurrency_conflict"
    http_status = 409

    def __init__(self, aggregate_id: str, expected: int, actual: int):
        super().__init__(
            f"Eşzamanlılık çakışması: beklenen sürüm {expected}, güncel sürüm {actual}"
        )
        self.aggregate_id = aggregate_id
        self.expected = expected
        self.actual = actual