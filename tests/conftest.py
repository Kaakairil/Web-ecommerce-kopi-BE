"""Shared fixtures: mocked Supabase layer for unit tests."""
from unittest.mock import MagicMock

import pytest


@pytest.fixture(autouse=True)
def test_secret_key(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "test-only-secret-key-at-least-32-bytes-long")


@pytest.fixture()
def mock_db(monkeypatch):
    """Replace app.supabase_client.db with a MagicMock; returns the mock."""
    m = MagicMock()
    import app.supabase_client as sc

    monkeypatch.setattr(sc, "db", m)
    # Models import `db` directly (`from app.supabase_client import db`);
    # patch every module-level binding too or the real client gets hit.
    import importlib

    for mod_name in ("app.models.payment", "app.models.stock",
                     "app.models.transaction", "app.models.product",
                     "app.models.user", "app.models.cart"):
        try:
            mod = importlib.import_module(mod_name)
        except ModuleNotFoundError:
            continue  # optional model not present
        monkeypatch.setattr(mod, "db", m, raising=False)
    return m


@pytest.fixture()
def app(mock_db):
    from app import create_app

    application = create_app()
    application.config["TESTING"] = True
    return application


@pytest.fixture()
def client(app):
    return app.test_client()
