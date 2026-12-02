"""I1 regressions: /logout is unauthenticated+unratest-limited, and refresh
token validation scans O(n) pbkdf2 hashes instead of using the user_id index.

Attack: anyone (no token) can POST /logout with a guessed refresh token at
auth-limiter-exempt speed; each attempt runs a pbkdf2 check against every
unexpired refresh token in the table.
"""
from unittest.mock import patch


def test_logout_route_is_rate_limited(app, client):
    from app.middleware.rate_limit import reset_buckets

    reset_buckets()
    # auth class = 5/min; the 6th logout from one IP must be 429
    for _ in range(5):
        client.post("/api/v1/logout", json={"refresh_token": "guess"})
    resp = client.post("/api/v1/logout", json={"refresh_token": "guess"})
    assert resp.status_code == 429
    assert "Retry-After" in resp.headers


def test_get_valid_refresh_token_selects_by_hash_prefix_not_all_rows(mock_db):
    """Lookup must not select every unrevoked row and pbkdf2-scan them."""
    from app.models.user import User

    # 60 stored tokens; the target is the last — O(n) scan costs 60 pbkdf2 checks
    rows = [{"id": i, "user_id": 7, "expires_at": None, "token_hash": f"hash-{i}"} for i in range(60)]
    select = mock_db.table.return_value.select.return_value
    select.is_.return_value.execute.return_value.data = rows

    calls = []
    with patch(
        "werkzeug.security.check_password_hash",
        side_effect=lambda h, t: calls.append((h, t)) or (h == "hash-59"),
    ):
        User.get_valid_refresh_token("refresh-token")
    # fix: lookup filtered by a hash-derived key server-side (range scan or eq),
    # so at most ONE row comes back and at most ONE pbkdf2 check runs.
    assert len(calls) <= 1, f"pbkdf2 ran {len(calls)}x — O(n) scan"
