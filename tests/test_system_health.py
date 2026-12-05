"""Item 1: health endpoints cover DB dependency + respond correctly."""
from unittest.mock import MagicMock


def test_health_returns_ok(client):
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    assert resp.get_json()["status"] == "success"


def test_ready_ok_when_supabase_reachable(client, mock_db):
    mock_db.table.return_value.select.return_value.limit.return_value.execute.return_value = MagicMock(data=[{"id": 1}])
    resp = client.get("/api/v1/ready")
    assert resp.status_code == 200
    assert resp.get_json()["data"]["supabase"] == "ok"


def test_ready_503_when_supabase_down(client, mock_db):
    mock_db.table.return_value.select.return_value.limit.return_value.execute.side_effect = ConnectionError("down")
    resp = client.get("/api/v1/ready")
    assert resp.status_code == 503
    assert resp.get_json()["data"]["supabase"] == "unreachable"


def test_metrics_renders(client):
    from app.middleware import auth as auth_mod

    token = auth_mod.make_token({"id": 1, "username": "admin", "is_admin": True})
    resp = client.get(
        "/api/v1/metrics", headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 200
    assert resp.mimetype == "text/plain"
