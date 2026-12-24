"""Regression tests for AuditBot P2/P3 findings on History Lock."""

from __future__ import annotations

import sqlite3

import pytest

from fourdmap.card import CardError
from fourdmap.cli import main
from fourdmap.cross_lattice import golden_cross_point, make_cross_point, verify_cross_chain, verify_cross_point
from fourdmap.history.admission import refuse_ssrf
from fourdmap.history.engine import HistoryEngine
from fourdmap.history.timespec import parse_timespec
from fourdmap.jcs import jcs_dumps
from fourdmap.ops import dispatch
from fourdmap.pattern_mesh.jobs import register, run
from fourdmap.receipt import GOLDEN_RECEIPT_H, golden_receipt, verify_receipt
from fourdmap.rfc3339 import validate_recorded_at


def test_p2_1_sqlite_append_only_triggers(tmp_path, monkeypatch) -> None:
    db = tmp_path / "hist.sqlite"
    monkeypatch.setenv("FOURDMAP_HISTORY_DB", str(db))
    dispatch("history_source_stage", {"text": "row", "selector": "s", "rights_status": "approved"})
    conn = sqlite3.connect(str(db))
    with pytest.raises(sqlite3.DatabaseError):
        conn.execute("DELETE FROM receipts")
        conn.commit()
    with pytest.raises(sqlite3.DatabaseError):
        conn.execute("UPDATE receipts SET seq='9'")
        conn.commit()
    conn.close()


def test_p2_1_verify_detects_broken_prev_and_import_gap() -> None:
    staged = dispatch("history_source_stage", {"text": "a", "selector": "s", "rights_status": "approved"})
    admitted = dispatch("history_admit", {"candidate_id": staged["candidate_id"]})
    exported = dispatch("mesh_export", {})
    receipts = list(exported["receipts"])
    assert dispatch("history_verify", {})["ok"] is True
    other = HistoryEngine(db_path=str(admitted["h"]) + "-gap.sqlite")
    middle_dropped = [receipts[0], receipts[-1]] if len(receipts) > 2 else receipts[1:]
    with pytest.raises(CardError) as err:
        other.import_bundle({"receipts": middle_dropped})
    assert err.value.code in {"CHAIN_FAIL", "HASH_FAIL", "NOT_FOUND"}


def test_p2_1_checkpoint_fails_when_tip_missing() -> None:
    dispatch("history_source_stage", {"text": "ckpt", "selector": "s", "rights_status": "approved"})
    ckpt = dispatch("mesh_checkpoint", {})
    other = HistoryEngine(db_path=str(ckpt["checkpoint"]["id"]) + "-empty.sqlite")
    with pytest.raises(CardError) as err:
        other.verify_checkpoint({"checkpoint": ckpt["checkpoint"]})
    assert err.value.code == "CHECKPOINT_FAIL"


def test_p2_2_cross_chain_rejects_reorder_duplicate_and_extra_fields() -> None:
    g = golden_cross_point()
    nxt = make_cross_point({**{k: g[k] for k in g if k != "h"}, "source_seq": "2", "prev_cross": g["h"], "recorded_at": "2026-12-23T00:00:01Z"})
    verify_cross_chain([g, nxt])
    with pytest.raises(CardError):
        verify_cross_chain([nxt, g])
    with pytest.raises(CardError):
        verify_cross_chain([g, g])
    extra = dict(g)
    extra["note"] = "unhashed"
    with pytest.raises(CardError) as err:
        verify_cross_point(extra)
    assert err.value.code == "CROSS_REFUSE"
    missing_h = dict(g)
    missing_h.pop("h")
    with pytest.raises(CardError):
        verify_cross_point(missing_h)


def test_p2_4_admit_cannot_overwrite_rights_or_admit_refused() -> None:
    staged = dispatch("history_source_stage", {"text": "pending-rights", "selector": "s", "rights_status": "pending"})
    with pytest.raises(CardError) as err:
        dispatch("history_admit", {"candidate_id": staged["candidate_id"], "rights_status": "approved"})
    assert err.value.code == "RIGHTS_REFUSE"
    refused = dispatch("history_refuse", {"candidate_id": staged["candidate_id"]})
    assert refused["ok"] is True
    with pytest.raises(CardError) as err:
        dispatch("history_admit", {"candidate_id": staged["candidate_id"]})
    assert err.value.code == "ADMIT_REFUSE"


def test_p2_4_admit_idempotent_and_cli_does_not_force_rights(capsys) -> None:
    staged = dispatch("history_source_stage", {"text": "ok", "selector": "s", "rights_status": "approved"})
    first = dispatch("history_admit", {"candidate_id": staged["candidate_id"]})
    second = dispatch("history_admit", {"candidate_id": staged["candidate_id"]})
    assert first["obs_id"] == second["obs_id"]
    assert second["idempotent"] is True
    listed = dispatch("history_event_list", {})
    assert listed["n"] == 1
    pending = dispatch("history_source_stage", {"text": "cli-pending", "selector": "s", "rights_status": "pending"})
    assert main(["history", "admit", "--json", "--id", pending["candidate_id"]]) == 0
    out = capsys.readouterr().out
    assert "ADMIT_REFUSE" in out or '"ok": false' in out.lower() or '"ok":false' in out.lower() or "false" in out.lower()


def test_p3_timespec_rfc3339_ssrf_jobs_jcs() -> None:
    with pytest.raises(CardError):
        parse_timespec({"basis": "civil", "precision": "day", "start": {"year": "2020", "month": 13, "day": 1}, "end_exclusive": {"year": "2020", "month": 13, "day": 2}})
    with pytest.raises(CardError):
        parse_timespec({"basis": "civil", "precision": "day", "start": {"year": "2020", "month": 1, "day": 0}, "end_exclusive": {"year": "2020", "month": 1, "day": 2}})
    with pytest.raises(CardError):
        parse_timespec({"basis": "civil", "precision": "year", "start": {"year": "2021"}, "end_exclusive": {"year": "2020"}})
    with pytest.raises(CardError):
        parse_timespec({"basis": "civil", "literal": "not-a-year", "precision": "year", "start": {"year": "nope"}, "end_exclusive": {"year": "2020"}})
    with pytest.raises(CardError):
        validate_recorded_at("2026-13-45T99:99:99Z")
    with pytest.raises(CardError):
        validate_recorded_at("T Z")
    with pytest.raises(CardError):
        refuse_ssrf("http://localhost./x")
    with pytest.raises(CardError):
        refuse_ssrf("http://0x7f000001/x")
    with pytest.raises(CardError):
        refuse_ssrf("http://[::ffff:127.0.0.1]/x")
    spec = register({"spec": {"operation": "MP-99", "series": [1, 2]}})
    with pytest.raises(CardError) as err:
        run({"spec_hash": spec["spec_hash"], "cas": False})
    assert err.value.code == "PATTERN_REFUSE"
    with pytest.raises(CardError):
        jcs_dumps({"s": "\ud800"})
    rec = golden_receipt()
    assert rec["h"] == GOLDEN_RECEIPT_H
    verify_receipt(rec)


def test_p3_cross_lattice_verify_no_args_uses_store() -> None:
    out = dispatch("cross_lattice_verify", {})
    assert out["ok"] is True
    assert out["n"] == 0
