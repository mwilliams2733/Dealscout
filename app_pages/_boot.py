"""Mirror Streamlit Cloud's st.secrets into os.environ at startup.

The catalysts/, alerts/, and portfolio modules read configuration via
os.environ.get(...) so they work identically under cron, pytest, and Windows
Task Scheduler. On Streamlit Community Cloud there is no .env file — secrets
live in st.secrets — so we copy them across once before those modules are
imported.

Locally st.secrets is empty and this is a no-op; app.py calls load_dotenv()
immediately before this to populate os.environ from .env.

CAUTION: the setdefault below does NOT make .env win when both are present.
Streamlit's own secrets loader injects every top-level key into os.environ,
overwriting existing values, the first time st.secrets is touched -- which
happens on the line below, before setdefault ever runs. Verified 2026-08-25:
with TURSO_DATABASE_URL="" exported, merely reading st.secrets replaced it
with the secrets.toml value. So a local .streamlit/secrets.toml silently
points local dev at whatever it contains, which for Turso means importing
libsql -- a module with no Windows wheel. Keep secrets.toml off dev machines;
use .env.
"""
from __future__ import annotations

import os

import streamlit as st


def hydrate_env_from_secrets() -> None:
    try:
        items = list(st.secrets.items())
    except (FileNotFoundError, st.errors.StreamlitSecretNotFoundError):
        return  # local dev: no secrets.toml, .env already loaded

    for key, value in items:
        if isinstance(value, (str, int, float, bool)):
            os.environ.setdefault(key, str(value))
