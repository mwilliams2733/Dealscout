"""Backend identification — the sidebar must report the DB actually in use.

Motivating incident (2026-08-23): the deployed app booted without TURSO_*
secrets, fell back to a local SQLite file, and seeded it from tickers.py. The
result looked like a healthy app -- 45 tickers, live prices -- while serving a
throwaway database. Nothing in the UI distinguished it from the real thing.

The rule these tests protect: backend identity is derived from the live
connection object, never from the TURSO_* env vars, because the two can
legitimately disagree.
"""
from __future__ import annotations

import sqlite3

import pytest

from catalysts import db as cdb


class _FakeReplica:
    """Stands in for a libsql embedded replica: has a callable .sync()."""

    def __init__(self):
        self.sync_calls = 0

    def sync(self):
        self.sync_calls += 1


class _FakeBrokenReplica(_FakeReplica):
    def sync(self):
        raise RuntimeError("network down")


def test_plain_sqlite_is_not_a_replica(tmp_db):
    assert cdb.is_replica(tmp_db) is False
    assert cdb.backend_label(tmp_db) == "local SQLite"


def test_libsql_connection_is_a_replica():
    conn = _FakeReplica()
    assert cdb.is_replica(conn) is True
    assert cdb.backend_label(conn) == "Turso"


def test_non_callable_sync_attribute_is_not_a_replica():
    """A stray `.sync` attribute must not be mistaken for the libsql method.

    Uses a stand-in rather than a real sqlite3.Connection, which rejects
    arbitrary attribute assignment.
    """
    class _HasSyncData:
        sync = "not callable"

    assert cdb.is_replica(_HasSyncData()) is False


def test_label_does_not_consult_env(tmp_db, monkeypatch):
    """The regression guard: env claiming Turso must not relabel a sqlite conn.

    This is the exact 2026-08-23 state -- secrets present in os.environ,
    cached connection still local. If backend_label ever starts reading env
    vars, it reports "Turso" here and the indicator becomes a liar.
    """
    monkeypatch.setenv("TURSO_DATABASE_URL", "libsql://example.turso.io")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "token")
    assert cdb.backend_label(tmp_db) == "local SQLite"


def test_stale_backend_detected_when_env_set_but_conn_local(tmp_db, monkeypatch):
    monkeypatch.setenv("TURSO_DATABASE_URL", "libsql://example.turso.io")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "token")
    assert cdb.backend_is_stale(tmp_db) is True


def test_not_stale_when_no_turso_configured(tmp_db, monkeypatch):
    """Plain local dev is a normal state, not a warning."""
    monkeypatch.setenv("TURSO_DATABASE_URL", "")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "")
    assert cdb.backend_is_stale(tmp_db) is False


def test_not_stale_when_connection_is_a_replica(monkeypatch):
    monkeypatch.setenv("TURSO_DATABASE_URL", "libsql://example.turso.io")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "token")
    assert cdb.backend_is_stale(_FakeReplica()) is False


@pytest.mark.parametrize("url,token", [("libsql://x", ""), ("", "tok"), ("", "")])
def test_partial_turso_config_is_not_stale(tmp_db, monkeypatch, url, token):
    """Half-configured Turso means connect() took the sqlite branch legitimately."""
    monkeypatch.setenv("TURSO_DATABASE_URL", url)
    monkeypatch.setenv("TURSO_AUTH_TOKEN", token)
    assert cdb.backend_is_stale(tmp_db) is False


def test_sync_uses_the_same_detection_as_the_label(tmp_db):
    """sync() and is_replica() must agree -- derive, don't duplicate."""
    assert cdb.sync(tmp_db) is False          # local: nothing to pull
    replica = _FakeReplica()
    assert cdb.sync(replica) is True
    assert replica.sync_calls == 1


def test_sync_failure_still_reports_replica():
    """A network error degrades to stale data; it must not relabel the backend."""
    broken = _FakeBrokenReplica()
    assert cdb.sync(broken) is False
    assert cdb.backend_label(broken) == "Turso"
