"""Merkezi hata yönetimi: tüm istisnalar tutarlı JSON yanıtlarına dönüştürülür."""

from __future__ import annotations

import logging
import math
from typing import Any

from flask import Flask, Response, jsonify, request
from werkzeug.exceptions import HTTPException

from app.domain.exceptions import DomainError, ValidationError

log = logging.getLogger(__name__)


def error_response(code: str, message: str, status: int, **extra: Any) -> tuple[Response, int]:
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


def require_field(data: dict, name: str) -> Any:
    """Alanın var ve boş olmadığını garanti eder; değeri döndürür."""
    if name not in data or data[name] is None or data[name] == "":
        raise ValidationError(f"'{name}' alanı zorunludur")
    return data[name]


def optional_int(data: dict, name: str) -> int | None:
    """Alan yoksa veya boşsa None, varsa tam sayıya çevrilmiş değeri döndürür."""
    value = data.get(name)
    if value is None or value == "":
        return None
    return as_int(value, name)


def as_int(value: Any, name: str) -> int:
    """Formdan gelen "5" gibi değerleri kabul eder, "5.5" veya "abc" reddedilir."""
    if isinstance(value, bool):
        raise ValidationError(f"'{name}' tam sayı olmalıdır")
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str):
        text = value.strip()
        digits = text[1:] if text[:1] in "+-" else text
        if digits.isascii() and digits.isdigit():
            # Python 4300 haneden uzun metni int'e çevirmeyi reddeder (ValueError -> 500).
            # Bu uzunlukta bir sayı zaten hiçbir alanda geçerli değildir.
            if len(digits) > 18:
                raise ValidationError(f"'{name}' çok büyük bir sayı")
            return int(text)
    raise ValidationError(f"'{name}' tam sayı olmalıdır")


def as_float(value: Any, name: str) -> float:
    """Formdan gelen "12.5" gibi değerleri sayıya çevirir; NaN ve sonsuz reddedilir."""
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValidationError(f"'{name}' sayı olmalıdır")
    try:
        result = float(value)
    except (ValueError, OverflowError):
        raise ValidationError(f"'{name}' sayı olmalıdır") from None
    if not math.isfinite(result):
        raise ValidationError(f"'{name}' geçerli bir sayı olmalıdır")
    return result


def as_text(value: Any, name: str, default: str = "") -> str:
    """Metin alanını doğrular. None -> default; sayılar metne çevrilir;
    liste/nesne gibi değerler reddedilir (str() ile "['x']" gibi çöp üretmemek için)."""
    if value is None:
        return default
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    raise ValidationError(f"'{name}' metin olmalıdır")
