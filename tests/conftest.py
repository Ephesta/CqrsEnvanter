"""Ortak pytest fixture'ları."""

import pytest

from app import create_app


@pytest.fixture
def client(tmp_path):
    """Her test için geçici veritabanlarıyla çalışan bir Flask test istemcisi."""
    app = create_app({
        "TESTING": True,
        "WRITE_DB_PATH": str(tmp_path / "write.db"),
        "READ_DB_PATH": str(tmp_path / "read.db"),
    })
    return app.test_client()
