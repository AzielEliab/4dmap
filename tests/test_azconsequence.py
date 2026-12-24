"""AZConsequence pattern-chain ingest: fail-closed Plane C scenario links."""

from __future__ import annotations

import json
import math
from copy import deepcopy
from pathlib import Path

from fourdmap.azconsequence import (
    CROSS_DOMAIN,
    PATTERN_DOMAIN,
    SCHEMA,
    domain_hash,
    emit_cross_lattice,
    jcs_canonicalize,
    parse_json,
    pattern_hash,
    reset_azconsequence_chain,
    verify_cross_lattice,
    verify_pattern_chain,
)
from fourdmap.card import CardError, digest, make_card, verify_card
from fourdmap.cli import main
from fourdmap.ops import dispatch
from fourdmap.scope import GENESIS_PREV, LIVE_OPS

GOLDEN_GENESIS = {
    "schema": SCHEMA,
    "chain": "azconsequence",
    "link_kind": "scenario_link_only",
    "baseline_promotion": False,
    "personal": False,
    "public_info": True,
    "case_id": "synthetic-hvac-training",
    "receipt_hash": "11" * 32,
    "prev": GENESIS_PREV,
    "seq": "0",
    "recorded_at": "2026-12-23T00:00:00Z",
    "temporal_window": {"start": None, "end": None, "basis": None},
    "spatial_region": None,
    "top_scenarios": [
        {"id": "thermal", "label": "thermal", "posterior": 0.5629398, "feasible": True},
        {"id": "electrical", "label": "electrical", "posterior": 0.0750586, "feasible": True},
        {"id": "combined", "label": "combined", "posterior": 0.3502737, "feasible": True},
        {"id": "other", "label": "other", "posterior": 0.0117279, "feasible": True},
    ],
    "rank_unstable": True,
    "evidence_gaps": ["Family C unavailable"],
    "source_refs": [],
}

# Filled after the first canonical hash of GOLDEN_GENESIS. Domain: 4DM-PATTERN-AZCONSEQUENCE-V1.
GOLDEN_HASH = "10c98532100e0593c283953a8f8b957fcc018b40216f811fe4da9c774df92818"


def setup_function() -> None:
    reset_azconsequence_chain()


def teardown_function() -> None:
    reset_azconsequence_chain()


def _next(prev_entry: dict, **overrides) -> dict:
    row = deepcopy(GOLDEN_GENESIS)
    row["seq"] = str(int(prev_entry["seq"]) + 1)
    row["prev"] = prev_entry["h"]
    row["receipt_hash"] = "22" * 32
    row["recorded_at"] = "2026-12-23T00:01:00Z"
    row.update(overrides)
    return row


def _refuses(payload: dict, code: str | None = None) -> CardError:
    try:
        dispatch("azconsequence_ingest", payload)
        raise AssertionError("expected fail-closed refusal")
    except CardError as err:
        if code:
            assert err.code == code
        return err


def test_ops_are_listed() -> None:
    for op in (
        "azconsequence_status",
        "azconsequence_ingest",
        "azconsequence_verify",
        "azconsequence_export",
        "azconsequence_import",
        "azconsequence_cross",
    ):
        assert op in LIVE_OPS


def test_jcs_rfc8785_sample() -> None:
    parsed = parse_json(
        '{"numbers":[333333333.33333329,1E30,4.50,2e-3,1e-27],'
        '"string":"\\u20ac$\\u000F\\u000aA\'\\u0042\\u0022\\u005c\\\\\\"\\/",'
        '"literals":[null,true,false]}'
    )
    assert jcs_canonicalize(parsed) == (
        '{"literals":[null,true,false],'
        '"numbers":[333333333.3333333,1e+30,4.5,0.002,1e-27],'
        '"string":"€$\\u000f\\nA\'B\\"\\\\\\\\\\"/"}'
    )


def test_jcs_rejects_nan_inf_duplicates_and_unsupported() -> None:
    try:
        parse_json('{"a":1,"a":2}')
        raise AssertionError("duplicate keys accepted")
    except CardError as err:
        assert err.code == "AZC-DUP-KEY"
    try:
        parse_json('{"n":NaN}')
        raise AssertionError("NaN accepted")
    except CardError as err:
        assert err.code == "AZC-NAN"
    try:
        jcs_canonicalize({"n": math.inf})
        raise AssertionError("Infinity accepted")
    except CardError as err:
        assert err.code == "AZC-NAN"
    try:
        jcs_canonicalize({"n": {1, 2}})
        raise AssertionError("set accepted")
    except CardError as err:
        assert err.code == "AZC-JCS"


def test_golden_genesis_hash() -> None:
    digest_h = pattern_hash(GOLDEN_GENESIS)
    assert digest_h == GOLDEN_HASH
    assert len(digest_h) == 64
    core = dict(GOLDEN_GENESIS)
    assert domain_hash(PATTERN_DOMAIN, core) == digest_h


def test_valid_genesis_and_chained_ingest() -> None:
    first = dispatch("azconsequence_ingest", GOLDEN_GENESIS)
    assert first["ok"] is True
    assert first["seq"] == "0"
    assert first["prev"] == GENESIS_PREV
    assert first["h"] == GOLDEN_HASH
    assert first["plane"] == "C"
    assert first["baseline_promotion"] is False
    assert first["personal"] is False
    assert first["public_info"] is True
    assert first["public_write_endpoint"] is False
    assert first["runtime_cross_verify"] is False
    second = dispatch("azconsequence_ingest", _next(first["entry"]))
    assert second["ok"] is True
    assert second["seq"] == "1"
    assert second["prev"] == first["h"]
    verified = dispatch("azconsequence_verify", {})
    assert verified["ok"] is True
    assert verified["n"] == 2
    assert verified["hashes"] == [first["h"], second["h"]]


def test_chain_verification_and_export_import() -> None:
    first = dispatch("azconsequence_ingest", GOLDEN_GENESIS)
    dispatch("azconsequence_ingest", _next(first["entry"]))
    exported = dispatch("azconsequence_export", {})
    reset_azconsequence_chain()
    imported = dispatch("azconsequence_import", {"bundle": exported})
    assert imported["n"] == 2
    checked = verify_pattern_chain(imported["entries"])
    assert checked["verified"] == 2


def test_personal_true_and_missing_personal_refuse() -> None:
    bad = deepcopy(GOLDEN_GENESIS)
    bad["personal"] = True
    _refuses(bad, "AZC-BOOL")
    missing = deepcopy(GOLDEN_GENESIS)
    del missing["personal"]
    _refuses(missing)


def test_public_info_false_and_missing_refuse() -> None:
    bad = deepcopy(GOLDEN_GENESIS)
    bad["public_info"] = False
    _refuses(bad, "AZC-BOOL")
    missing = deepcopy(GOLDEN_GENESIS)
    del missing["public_info"]
    _refuses(missing)


def test_baseline_promotion_true_refuses() -> None:
    bad = deepcopy(GOLDEN_GENESIS)
    bad["baseline_promotion"] = True
    _refuses(bad)


def test_wrong_link_kind_refuses() -> None:
    bad = deepcopy(GOLDEN_GENESIS)
    bad["link_kind"] = "baseline"
    _refuses(bad, "AZC-LINK-KIND")


def test_fabricated_zero_coords_refuse() -> None:
    bad = deepcopy(GOLDEN_GENESIS)
    bad["spatial_region"] = {"lat": 0, "lon": 0}
    _refuses(bad, "AZC-SPATIAL")
    geo = deepcopy(GOLDEN_GENESIS)
    geo["spatial_region"] = {"type": "Point", "coordinates": [0, 0]}
    _refuses(geo, "AZC-SPATIAL")
    unknown = deepcopy(GOLDEN_GENESIS)
    unknown["spatial_region"] = None
    ok = dispatch("azconsequence_ingest", unknown)
    assert ok["ok"] is True
    assert ok["entry"]["spatial_region"] is None


def test_nan_inf_values_refuse() -> None:
    bad = deepcopy(GOLDEN_GENESIS)
    bad["top_scenarios"][0]["posterior"] = math.nan
    _refuses(bad, "AZC-NAN")
    inf = deepcopy(GOLDEN_GENESIS)
    inf["top_scenarios"][0]["posterior"] = math.inf
    _refuses(inf, "AZC-NAN")


def test_broken_prev_and_seq_refuse() -> None:
    first = dispatch("azconsequence_ingest", GOLDEN_GENESIS)
    broken_prev = _next(first["entry"])
    broken_prev["prev"] = "ab" * 32
    _refuses(broken_prev, "AZC-PREV")
    broken_seq = _next(first["entry"])
    broken_seq["seq"] = "9"
    _refuses(broken_seq, "AZC-SEQ")
    genesis_seq = deepcopy(GOLDEN_GENESIS)
    reset_azconsequence_chain()
    genesis_seq["seq"] = "1"
    _refuses(genesis_seq, "AZC-SEQ")


def test_legacy_card_invariance() -> None:
    card = make_card(id="keep-card", t="2026-09-10T00:00:00Z", src="synthetic", note="legacy pin")
    before = json.dumps(card, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    before_h = card["h"]
    before_id = card["id"]
    cards = [card]
    dispatch("azconsequence_ingest", GOLDEN_GENESIS, cards)
    assert cards[0]["id"] == before_id
    assert cards[0]["h"] == before_h
    assert digest(cards[0]) == before_h
    verify_card(cards[0])
    after = json.dumps(cards[0], sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    assert after == before


def test_cross_lattice_point_verification() -> None:
    first = dispatch("azconsequence_ingest", GOLDEN_GENESIS)
    card = make_card(t="2026-09-10T00:00:00Z", src="synthetic", note="tip")
    point = emit_cross_lattice(first["entry"], lattice_tip=card["h"])
    assert point["h"] == domain_hash(
        CROSS_DOMAIN,
        {key: point[key] for key in point if key not in {"h", "author"}},
    )
    checked = verify_cross_lattice(point)
    assert checked["ok"] is True
    via_op = dispatch("azconsequence_cross", {"entry": first["entry"], "lattice_tip": card["h"]})
    assert via_op["point"]["h"] == point["h"]
    broken = dict(point)
    broken["h"] = "00" * 32
    try:
        verify_cross_lattice(broken)
        raise AssertionError("broken cross-lattice hash accepted")
    except CardError as err:
        assert err.code == "HASH_FAIL"


def test_source_refs_stay_plane_c() -> None:
    row = deepcopy(GOLDEN_GENESIS)
    row["source_refs"] = ["aa" * 32]
    stored = dispatch("azconsequence_ingest", row)
    assert stored["entry"]["source_refs"] == ["aa" * 32]
    assert stored["source_refs_plane"] == "C"
    assert stored["promoted_to_plane_a"] is False


def test_non_bool_flags_refuse() -> None:
    for key, value in (("personal", 0), ("public_info", 1), ("baseline_promotion", "false")):
        bad = deepcopy(GOLDEN_GENESIS)
        bad[key] = value
        _refuses(bad, "AZC-BOOL")


def test_cli_ingest_export_import(tmp_path: Path, monkeypatch, capsys) -> None:
    chain_file = tmp_path / "azc-chain.json"
    lattice = tmp_path / "lattice.json"
    monkeypatch.setenv("FOURDMAP_AZCONSEQUENCE", str(chain_file))
    monkeypatch.setenv("FOURDMAP_LATTICE", str(lattice))
    envelope = tmp_path / "envelope.json"
    envelope.write_text(json.dumps(GOLDEN_GENESIS), encoding="utf-8")
    assert main(["azconsequence-ingest", "--json", "--envelope", str(envelope)]) == 0
    ingested = json.loads(capsys.readouterr().out)
    assert ingested["h"] == GOLDEN_HASH
    assert chain_file.is_file()
    assert not lattice.exists()
    exported = tmp_path / "export.json"
    assert main(["azconsequence-export", "--json", "-o", str(exported)]) == 0
    reset_azconsequence_chain()
    chain_file.unlink()
    assert main(["azconsequence-import", "--json", "--bundle", str(exported)]) == 0
    imported = json.loads(capsys.readouterr().out)
    assert imported["n"] == 1
    assert imported["tip"] == GOLDEN_HASH


def _write_envelope(path: Path, row: dict) -> Path:
    path.write_text(json.dumps(row), encoding="utf-8")
    return path


def _cli_env(tmp_path: Path, monkeypatch) -> tuple[Path, Path]:
    chain_file = tmp_path / "azc-chain.json"
    lattice = tmp_path / "lattice.json"
    monkeypatch.setenv("FOURDMAP_AZCONSEQUENCE", str(chain_file))
    monkeypatch.setenv("FOURDMAP_LATTICE", str(lattice))
    return chain_file, lattice


def test_import_refuses_rollback_in_process() -> None:
    first = dispatch("azconsequence_ingest", GOLDEN_GENESIS)
    second = dispatch("azconsequence_ingest", _next(first["entry"]))
    exported = dispatch("azconsequence_export", {})
    other = deepcopy(GOLDEN_GENESIS)
    other["case_id"] = "other-case"
    for bundle in ({"entries": []}, {"entries": exported["entries"][:1]}, {"entries": [other]}):
        try:
            dispatch("azconsequence_import", {"bundle": bundle})
            raise AssertionError("rollback import accepted")
        except CardError as err:
            assert err.code == "AZC-IMPORT-ROLLBACK"
    status = dispatch("azconsequence_status", {})
    assert status["n"] == 2
    assert status["tip"] == second["h"]
    third_src = _next(second["entry"])
    third_src["receipt_hash"] = "33" * 32
    third_src["recorded_at"] = "2026-12-23T00:02:00Z"
    third = dispatch("azconsequence_ingest", third_src)
    extended = dispatch("azconsequence_export", {})
    reset_azconsequence_chain()
    dispatch("azconsequence_import", {"bundle": {"entries": exported["entries"]}})
    grown = dispatch("azconsequence_import", {"bundle": extended})
    assert grown["n"] == 3
    assert grown["tip"] == third["h"]


def test_cli_import_refuses_rollback(tmp_path: Path, monkeypatch, capsys) -> None:
    chain_file, _lattice = _cli_env(tmp_path, monkeypatch)
    genesis = _write_envelope(tmp_path / "g.json", GOLDEN_GENESIS)
    assert main(["azconsequence-ingest", "--json", "--envelope", str(genesis)]) == 0
    first = json.loads(capsys.readouterr().out)
    nxt = _write_envelope(tmp_path / "n.json", _next(first["entry"]))
    assert main(["azconsequence-ingest", "--json", "--envelope", str(nxt)]) == 0
    second = json.loads(capsys.readouterr().out)
    before = chain_file.read_text(encoding="utf-8")
    empty = tmp_path / "empty.json"
    empty.write_text(json.dumps({"entries": []}), encoding="utf-8")
    assert main(["azconsequence-import", "--json", "--bundle", str(empty)]) == 2
    refused = json.loads(capsys.readouterr().out)
    assert refused["code"] == "AZC-IMPORT-ROLLBACK"
    shorter = tmp_path / "shorter.json"
    shorter.write_text(json.dumps({"entries": [first["entry"]]}), encoding="utf-8")
    assert main(["azconsequence-import", "--json", "--bundle", str(shorter)]) == 2
    assert json.loads(capsys.readouterr().out)["code"] == "AZC-IMPORT-ROLLBACK"
    divergent = tmp_path / "divergent.json"
    other = deepcopy(GOLDEN_GENESIS)
    other["case_id"] = "other-case"
    divergent.write_text(json.dumps({"entries": [other]}), encoding="utf-8")
    assert main(["azconsequence-import", "--json", "--bundle", str(divergent)]) == 2
    assert json.loads(capsys.readouterr().out)["code"] == "AZC-IMPORT-ROLLBACK"
    assert chain_file.read_text(encoding="utf-8") == before
    third_row = _next(second["entry"])
    third_row["receipt_hash"] = "33" * 32
    third_row["recorded_at"] = "2026-12-23T00:02:00Z"
    third_env = _write_envelope(tmp_path / "t.json", third_row)
    assert main(["azconsequence-ingest", "--json", "--envelope", str(third_env)]) == 0
    capsys.readouterr()
    exported = tmp_path / "full.json"
    assert main(["azconsequence-export", "--json", "-o", str(exported)]) == 0
    prefix = tmp_path / "prefix.json"
    prefix.write_text(json.dumps({"entries": [first["entry"], second["entry"]]}), encoding="utf-8")
    # Re-importing the current stored prefix of itself is allowed only as equal/extension.
    # A shorter prefix of a now-longer chain is still a rollback.
    assert main(["azconsequence-import", "--json", "--bundle", str(prefix)]) == 2
    capsys.readouterr()
    assert main(["azconsequence-import", "--json", "--bundle", str(exported)]) == 0
    imported = json.loads(capsys.readouterr().out)
    assert imported["n"] == 3


def test_loopback_import_refuses_rollback(tmp_path: Path, monkeypatch) -> None:
    import threading
    from urllib.error import HTTPError
    from urllib.request import Request, urlopen

    from fourdmap.server import make_server

    _cli_env(tmp_path, monkeypatch)
    httpd = make_server(port=0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    port = httpd.server_address[1]

    def post(op: str, payload: dict) -> tuple[int, dict]:
        body = json.dumps({"payload": payload}).encode("utf-8")
        req = Request(
            f"http://127.0.0.1:{port}/v1/{op}",
            data=body,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urlopen(req) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except HTTPError as err:
            return err.code, json.loads(err.read().decode("utf-8"))

    try:
        status, first = post("azconsequence_ingest", GOLDEN_GENESIS)
        assert status == 200
        status, second = post("azconsequence_ingest", _next(first["entry"]))
        assert status == 200
        other = deepcopy(GOLDEN_GENESIS)
        other["case_id"] = "other-case"
        for bundle in (
            {"entries": []},
            {"entries": [first["entry"]]},
            {"entries": [other]},
        ):
            code, body = post("azconsequence_import", {"bundle": bundle})
            assert code == 400
            assert body["code"] == "AZC-IMPORT-ROLLBACK"
        code, status_body = post("azconsequence_status", {})
        assert code == 200
        assert status_body["n"] == 2
        third_row = _next(second["entry"])
        third_row["receipt_hash"] = "33" * 32
        third_row["recorded_at"] = "2026-12-23T00:02:00Z"
        code, third = post("azconsequence_ingest", third_row)
        assert code == 200
        code, exported = post("azconsequence_export", {})
        assert exported["n"] == 3
        code, again = post("azconsequence_import", {"bundle": exported})
        assert code == 200
        assert again["n"] == 3
        assert again["tip"] == third["h"]
    finally:
        httpd.shutdown()
        thread.join(timeout=2)


def test_concurrent_cli_ingests_keep_every_entry(tmp_path: Path) -> None:
    import os
    import subprocess
    import sys

    chain_file = tmp_path / "azc-chain.json"
    lattice = tmp_path / "lattice.json"
    env = os.environ.copy()
    env["FOURDMAP_AZCONSEQUENCE"] = str(chain_file)
    env["FOURDMAP_LATTICE"] = str(lattice)
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
    workers = 4
    script = tmp_path / "ingest_worker.py"
    script.write_text(
        "\n".join(
            [
                "import json, sys, time",
                "from copy import deepcopy",
                "from pathlib import Path",
                "from fourdmap.cli import main",
                "from fourdmap.azconsequence import parse_json",
                f"genesis = json.loads({json.dumps(json.dumps(GOLDEN_GENESIS))})",
                "worker = sys.argv[1]",
                "envelope = Path(sys.argv[2])",
                "for _ in range(40):",
                "    export_path = envelope.with_suffix('.export.json')",
                "    rc = main(['azconsequence-export', '--json', '-o', str(export_path)])",
                "    if rc != 0:",
                "        time.sleep(0.05)",
                "        continue",
                "    exported = parse_json(export_path.read_text(encoding='utf-8'))",
                "    entries = exported.get('entries') or []",
                "    row = deepcopy(genesis)",
                "    if entries:",
                "        tip = entries[-1]",
                "        row['seq'] = str(int(tip['seq']) + 1)",
                "        row['prev'] = tip['h']",
                "        row['receipt_hash'] = (worker.encode().hex() + '00' * 32)[:64]",
                "        row['recorded_at'] = '2026-12-23T00:01:00Z'",
                "        row['case_id'] = 'synthetic-hvac-training'",
                "    envelope.write_text(json.dumps(row), encoding='utf-8')",
                "    rc = main(['azconsequence-ingest', '--json', '--envelope', str(envelope)])",
                "    if rc == 0:",
                "        raise SystemExit(0)",
                "    time.sleep(0.05)",
                "raise SystemExit(2)",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    procs = [
        subprocess.Popen(
            [sys.executable, str(script), f"{index:02x}", str(tmp_path / f"env-{index}.json")],
            env=env,
            cwd=str(Path(__file__).resolve().parents[1]),
        )
        for index in range(workers)
    ]
    codes = [proc.wait(timeout=30) for proc in procs]
    assert codes == [0] * workers
    stored = json.loads(chain_file.read_text(encoding="utf-8"))
    assert stored["n"] == workers
    seqs = [row["seq"] for row in stored["entries"]]
    assert seqs == [str(i) for i in range(workers)]
    from fourdmap.azconsequence import verify_pattern_chain

    checked = verify_pattern_chain(stored["entries"])
    assert checked["verified"] == workers


def test_pii_patterns_refuse() -> None:
    email = deepcopy(GOLDEN_GENESIS)
    email["case_id"] = "case-owner@example.com"
    _refuses(email, "AZC-PII")
    phone = deepcopy(GOLDEN_GENESIS)
    phone["evidence_gaps"] = ["call +1 202-555-0148 for the missing log"]
    _refuses(phone, "AZC-PII")
    ip = deepcopy(GOLDEN_GENESIS)
    ip["spatial_region"] = {"place": "sensor 203.0.113.10"}
    _refuses(ip, "AZC-PII")
    nested = deepcopy(GOLDEN_GENESIS)
    nested["spatial_region"] = {"note": "public region", "meta": {"personal": True}}
    _refuses(nested, "AZC-PII")
    for addr in ("2001:db8::1", "::1", "fe80::1"):
        ipv6 = deepcopy(GOLDEN_GENESIS)
        ipv6["spatial_region"] = {"place": f"sensor {addr}"}
        _refuses(ipv6, "AZC-PII")


def test_depth_and_size_caps_refuse() -> None:
    nested: dict = {"leaf": "ok"}
    cursor = nested
    for _ in range(40):
        nxt = {"child": cursor}
        cursor = nxt
    deep = deepcopy(GOLDEN_GENESIS)
    deep["spatial_region"] = cursor
    _refuses(deep, "AZC-DEPTH")
    long_id = deepcopy(GOLDEN_GENESIS)
    long_id["case_id"] = "c" * 200
    _refuses(long_id, "AZC-SIZE")
    many = deepcopy(GOLDEN_GENESIS)
    many["top_scenarios"] = [
        {"id": f"s{i}", "label": f"s{i}", "posterior": 0.0} for i in range(65)
    ]
    _refuses(many, "AZC-SIZE")
    gaps = deepcopy(GOLDEN_GENESIS)
    gaps["evidence_gaps"] = [f"gap-{i}" for i in range(65)]
    _refuses(gaps, "AZC-SIZE")
    try:
        jcs_canonicalize(cursor)
        raise AssertionError("deep JCS accepted")
    except CardError as err:
        assert err.code == "AZC-DEPTH"


def test_payload_must_be_object() -> None:
    from fourdmap.azconsequence import run_azconsequence

    try:
        run_azconsequence("azconsequence_status", ["not", "an", "object"])  # type: ignore[arg-type]
        raise AssertionError("non-dict payload accepted")
    except CardError as err:
        assert err.code == "AZC-FIELD"


def test_cross_lattice_rejects_extra_keys_and_unknown_membership() -> None:
    first = dispatch("azconsequence_ingest", GOLDEN_GENESIS)
    point = emit_cross_lattice(first["entry"])
    extra = dict(point)
    extra["note"] = "nope"
    try:
        verify_cross_lattice(extra)
        raise AssertionError("extra key accepted")
    except CardError as err:
        assert err.code == "AZC-CROSS"
    reset_azconsequence_chain()
    try:
        dispatch("azconsequence_cross", {"point": point})
        raise AssertionError("missing chain membership accepted")
    except CardError as err:
        assert err.code == "AZC-CROSS"


def test_truthy_baseline_annotation_refuses() -> None:
    for value in ("true", 1, True, "yes"):
        bad = deepcopy(GOLDEN_GENESIS)
        bad["baseline"] = value
        _refuses(bad, "AZC-PROMOTE")


def _chain_row(index: int, prev: str) -> dict:
    row = deepcopy(GOLDEN_GENESIS)
    row["seq"] = str(index)
    row["prev"] = prev
    row["receipt_hash"] = f"{index:064x}"
    minute, second = divmod(index, 60)
    row["recorded_at"] = f"2026-12-23T01:{minute:02d}:{second:02d}Z"
    row["evidence_gaps"] = ["Family C unavailable", ("gap-pad-" + ("x" * 400))]
    return row


def test_stored_chain_over_64kib_still_operates(tmp_path: Path, monkeypatch, capsys) -> None:
    chain_file, _lattice = _cli_env(tmp_path, monkeypatch)
    prev = GENESIS_PREV
    last = None
    for index in range(55):
        row = _chain_row(index, prev)
        if last is not None:
            row["prev"] = last["h"]
        path = _write_envelope(tmp_path / f"e{index}.json", row)
        assert main(["azconsequence-ingest", "--json", "--envelope", str(path)]) == 0
        last = json.loads(capsys.readouterr().out)["entry"]
        prev = last["h"]
    assert chain_file.stat().st_size > 65536
    assert main(["azconsequence-status", "--json"]) == 0
    status = json.loads(capsys.readouterr().out)
    assert status["n"] == 55
    exported = tmp_path / "big-export.json"
    assert main(["azconsequence-export", "--json", "-o", str(exported)]) == 0
    assert exported.stat().st_size > 65536
    assert main(["azconsequence-verify", "--json"]) == 0
    verified = json.loads(capsys.readouterr().out)
    assert verified["n"] == 55
    nxt = _chain_row(55, last["h"])
    nxt_path = _write_envelope(tmp_path / "e55.json", nxt)
    assert main(["azconsequence-ingest", "--json", "--envelope", str(nxt_path)]) == 0
    ingested = json.loads(capsys.readouterr().out)
    assert ingested["n"] == 56
    assert main(["azconsequence-export", "--json", "-o", str(exported)]) == 0
    assert main(["azconsequence-import", "--json", "--bundle", str(exported)]) == 0
    imported = json.loads(capsys.readouterr().out)
    assert imported["n"] == 56


def test_loopback_rejects_oversize_entry_and_duplicate_keys(tmp_path: Path, monkeypatch) -> None:
    import threading
    from urllib.error import HTTPError
    from urllib.request import Request, urlopen

    from fourdmap.server import make_server

    _cli_env(tmp_path, monkeypatch)
    httpd = make_server(port=0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    port = httpd.server_address[1]
    try:
        huge = deepcopy(GOLDEN_GENESIS)
        huge["spatial_region"] = {"blob": "x" * 70000}
        body = json.dumps({"payload": huge}).encode("utf-8")
        assert len(body) > 65536
        req = Request(
            f"http://127.0.0.1:{port}/v1/azconsequence_ingest",
            data=body,
            headers={"Content-Type": "application/json"},
        )
        try:
            urlopen(req)
            raise AssertionError("oversize loopback entry accepted")
        except HTTPError as err:
            refused = json.loads(err.read().decode("utf-8"))
            assert err.code == 400
            assert refused["code"] == "AZC-SIZE"
        dup = (
            b'{"payload":{"schema":"4dm.pattern_chain.azconsequence.v1","chain":"azconsequence",'
            b'"link_kind":"scenario_link_only","baseline_promotion":false,"personal":true,'
            b'"personal":false,"public_info":true,"case_id":"synthetic-hvac-training",'
            b'"receipt_hash":"' + (b"11" * 32) + b'","prev":"' + (b"0" * 64) + b'",'
            b'"seq":"0","recorded_at":"2026-12-23T00:00:00Z",'
            b'"temporal_window":{"start":null,"end":null,"basis":null},'
            b'"spatial_region":null,"top_scenarios":[],"rank_unstable":false,'
            b'"evidence_gaps":[],"source_refs":[]}}'
        )
        req = Request(
            f"http://127.0.0.1:{port}/v1/azconsequence_ingest",
            data=dup,
            headers={"Content-Type": "application/json"},
        )
        try:
            urlopen(req)
            raise AssertionError("duplicate JSON keys accepted")
        except HTTPError as err:
            refused = json.loads(err.read().decode("utf-8"))
            assert err.code == 400
            assert refused["code"] == "AZC-DUP-KEY"
    finally:
        httpd.shutdown()
        thread.join(timeout=2)


def test_deep_spatial_region_raises_card_error() -> None:
    nested: dict = {"leaf": "ok"}
    cursor = nested
    for _ in range(995):
        cursor = {"child": cursor}
    deep = deepcopy(GOLDEN_GENESIS)
    deep["spatial_region"] = cursor
    _refuses(deep, "AZC-DEPTH")


def test_ingest_rejects_entries_key() -> None:
    try:
        dispatch("azconsequence_ingest", {"envelope": GOLDEN_GENESIS, "entries": []})
        raise AssertionError("ingest accepted entries")
    except CardError as err:
        assert err.code == "AZC-FIELD"


def test_cross_lattice_defaults_to_stored_chain_membership() -> None:
    first = dispatch("azconsequence_ingest", GOLDEN_GENESIS)
    point = emit_cross_lattice(first["entry"])
    assert verify_cross_lattice(point)["ok"] is True
    reset_azconsequence_chain()
    try:
        verify_cross_lattice(point)
        raise AssertionError("membership skipped when chain is None")
    except CardError as err:
        assert err.code == "AZC-CROSS"
    assert verify_cross_lattice(point, require_membership=False)["ok"] is True


