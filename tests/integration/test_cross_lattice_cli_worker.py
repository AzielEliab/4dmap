"""Cross-lattice, CLI, remote-write default OFF, SSRF, identity."""

from __future__ import annotations

import json

import pytest

from fourdmap.card import CardError, make_card
from fourdmap.cli import main
from fourdmap.cross_lattice import (
    GOLDEN_CROSS_H,
    cite_legacy_card,
    cite_runtime,
    export_bundle,
    fraggate_sync_preview,
    golden_cross_point,
    import_bundle,
    verify_cross_chain,
)
from fourdmap.history.admission import refuse_ssrf
from fourdmap.ops import dispatch
from fourdmap.receipt import GOLDEN_RECEIPT_H


def test_cross_lattice_append_verify_export_import() -> None:
    g = golden_cross_point()
    assert g["h"] == GOLDEN_CROSS_H
    card = make_card(id="c1", t="2026-09-10T00:00:00Z", src="synthetic", note="n")
    before = card["h"]
    p1 = cite_legacy_card(card, recorded_at="2026-12-23T00:00:00Z", seq="2", prev_cross=g["h"])
    p2 = cite_runtime(
        runtime_primary="a" * 64,
        runtime_secondary="b" * 64,
        recorded_at="2026-12-23T00:00:01Z",
        seq="3",
        prev_cross=p1["h"],
    )
    chain = verify_cross_chain([g, p1, p2])
    assert chain["n"] == 3
    bundle = export_bundle([g, p1, p2])
    imported = import_bundle(bundle)
    assert [p["h"] for p in imported] == [g["h"], p1["h"], p2["h"]]
    jsonl = export_bundle([g], fmt="jsonl")
    assert import_bundle(jsonl)[0]["h"] == g["h"]
    assert card["h"] == before


def test_fraggate_sync_remote_writes_off_by_default() -> None:
    preview = fraggate_sync_preview([golden_cross_point()])
    assert preview["remote_write"] is False
    assert preview["dry_run"] is True
    still = fraggate_sync_preview([golden_cross_point()], authorized=True, confirm=False, dry_run=False)
    assert still["remote_write"] is False
    allowed = fraggate_sync_preview([golden_cross_point()], authorized=True, confirm=True, dry_run=False)
    assert allowed["remote_write"] is True


def test_hosted_write_refused_without_auth(monkeypatch) -> None:
    monkeypatch.setenv("FOURDMAP_HOSTED", "1")
    with pytest.raises(CardError) as err:
        dispatch("history_source_stage", {"text": "x", "selector": "s", "rights_status": "approved"})
    assert err.value.code == "REMOTE_WRITE_OFF"
    listed = dispatch("mesh_layer_list", {})
    assert listed["n"] == 128


def test_cli_history_mesh_cross_lattice(capsys) -> None:
    assert main(["mesh", "layers", "--json"]) == 0
    layers = json.loads(capsys.readouterr().out)
    assert layers["n"] == 128
    assert main(["cross-lattice", "golden", "--json"]) == 0
    golden = json.loads(capsys.readouterr().out)
    assert golden["h"] == GOLDEN_CROSS_H
    assert main(["history", "stage", "--json", "--text", "cli-source", "--selector", "row"]) == 0
    staged = json.loads(capsys.readouterr().out)
    assert staged["ok"] is True
    assert main(["audit", "--engine", "HA-13", "--payload", '{"action":"D10"}', "--json"]) == 0
    depth = json.loads(capsys.readouterr().out)
    assert depth["finding"]["d1"] == "1.00"


def test_s03_ssrf_blocked() -> None:
    with pytest.raises(CardError) as err:
        refuse_ssrf("http://127.0.0.1/secret")
    assert err.value.code == "SSRF_REFUSE"
    with pytest.raises(CardError):
        dispatch("history_source_stage", {"text": "x", "uri": "http://localhost/x", "selector": "s", "rights_status": "approved"})


def test_s04_identity_refuse_on_stage() -> None:
    with pytest.raises(CardError) as err:
        dispatch("history_source_stage", {"text": "lived in Example County", "selector": "s", "rights_status": "approved"})
    assert err.value.code == "IDENTITY_LEAK"


def test_receipt_golden_dispatch() -> None:
    out = dispatch("receipt_golden", {})
    assert out["h"] == GOLDEN_RECEIPT_H


def test_promote_b_to_a_refused() -> None:
    from fourdmap.history.engine import HistoryEngine

    eng = HistoryEngine()
    with pytest.raises(CardError):
        eng.derived({"promote_to_a": True, "value": 1}, plane="B")
