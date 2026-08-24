"""Editor gate for the write-capable pages.

The deployed app is public and unauthenticated: dealscout-mw.streamlit.app is a
short, guessable URL, and Universe / Import / Trades / Accounts / Events all
write to the live Turso database. Read access is deliberate (see the shared
viewer note) — write access by anyone who finds the URL is not.

Design notes:

- Read stays open. This module gates *controls*, not pages. Accounts is the
  positions-and-P&L view that the shared viewer is meant to see, so its tables
  and charts render for everyone and only "Create account" / "Deactivate"
  are withheld. Pages that are nothing but writes (Universe, Import, Trades)
  gate wholesale via require_editor().

- Auth state lives in st.session_state, which is per-browser-session. It must
  NOT go in st.cache_resource or st.cache_data: those are process-wide and
  shared across concurrent viewers (see app_pages/shared.py), so unlocking in
  one browser would unlock every other viewer's session at the same time.

- Fail-open when EDITOR_PASSWORD is unset, so local dev and pytest keep working
  with no configuration. That is a deliberate trade: an unset secret on Cloud
  means no protection, which is exactly the state we are fixing. unlock_widget()
  therefore renders a loud warning whenever the app is running unprotected, so
  a missing secret is visible rather than silent.

- Comparison uses hmac.compare_digest rather than ==, so a wrong guess takes
  the same time regardless of how many leading characters were correct.
"""
from __future__ import annotations

import hmac
import os

import streamlit as st

_SESSION_KEY = "_dealscout_is_editor"
_PASSWORD_ENV = "EDITOR_PASSWORD"


def _configured_password() -> str | None:
    """The configured editor password, or None when the app is unprotected."""
    pw = os.environ.get(_PASSWORD_ENV, "").strip()
    return pw or None


def is_protected() -> bool:
    """True when an EDITOR_PASSWORD is configured."""
    return _configured_password() is not None


def is_editor() -> bool:
    """True when this session may write. Always True on an unprotected app."""
    if not is_protected():
        return True
    return bool(st.session_state.get(_SESSION_KEY, False))


def _attempt_unlock(entered: str) -> bool:
    expected = _configured_password()
    if expected is None:
        return True
    ok = hmac.compare_digest(entered.strip(), expected)
    st.session_state[_SESSION_KEY] = ok
    return ok


def unlock_widget() -> None:
    """Sidebar unlock form. Call once per rerun from the app shell."""
    if not is_protected():
        st.sidebar.warning(
            "Unprotected — anyone with this URL can edit your data. "
            "Set an `EDITOR_PASSWORD` secret to lock the write pages.",
            icon="⚠️",
        )
        return

    if is_editor():
        st.sidebar.caption("🔓 Editing enabled")
        if st.sidebar.button("Lock editing"):
            st.session_state[_SESSION_KEY] = False
            st.rerun()
        return

    with st.sidebar.expander("🔒 Unlock editing"):
        with st.form("editor_unlock", clear_on_submit=True):
            entered = st.text_input("Editor password", type="password")
            if st.form_submit_button("Unlock"):
                if _attempt_unlock(entered):
                    st.rerun()
                else:
                    st.error("Incorrect password.")


def require_editor(what: str = "This page") -> bool:
    """Guard a wholly write-oriented page. Returns False if the caller should stop.

    Renders an explanation in place of the page body, so a locked page reads as
    intentionally read-only rather than broken.
    """
    if is_editor():
        return True
    st.info(
        f"🔒 {what} is read-only. Unlock editing in the sidebar to make changes.\n\n"
        "The signal pages — Dashboard, Catalysts, Options Pulse, Power Gauge, "
        "IPO Tracker, Accounts and Performance — are open to everyone."
    )
    return False
