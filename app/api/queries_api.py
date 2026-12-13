"""Sorgu uç noktaları (okuma tarafı) ve yönetim uç noktaları.

Sorgu uç noktaları yalnızca GET kabul eder ve sadece okuma veritabanını
kullanır. Yönetim uç noktaları projeksiyonun durumunu gösterir ve yeniden
oluşturulmasını sağlar.
"""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from app.domain.exceptions import ValidationError

from .errors import require_json

queries_bp = Blueprint("queries", __name__, url_prefix="/api/queries")
admin_bp = Blueprint("admin", __name__, url_prefix="/api/admin")


def _container():
    return current_app.extensions["container"]


def _flag(name: str) -> bool:
    return request.args.get(name, "").lower() in ("1", "true", "yes", "evet")


# ----------------------------------------------------------------------
# Sorgular
# ----------------------------------------------------------------------
@queries_bp.get("/products")
def list_products():
    items = _container().queries.list_products(
        search=request.args.get("q"),
        category=request.args.get("category") or None,
        low_stock_only=_flag("low_stock"),
        include_inactive=_flag("include_inactive"),
    )
    return jsonify({"items": items, "count": len(items)})


@queries_bp.get("/products/<product_id>")
def get_product(product_id: str):
    return jsonify(_container().queries.get_product(product_id))


@queries_bp.get("/products/<product_id>/movements")
def product_movements(product_id: str):
    q = _container().queries
    q.get_product(product_id)  # yoksa 404
    limit = request.args.get("limit", 50, type=int)
    return jsonify({"items": q.get_movements(product_id, limit)})


@queries_bp.get("/movements")
def recent_movements():
    limit = request.args.get("limit", 20, type=int)
    return jsonify({"items": _container().queries.get_movements(None, limit)})


@queries_bp.get("/dashboard")
def dashboard():
    return jsonify(_container().queries.dashboard())


# ----------------------------------------------------------------------
# Yönetim: olay deposu ve projeksiyon
# ----------------------------------------------------------------------
@admin_bp.get("/events")
def list_events():
    """Olay deposunu inceleme amaçlı gösterir (son N olay)."""
    store = _container().event_store
    limit = max(1, min(request.args.get("limit", 30, type=int), 500))
    after = max(0, store.last_position() - limit)
    events = [e.to_dict() for e in store.read_all(after_position=after)]
    events.reverse()
    return jsonify({"items": events, "total": store.count()})


@admin_bp.get("/projections/status")
def projection_status():
    c = _container()
    status = c.projector.status()
    status["mode"] = c.projection_mode
    return jsonify(status)


@admin_bp.post("/projections/catch-up")
def projection_catch_up():
    processed = _container().projector.catch_up()
    return jsonify({"processed": processed, **_container().projector.status()})


@admin_bp.post("/projections/rebuild")
def projection_rebuild():
    processed = _container().projector.rebuild()
    return jsonify({"processed": processed, **_container().projector.status()})


@admin_bp.post("/projections/mode")
def projection_mode():
    data = require_json()
    mode = data.get("mode")
    try:
        _container().set_projection_mode(mode)
    except ValueError:
        raise ValidationError("Mod 'sync' veya 'manual' olmalıdır") from None
    return jsonify({"mode": _container().projection_mode})
