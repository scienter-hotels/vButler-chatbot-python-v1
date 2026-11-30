"""
Unit tests for sessions/session_store.py
Run: pytest tests/test_session_store.py -v
"""

import pytest
from sessions.session_store import Session, SessionStore

TODAY = "2026-10-28"
TOMORROW = "2026-10-29"


@pytest.fixture
def store():
    """Fresh in-memory store for each test."""
    return SessionStore(":memory:")


# ── load: new session ─────────────────────────────────────────────────────────

class TestLoad:
    def test_unknown_session_returns_new_session(self, store):
        s = store.load("client-a", "session-00000001", TODAY)
        assert s.is_new is True
        assert s.messages_today == 0
        assert s.bookings == 0
        assert s.conversation_history == []

    def test_new_session_has_correct_client_and_id(self, store):
        s = store.load("client-a", "session-00000001", TODAY)
        assert s.client == "client-a"
        assert s.session_id == "session-00000001"


# ── save and load round-trip ──────────────────────────────────────────────────

class TestSaveLoad:
    def test_basic_round_trip(self, store):
        s = store.load("c", "sess-00000001", TODAY)
        s.messages_today = 5
        s.bookings = 1
        s.conversation_history = [{"role": "user", "content": "Hello"}]
        store.save(s)

        loaded = store.load("c", "sess-00000001", TODAY)
        assert loaded.messages_today == 5
        assert loaded.bookings == 1
        assert loaded.conversation_history == [{"role": "user", "content": "Hello"}]
        assert loaded.is_new is False

    def test_pending_tool_round_trip(self, store):
        s = store.load("c", "sess-00000002", TODAY)
        s.pending_tool = "submit_room_request"
        s.pending_args = '{"userMessage": "Extra towels"}'
        store.save(s)

        loaded = store.load("c", "sess-00000002", TODAY)
        assert loaded.pending_tool == "submit_room_request"
        assert loaded.pending_args == '{"userMessage": "Extra towels"}'

    def test_clearing_pending_tool(self, store):
        s = store.load("c", "sess-00000003", TODAY)
        s.pending_tool = "submit_laundry_request"
        store.save(s)

        s2 = store.load("c", "sess-00000003", TODAY)
        s2.pending_tool = None
        s2.pending_args = None
        store.save(s2)

        loaded = store.load("c", "sess-00000003", TODAY)
        assert loaded.pending_tool is None

    def test_last_summary_round_trip(self, store):
        s = store.load("c", "sess-00000004", TODAY)
        s.last_summary = "Requesting extra towels for your room."
        store.save(s)

        loaded = store.load("c", "sess-00000004", TODAY)
        assert loaded.last_summary == "Requesting extra towels for your room."

    def test_different_clients_do_not_share_sessions(self, store):
        s1 = store.load("client-a", "sess-00000001", TODAY)
        s1.messages_today = 10
        store.save(s1)

        # Same session_id, different client — should be a fresh session
        s2 = store.load("client-b", "sess-00000001", TODAY)
        assert s2.messages_today == 0
        assert s2.is_new is True


# ── daily reset ───────────────────────────────────────────────────────────────

class TestDailyReset:
    def test_messages_today_resets_when_day_changes(self, store):
        s = store.load("c", "sess-reset-001", TODAY)
        s.messages_today = 30
        store.save(s)

        # Load with a different day (simulates next-day access)
        loaded = store.load("c", "sess-reset-001", TOMORROW)
        assert loaded.messages_today == 0
        assert loaded.day == TOMORROW

    def test_bookings_do_not_reset_when_day_changes(self, store):
        s = store.load("c", "sess-reset-002", TODAY)
        s.bookings = 2
        store.save(s)

        loaded = store.load("c", "sess-reset-002", TOMORROW)
        assert loaded.bookings == 2  # booking limit is per-session, not per-day


# ── history trimming ──────────────────────────────────────────────────────────

class TestHistoryTrimming:
    def test_history_is_trimmed_to_max(self, store):
        s = store.load("c", "sess-trim-001", TODAY)
        # Generate 30 turns — more than MAX_HISTORY (20)
        s.conversation_history = [
            {"role": "user", "content": f"msg {i}"} for i in range(30)
        ]
        store.save(s)

        loaded = store.load("c", "sess-trim-001", TODAY)
        assert len(loaded.conversation_history) == SessionStore.MAX_HISTORY

    def test_latest_turns_are_kept(self, store):
        s = store.load("c", "sess-trim-002", TODAY)
        s.conversation_history = [
            {"role": "user", "content": f"msg {i}"} for i in range(25)
        ]
        store.save(s)

        loaded = store.load("c", "sess-trim-002", TODAY)
        # The last 20 items are kept (msg 5 through msg 24)
        assert loaded.conversation_history[0]["content"] == "msg 5"
        assert loaded.conversation_history[-1]["content"] == "msg 24"


# ── upsert behaviour ──────────────────────────────────────────────────────────

class TestUpsert:
    def test_save_twice_overwrites_not_duplicates(self, store):
        s = store.load("c", "sess-upsert-001", TODAY)
        s.messages_today = 1
        store.save(s)

        s.messages_today = 2
        store.save(s)

        loaded = store.load("c", "sess-upsert-001", TODAY)
        assert loaded.messages_today == 2
