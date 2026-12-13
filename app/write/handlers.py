"""Komut işleyicileri ve komut yolu (Command Bus).

Her işleyici aynı akışı izler:
  1. Ürünü olay deposundan yükle
  2. İş kuralını ürün üzerinde çalıştır -> yeni olaylar üretilir
  3. Yeni olayları eşzamanlılık kontrolüyle depoya ekle
  4. Abonelere (okuma tarafına) haber ver
"""

from __future__ import annotations

from typing import Callable, Union

from app.domain.events import DomainEvent
from app.domain.exceptions import ConcurrencyError, ProductNotFoundError, ValidationError
from app.domain.product import MAX_QUANTITY, Product

from .commands import (
    AdjustStock,
    CommandResult,
    DeactivateProduct,
    IssueStock,
    ReceiveStock,
    RegisterProduct,
)
from .event_store import EventStore

Subscriber = Callable[[list[DomainEvent]], None]
Command = Union[RegisterProduct, ReceiveStock, IssueStock, AdjustStock, DeactivateProduct]


class CommandBus:
    def __init__(self, event_store: EventStore):
        self.event_store = event_store
        self._subscribers: list[Subscriber] = []
        # Komut tipi -> işleyici fonksiyon eşlemesi
        self._handlers = {
            RegisterProduct: self._handle_register,
            ReceiveStock: self._handle_receive,
            IssueStock: self._handle_issue,
            AdjustStock: self._handle_adjust,
            DeactivateProduct: self._handle_deactivate,
        }

    def subscribe(self, subscriber: Subscriber) -> None:
        """Yeni olaylar kaydedildiğinde çağrılacak bir fonksiyon ekler."""
        self._subscribers.append(subscriber)

    def dispatch(self, command: Command) -> CommandResult:
        """Komutu tipine göre doğru işleyiciye yönlendirir."""
        handler = self._handlers.get(type(command))
        if handler is None:
            raise ValueError(f"Bu komut için işleyici yok: {type(command).__name__}")
        return handler(command)

    # ------------------------------------------------------------------
    # Ortak adımlar
    # ------------------------------------------------------------------
    def _load(self, product_id: str, expected_version: int | None) -> Product:
        history = self.event_store.load_stream(product_id)
        if not history:
            raise ProductNotFoundError(product_id)
        product = Product.from_history(product_id, history)
        if expected_version is not None and expected_version != product.version:
            raise ConcurrencyError(product_id, expected_version, product.version)
        return product

    def _save(self, product: Product, loaded_version: int) -> CommandResult:
        stored = self.event_store.append(product.id, loaded_version, product.pending_events)
        product.clear_pending()
        for subscriber in self._subscribers:
            subscriber(stored)
        return CommandResult(
            product_id=product.id,
            version=stored[-1].version,
            events=tuple(e.event_type for e in stored),
        )

    # ------------------------------------------------------------------
    # İşleyiciler
    # ------------------------------------------------------------------
    def _handle_register(self, cmd: RegisterProduct) -> CommandResult:
        qty = cmd.initial_quantity
        if isinstance(qty, bool) or not isinstance(qty, int):
            raise ValidationError("'initial_quantity' tam sayı olmalıdır")
        if qty < 0:
            raise ValidationError("Açılış stoğu negatif olamaz")
        if qty > MAX_QUANTITY:
            raise ValidationError(f"'initial_quantity' en fazla {MAX_QUANTITY} olabilir")
        product = Product.register(cmd.sku, cmd.name, cmd.category, cmd.unit_price, cmd.min_stock)
        if qty > 0:
            product.receive_stock(qty, "Açılış stoğu")
        return self._save(product, loaded_version=0)

    def _handle_receive(self, cmd: ReceiveStock) -> CommandResult:
        product = self._load(cmd.product_id, cmd.expected_version)
        loaded = product.version
        product.receive_stock(cmd.quantity, cmd.reference)
        return self._save(product, loaded)

    def _handle_issue(self, cmd: IssueStock) -> CommandResult:
        product = self._load(cmd.product_id, cmd.expected_version)
        loaded = product.version
        product.issue_stock(cmd.quantity, cmd.reference)
        return self._save(product, loaded)

    def _handle_adjust(self, cmd: AdjustStock) -> CommandResult:
        product = self._load(cmd.product_id, cmd.expected_version)
        loaded = product.version
        product.adjust_stock(cmd.counted_quantity, cmd.reason)
        return self._save(product, loaded)

    def _handle_deactivate(self, cmd: DeactivateProduct) -> CommandResult:
        product = self._load(cmd.product_id, cmd.expected_version)
        loaded = product.version
        product.deactivate()
        return self._save(product, loaded)