"""Merkezi hata yönetimi: tüm istisnalar tutarlı JSON yanıtlarına dönüştürülür."""

from __future__ import annotations

import logging

from flask import Flask, jsonify, request
from werkzeug.exceptions import HTTPException

from app.domain.exceptions import DomainError, ValidationError

log = logging.getLogger(__name__)


def error_response(code: str, message: str, status: int, **extra):
    body = {"error": code, "message": message}
    body.update(extra)
    return jsonify(body), status


def register_error_handlers(app: Flask) -> None:
    @app.errorhandler(DomainError)
    def handle_domain_error(exc: DomainError):
        log.info("İş kuralı hatası %s: %s", exc.code, exc.message)
        return error_response(exc.code, exc.message, exc.http_status)

    @app.errorhandler(HTTPException)
    def handle_http_error(exc: HTTPException):
        if not request.path.startswith("/api/"):
            return exc
        return error_response(
            exc.name.lower().replace(" ", "_"), exc.description or exc.name, exc.code or 500
        )

    @app.errorhandler(Exception)
    def handle_unexpected(exc: Exception):
        log.exception("Beklenmeyen hata")
        return error_response("internal_error", "Beklenmeyen bir sunucu hatası oluştu", 500)


def require_json() -> dict:
    """İstek gövdesinin geçerli bir JSON nesnesi olmasını garanti eder."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValidationError("İstek gövdesi geçerli bir JSON nesnesi olmalıdır")
    return data


def require_field(data: dict, name: str):
    if name not in data or data[name] is None or data[name] == "":
        raise ValidationError(f"'{name}' alanı zorunludur")
    return data[name]


def optional_int(data: dict, name: str):
    value = data.get(name)
    if value is None or value == "":
        return None
    return as_int(value, name)


def as_int(value, name: str) -> int:
    """Formdan gelen "5" gibi değerleri kabul eder, "5.5" veya "abc" reddedilir."""
    if isinstance(value, bool):
        raise ValidationError(f"'{name}' tam sayı olmalıdır")
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        return int(value.strip())
    raise ValidationError(f"'{name}' tam sayı olmalıdır")


def as_float(value, name: str) -> float:
    """Formdan gelen "12.5" gibi değerleri sayıya çevirir."""
    if isinstance(value, bool):
        raise ValidationError(f"'{name}' sayı olmalıdır")
    try:
        return float(value)
    except (TypeError, ValueError):
        raise ValidationError(f"'{name}' sayı olmalıdır") from None
