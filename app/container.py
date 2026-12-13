"""Bağımlılıkların bir araya getirildiği yer (composition root).

Yazma tarafı (EventStore + CommandBus) ile okuma tarafı (Projector +
Queries) farklı veritabanı dosyalarını kullanır. Aralarındaki tek köprü
olaylardır.
"""

from __future__ import annotations

import os

from app.read.projections import InventoryProjector
from app.read.queries import InventoryQueries
from app.write.event_store import EventStore
from app.write.handlers import CommandBus

PROJECTION_MODES = ("sync", "manual")


class Container:
    def __init__(self, write_db_path: str, read_db_path: str, projection_mode: str = "sync"):
        for path in (write_db_path, read_db_path):
            folder = os.path.dirname(os.path.abspath(path))
            os.makedirs(folder, exist_ok=True)

        self.event_store = EventStore(write_db_path)
        self.command_bus = CommandBus(self.event_store)
        self.projector = InventoryProjector(self.event_store, read_db_path)
        self.queries = InventoryQueries(read_db_path)
        self.projection_mode = "sync"
        self.set_projection_mode(projection_mode)

        # Projektör abone olur; "manual" modda bildirimleri yok sayar.
        self.command_bus.subscribe(self._on_events)
        # Uygulama açılırken kaçırılmış olay varsa okuma modelini güncelle.
        if self.projection_mode == "sync":
            self.projector.catch_up()

    def set_projection_mode(self, mode: str) -> None:
        if mode not in PROJECTION_MODES:
            raise ValueError(f"Geçersiz projeksiyon modu: {mode}")
        self.projection_mode = mode

    def _on_events(self, events) -> None:
        if self.projection_mode == "sync":
            self.projector(events)
