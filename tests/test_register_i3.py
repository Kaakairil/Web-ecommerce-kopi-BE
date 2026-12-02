"""I3 regressions: register hardening.

- no email format validation (anything non-blank accepted)
- client-settable is_verified / email_verified flags persisted
- duplicate email race: User.create raising a unique-violation surfaces as 500
"""
from unittest.mock import patch


def test_register_rejects_invalid_email(client, mock_db):
    from app.models.user import User

    with patch.object(User, "get_by_email", return_value=None), patch.object(
        User, "get_by_username", return_value=None
    ), patch.object(User, "create") as create:
        resp = client.post(
            "/api/v1/register",
            json={"username": "budi", "email": "not-an-email", "password": "password123"},
        )
    assert resp.status_code == 400
    create.assert_not_called()


def test_register_strips_privilege_flags(client, mock_db):
    """is_verified / email_verified must never be client-settable."""
    stored = {}

    def fake_create(data):
        stored.update(data)
        return {"id": 7, "username": "budi", "email": "b@example.com"}

    from app.models.user import User

    with patch.object(User, "create", side_effect=fake_create), patch.object(
        User, "get_by_email", return_value=None
    ), patch.object(User, "get_by_username", return_value=None):
        resp = client.post(
            "/api/v1/register",
            json={
                "username": "budi",
                "email": "b@example.com",
                "password": "password123",
                "is_verified": True,
                "email_verified": True,
            },
        )
    assert resp.status_code == 201
    assert stored.get("is_verified") is False
    assert stored.get("email_verified") is False


def test_register_duplicate_email_race_is_409_not_500(client, mock_db):
    """Concurrent registration: User.create raises on the unique index —
    must map to 409, not bubble as 500."""
    from app.models.user import User

    class UniqueViolation(Exception):
        pass

    with patch.object(User, "get_by_email", return_value=None), patch.object(
        User, "get_by_username", return_value=None
    ), patch.object(
        User, "create", side_effect=UniqueViolation("duplicate key value violates unique constraint")
    ):
        resp = client.post(
            "/api/v1/register",
            json={"username": "budi", "email": "b@example.com", "password": "password123"},
        )
    assert resp.status_code == 409
    assert resp.get_json()["status"] == "error"
