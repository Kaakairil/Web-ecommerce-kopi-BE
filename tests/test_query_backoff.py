"""Exponential backoff on transient query failures."""
from unittest.mock import MagicMock

from app.supabase_client import QueryHelper


def test_read_query_retries_then_succeeds(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    query = MagicMock(spec=["execute"])  # read-shaped: no insert/update attr
    query.execute.side_effect = [ConnectionError("transient"), MagicMock(data=[{"id": 1}])]
    result = QueryHelper.execute_query(query)
    assert result == [{"id": 1}]
    assert query.execute.call_count == 2


def test_read_query_raises_after_retries_exhausted(monkeypatch):
    sleeps = []
    monkeypatch.setattr("time.sleep", lambda s: sleeps.append(s))
    query = MagicMock(spec=["execute"])
    query.execute.side_effect = ConnectionError("down")
    try:
        QueryHelper.execute_query(query)
        raise AssertionError("should raise")
    except ConnectionError:
        pass
    assert query.execute.call_count == 3
    # exponential: 0.5, then 1.0 (plus jitter)
    assert sleeps[0] >= 0.5 and sleeps[1] >= 1.0


def test_write_shaped_query_never_retried():
    query = MagicMock(spec=["execute", "insert"])
    query.execute.side_effect = ConnectionError("down")
    try:
        QueryHelper.execute_query(query)
        raise AssertionError("should raise")
    except Exception as exc:
        assert "Query error" in str(exc)
    assert query.execute.call_count == 1
