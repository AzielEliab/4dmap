"""Shared fixtures. History SQLite is isolated per test."""

from __future__ import annotations

import os

import pytest

from fourdmap.ext_ops import reset_engine
from fourdmap.pattern_mesh.jobs import reset_runtime


@pytest.fixture(autouse=True)
def _isolate_history(tmp_path, monkeypatch):
    db = tmp_path / "history.sqlite"
    monkeypatch.setenv("FOURDMAP_HISTORY_DB", str(db))
    monkeypatch.setenv("FOURDMAP_CHECKPOINT_KEY", "fixture-checkpoint-key")
    monkeypatch.delenv("FOURDMAP_HOSTED", raising=False)
    reset_engine()
    reset_runtime()
    yield
    reset_engine()
    reset_runtime()
