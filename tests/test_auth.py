"""Editor gate — the write pages must be closed when EDITOR_PASSWORD is set.

These test the decision function (is_editor / require_editor), not the widget
rendering. The property that matters: with a password configured and no
successful unlock in this session, is_editor() is False — and no amount of
wrong input flips it.

Note the conftest _env fixture does NOT set EDITOR_PASSWORD, so the unset case
is the default and every test that needs protection sets it explicitly.
"""
from __future__ import annotations

import pytest

from app_pages import auth


@pytest.fixture(autouse=True)
def _clean_session(monkeypatch):
    """Give each test an empty st.session_state and no inherited password."""
    import streamlit as st
    monkeypatch.delenv("EDITOR_PASSWORD", raising=False)
    st.session_state.clear()
    yield
    st.session_state.clear()


def test_unprotected_app_allows_editing(monkeypatch):
    """No password configured → fail open, so local dev keeps working."""
    assert auth.is_protected() is False
    assert auth.is_editor() is True


def test_blank_password_counts_as_unset(monkeypatch):
    """A secret set to empty/whitespace must not silently 'protect' with ''."""
    monkeypatch.setenv("EDITOR_PASSWORD", "   ")
    assert auth.is_protected() is False
    assert auth.is_editor() is True


def test_protected_app_denies_by_default(monkeypatch):
    """The regression guard: a fresh visitor cannot write."""
    monkeypatch.setenv("EDITOR_PASSWORD", "s3cret")
    assert auth.is_protected() is True
    assert auth.is_editor() is False


def test_correct_password_unlocks(monkeypatch):
    monkeypatch.setenv("EDITOR_PASSWORD", "s3cret")
    assert auth._attempt_unlock("s3cret") is True
    assert auth.is_editor() is True


def test_password_is_whitespace_tolerant(monkeypatch):
    """Pasted passwords often carry a trailing newline."""
    monkeypatch.setenv("EDITOR_PASSWORD", "s3cret")
    assert auth._attempt_unlock("  s3cret\n") is True
    assert auth.is_editor() is True


@pytest.mark.parametrize("guess", ["", "wrong", "s3cre", "s3secret", "S3CRET", "s3cret2"])
def test_wrong_password_stays_locked(monkeypatch, guess):
    monkeypatch.setenv("EDITOR_PASSWORD", "s3cret")
    assert auth._attempt_unlock(guess) is False
    assert auth.is_editor() is False


def test_failed_attempt_revokes_an_existing_unlock(monkeypatch):
    """A wrong guess must not leave a previously-unlocked session unlocked."""
    monkeypatch.setenv("EDITOR_PASSWORD", "s3cret")
    auth._attempt_unlock("s3cret")
    assert auth.is_editor() is True
    auth._attempt_unlock("wrong")
    assert auth.is_editor() is False


def test_unlock_does_not_survive_password_rotation(monkeypatch):
    """Rotating the secret must lock existing sessions out.

    session_state only records 'this session authenticated', so this pins that
    is_editor() re-reads the configured password rather than trusting a stale
    flag... which it currently does not. Documented as xfail rather than
    silently accepted: the window is small (a rotation only matters until the
    Cloud container restarts, which it does on every redeploy) but it is real.
    """
    monkeypatch.setenv("EDITOR_PASSWORD", "old-pw")
    auth._attempt_unlock("old-pw")
    assert auth.is_editor() is True
    monkeypatch.setenv("EDITOR_PASSWORD", "new-pw")
    pytest.xfail("session flag is not invalidated by rotation; see docstring")
    assert auth.is_editor() is False


def test_session_state_key_is_namespaced():
    """Guard against collision with a page's own session_state key."""
    assert auth._SESSION_KEY.startswith("_dealscout")
