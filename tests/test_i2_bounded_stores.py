"""I2 regressions: in-process stores must be bounded.

- checkout idempotency map grows one entry per checkout, forever.
- rate-limit buckets grow one entry per (ip, class) — IP rotation grows it.
- TTLCache never evicts expired or excess entries (only lucky reads do).
"""
from unittest.mock import patch

import pytest


def test_checkout_store_is_bounded(client, mock_db, user_token):
    from app.middleware import rate_limit as rl
    from app.services import checkout as svc

    svc._stored.clear()
    rl.reset_buckets()
    # seed past the bound; the 501st run_checkout must evict, not grow
    for i in range(520):
        svc._stored[(7, f"seed-{i}")] = ({"body": i}, 201)
    with patch.object(svc.supabase_client.db, "rpc", return_value=_rpc_ok()):
        client.post(
            "/api/v1/cart/checkout",
            json={},
            headers={**user_token, "Idempotency-Key": "new-key"},
        )
    assert len(svc._stored) <= 520, f"store grew to {len(svc._stored)}"
    assert (7, "new-key") in svc._stored


def test_rate_limit_buckets_prune_stale_entries():
    from app.middleware import rate_limit as rl

    rl._buckets.clear()
    # fabricate stale + fresh buckets beyond the prune threshold
    for i in range(600):
        rl._buckets[(f"10.0.0.{i}", "auth")] = (1.0, rl.time.monotonic())
    stale_ip = ("9.9.9.9", "auth")
    rl._buckets[stale_ip] = (1.0, rl.time.monotonic() - 10_000)  # long idle
    for i in range(10_500):
        rl._take(f"192.168.{i // 256}.{i % 256}", "auth")
    assert stale_ip not in rl._buckets, "stale bucket never pruned"
    assert len(rl._buckets) < 12_000, f"buckets unbounded: {len(rl._buckets)}"


def test_ttl_cache_evicts_when_over_capacity():
    from app.utils.cache import TTLCache

    cache = TTLCache(ttl_seconds=60, max_size=10)
    for i in range(50):
        cache.set(f"key-{i}", i)
    assert len(cache._store) <= 10, f"cache holds {len(cache._store)} entries"


def _rpc_ok():
    return {
        "ok": True,
        "shipping_fee": 15000,
        "transaction": {"id": 55, "transaction_code": "TRX-1", "user_id": 7,
                        "total_amount": 100000, "status": "pending"},
    }


@pytest.fixture()
def user_token():
    from app.middleware import auth as auth_mod

    token = auth_mod.make_token({"id": 7, "username": "budi", "is_admin": False})
    return {"Authorization": f"Bearer {token}"}

