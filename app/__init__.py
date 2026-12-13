"""CQRS Tabanlı Envanter Yönetim Sistemi — Flask uygulama fabrikası."""

from __future__ import annotations

import logging
import os

from flask import Flask, render_template

from .api.commands_api import bp as commands_bp
from .api.errors import register_error_handlers
from .api.queries_api import admin_bp, queries_bp
from .container import Container

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def create_app(config: dict | None = None) -> Flask:
    app = Flask(
        __name__,
        template_folder="web/templates",
        static_folder="web/static",
    )
    data_dir = os.environ.get("ENVANTER_DATA_DIR", os.path.join(BASE_DIR, "data"))
    app.config.update(
        WRITE_DB_PATH=os.path.join(data_dir, "write.db"),
        READ_DB_PATH=os.path.join(data_dir, "read.db"),
        PROJECTION_MODE=os.environ.get("ENVANTER_PROJECTION_MODE", "sync"),
        JSON_AS_ASCII=False,
    )
    if config:
        app.config.update(config)
    app.json.ensure_ascii = False

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    app.extensions["container"] = Container(
        write_db_path=app.config["WRITE_DB_PATH"],
        read_db_path=app.config["READ_DB_PATH"],
        projection_mode=app.config["PROJECTION_MODE"],
    )

    app.register_blueprint(commands_bp)
    app.register_blueprint(queries_bp)
    app.register_blueprint(admin_bp)
    register_error_handlers(app)

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/health")
    def health():
        return {"status": "ok"}

    return app
