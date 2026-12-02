"""H1 regression: SECRET_KEY must never fall back to a known default.

A misconfigured deploy (env var missing) must fail closed — raise at
startup — instead of silently signing tokens with "dev-secret-change-me",
which lets anyone forge an is_admin token.
"""
import pytest

from app.middleware import auth as auth_mod


def test_weak_default_secret_rejected(monkeypatch):
    monkeypatch.delenv("SECRET_KEY", raising=False)
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        auth_mod._secret()


def test_weak_known_default_rejected(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "dev-secret-change-me")
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        auth_mod._secret()


def test_short_secret_rejected(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "short")
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        auth_mod._secret()


def test_strong_secret_accepted(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "x" * 32)
    assert auth_mod._secret() == "x" * 32
