"""Komut uç noktaları (yazma tarafı).

Bu uç noktalar yalnızca POST kabul eder ve ürün verisi DÖNDÜRMEZ; sadece
işlemin sonucunu (ürün kimliği, yeni sürüm, üretilen olaylar) bildirir.
Güncel veriyi görmek için sorgu uç noktaları kullanılmalıdır.
"""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from app.write.commands import (
    AdjustStock,
    DeactivateProduct,
    IssueStock,
    ReceiveStock,
    RegisterProduct,
)

from .errors import as_float, as_int, optional_int, require_field, require_json

bp = Blueprint("commands", __name__, url_prefix="/api/commands")


def _bus():
    return current_app.extensions["container"].command_bus


@bp.post("/products")
def register_product():
    data = require_json()
    cmd = RegisterProduct(
        sku=str(require_field(data, "sku")),
        name=str(require_field(data, "name")),
        category=str(data.get("category") or "Genel"),
        unit_price=as_float(data.get("unit_price", 0) or 0, "unit_price"),
        min_stock=as_int(data.get("min_stock", 0) or 0, "min_stock"),
        initial_quantity=as_int(data.get("initial_quantity", 0) or 0, "initial_quantity"),
    )
    result = _bus().dispatch(cmd)
    return jsonify(result.to_dict()), 201


@bp.post("/products/<product_id>/receive")
def receive_stock(product_id: str):
    data = require_json()
    cmd = ReceiveStock(
        product_id=product_id,
        quantity=as_int(require_field(data, "quantity"), "quantity"),
        reference=str(data.get("reference") or ""),
        expected_version=optional_int(data, "expected_version"),
    )
    return jsonify(_bus().dispatch(cmd).to_dict())


@bp.post("/products/<product_id>/issue")
def issue_stock(product_id: str):
    data = require_json()
    cmd = IssueStock(
        product_id=product_id,
        quantity=as_int(require_field(data, "quantity"), "quantity"),
        reference=str(data.get("reference") or ""),
        expected_version=optional_int(data, "expected_version"),
    )
    return jsonify(_bus().dispatch(cmd).to_dict())


@bp.post("/products/<product_id>/adjust")
def adjust_stock(product_id: str):
    data = require_json()
    counted = data.get("counted_quantity")
    if counted is None or counted == "":
        require_field(data, "counted_quantity")
    cmd = AdjustStock(
        product_id=product_id,
        counted_quantity=as_int(counted, "counted_quantity"),
        reason=str(data.get("reason") or ""),
        expected_version=optional_int(data, "expected_version"),
    )
    return jsonify(_bus().dispatch(cmd).to_dict())


@bp.post("/products/<product_id>/deactivate")
def deactivate_product(product_id: str):
    # Gövde isteğe bağlıdır; yalnızca expected_version gönderilebilir.
    data = require_json() if request.get_data() else {}
    cmd = DeactivateProduct(
        product_id=product_id,
        expected_version=optional_int(data, "expected_version"),
    )
    return jsonify(_bus().dispatch(cmd).to_dict())
