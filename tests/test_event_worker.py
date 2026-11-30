"""Event outbox worker: deliver pending events, backoff, dead-letter."""
from unittest.mock import MagicMock

from app.services.event_worker import deliver_pending_events, fetch_pending


def make_db(pending, mark_calls=None):
    """Fake supabase-ish db that persists update() into the fetched rows."""
    rows = {e["id"]: dict(e) for e in pending}
    db = MagicMock()
    db._rows = rows

    def update(fields):
        # capture the update target; applied on .execute()
        db._pending_update = dict(fields)
        upd = MagicMock()
        upd.eq.return_value.execute.return_value = None
        return upd

    def table(name):
        t = MagicMock()
        t.update.side_effect = None
        # wire update chains: .update(f).eq(id, x).execute()
        def update_side(fields):
            holder = {}

            def eq(col, val):
                def do_execute():
                    rows[val].update(fields)
                holder["execute"] = do_execute
                eqm = MagicMock()
                eqm.execute.side_effect = do_execute
                return eqm
            m = MagicMock()
            m.eq.side_effect = eq
            return m

        t.update.side_effect = update_side
        def due_events(now):
            due = [
                event for event in rows.values()
                if event.get("next_attempt_at", "") <= now
            ]
            result = MagicMock()
            result.data = due
            return result

        class Query:
            def __init__(self):
                self.cutoff = None

            def eq(self, column, value):
                return self

            def lte(self, column, value):
                self.cutoff = value
                return self

            def execute(self):
                return due_events(self.cutoff)

        t.select.return_value = Query()

        return t

    db.table.side_effect = table
    return db


def make_event(id=1, payload='{"x":1}', attempts=0):
    return {"id": id, "event_type": "order.created", "payload": payload,
            "attempts": attempts, "status": "pending",
            "next_attempt_at": "2027-01-15T08:00:00Z"}


def test_delivers_after_transient_failures(monkeypatch):
    import app.services.event_worker as worker

    clock = [1_800_000_000]
    monkeypatch.setattr(worker.time, "time", lambda: clock.__setitem__(0, clock[0] + 120) or clock[0])
    pending = [make_event(id=1)]
    db = make_db(pending)
    results = iter([Exception("boom"), Exception("boom"), Exception("boom"),
                    MagicMock(status_code=200)])
    posts = []

    def fake_post(url, json=None, headers=None, timeout=None):
        posts.append((url, json, headers))
        r = next(results)
        if isinstance(r, Exception):
            raise r
        return r

    stats = deliver_pending_events(db, fake_post, stop_event=None, max_attempts=5,
                                   max_cycles=4)
    assert stats["delivered"] == 1
    assert len(posts) == 4  # 3 failures + 1 success
    assert posts[0][2]["X-KoMa-Signature"]  # signed webhook


def test_non_success_http_response_retries_event(monkeypatch):
    import app.services.event_worker as worker

    clock = [1_800_000_000]
    monkeypatch.setattr(worker.time, "time", lambda: clock.__setitem__(0, clock[0] + 120) or clock[0])
    pending = [make_event(id=3)]
    db = make_db(pending)
    def fake_post(*args, **kwargs):
        response = MagicMock(status_code=500)
        response.raise_for_status.side_effect = RuntimeError("HTTP 500")
        return response

    stats = deliver_pending_events(db, fake_post, stop_event=None, max_attempts=5,
                                   max_cycles=1)
    assert stats["delivered"] == 0
    assert stats["failed"] == 1
    assert db._rows[3]["attempts"] == 1


def test_five_failures_marks_dead(monkeypatch):
    import app.services.event_worker as worker

    clock = [1_800_000_000]
    monkeypatch.setattr(worker.time, "time", lambda: clock.__setitem__(0, clock[0] + 120) or clock[0])
    pending = [make_event(id=2, attempts=0)]
    db = make_db(pending)

    def always_fail(url, **kw):
        raise Exception("down")

    # worker records one attempt per cycle; event starts at 0 attempts
    stats = deliver_pending_events(db, always_fail, stop_event=None, max_attempts=5,
                                   max_cycles=5)
    assert stats["dead"] == 1
    assert stats["delivered"] == 0


def test_no_pending_events_no_posts():
    db = make_db([])
    posts = MagicMock()
    stats = deliver_pending_events(db, posts, stop_event=None, max_attempts=5,
                                   max_cycles=1)
    assert stats["delivered"] == 0
    posts.assert_not_called()


def test_fetch_pending_filters_out_events_before_retry_time():
    db = MagicMock()
    table = db.table.return_value
    due_query = table.select.return_value.eq.return_value.lte.return_value
    due_query.execute.return_value.data = []

    fetch_pending(db, now="2026-11-30T12:00:00Z")

    table.select.return_value.eq.return_value.lte.assert_called_once_with(
        "next_attempt_at", "2026-11-30T12:00:00Z"
    )


def test_worker_does_not_retry_event_before_backoff_expires(monkeypatch):
    import app.services.event_worker as worker

    clock = [1_800_000_000]
    monkeypatch.setattr(worker.time, "time", lambda: clock.__setitem__(0, clock[0] + 5) or clock[0])
    pending = [make_event(id=4)]
    db = make_db(pending)
    posts = MagicMock(side_effect=RuntimeError("down"))

    stats = deliver_pending_events(db, posts, stop_event=None, max_attempts=5,
                                   max_cycles=3)

    assert stats["failed"] == 1
    assert posts.call_count == 1
    assert db._rows[4]["attempts"] == 1
