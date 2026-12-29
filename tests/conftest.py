"""Shared fixtures. History SQLite is isolated per test."""

from __future__ import annotations

import os

import pytest

from fourdmap.ext_ops import reset_engine
from fourdmap.pattern_mesh.jobs import reset_runtime


@pytest.fixture(autouse=True)
def _isolate_history(tmp_path, monkeypatch):
    db = tmp_path / "history.sqlite"
    news_db = tmp_path / "aznews.sqlite"
    monkeypatch.setenv("FOURDMAP_HISTORY_DB", str(db))
    monkeypatch.setenv("FOURDMAP_AZNEWS_DB", str(news_db))
    monkeypatch.setenv("FOURDMAP_CHECKPOINT_KEY", "fixture-checkpoint-key")
    monkeypatch.delenv("FOURDMAP_HOSTED", raising=False)
    monkeypatch.delenv("FOURDMAP_AZNEWS_NETWORK", raising=False)
    reset_engine()
    reset_runtime()
    from fourdmap.aznews_daily import reset_aznews_daily_store

    reset_aznews_daily_store()
    yield
    reset_aznews_daily_store()
    reset_engine()
    reset_runtime()
