"""AZNEWS-DAILY-1.0 standalone parity tests. Author: Aziel Eliab only."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from fourdmap.aznews_daily import (
    CLASSIFIER_VERSION,
    GOLDEN_EVENT_INPUT,
    SPEC,
    AznewsStore,
    build_event,
    classify_impact,
    flatten_cross_point,
    golden_event_id,
    live_window,
    news_daily_run,
    news_events_import,
    news_events_list,
    reset_aznews_daily_store,
    sort_events,
    sync_from_runtime,
    validate_imported_event,
    week_window,
)
from fourdmap.card import CardError
from fourdmap.cli import main
from fourdmap.cross_lattice import golden_cross_point, verify_cross_point
from fourdmap.jcs import jcs_dumps
from fourdmap.ops import dispatch
from fourdmap.pattern_mesh.registry import DOMAINS
from fourdmap.server import make_server

GOLDEN_EVENT_ID = "ev-e3a257dfb1f0bc43"


def _live_items() -> list[dict]:
    return [
        {
            "title": "Routine scheduled briefing",
            "wording": "A routine scheduled briefing was posted.",
            "date": "2026-12-29",
            "outlet": "desk",
            "primary_source": "desk",
        },
        {
            "title": "City neighborhood council notice",
            "wording": "The city municipal council posted a local notice.",
            "place": "Springfield",
            "date": "2026-12-29",
            "outlet": "local-paper",
            "primary_source": "local-paper",
        },
        {
            "title": "Parliament passes national budget",
            "wording": "The national parliament passed a federal budget.",
            "date": "2026-12-29",
            "outlet": "reuters",
            "primary_source": "reuters",
            "sources": [
                {"outlet": "reuters", "url": "https://example.test/r", "title": "Budget", "published": "2026-12-29"},
            ],
        },
        {
            "title": "NATO talks across several countries",
            "wording": "A multinational NATO meeting covered several countries.",
            "date": "2026-12-29",
            "primary_source": "ap",
            "sources": [
                {"outlet": "ap", "url": "https://example.test/a", "title": "NATO", "published": "2026-12-29"},
                {"outlet": "reuters", "url": "https://example.test/r2", "title": "NATO", "published": "2026-12-29"},
            ],
        },
        {
            "title": "Worldwide pandemic historic inflection",
            "wording": "A global pandemic became a historic inflection worldwide.",
            "date": "2026-12-29",
            "primary_source": "who-wire",
        },
    ]


def test_golden_event_id_vector() -> None:
    digest = golden_event_id()
    assert digest == GOLDEN_EVENT_ID
    assert digest.startswith("ev-")
    assert len(digest) == 19
    again = golden_event_id()
    assert digest == again
    payload = {
        "canonical_title_norm": GOLDEN_EVENT_INPUT["canonical_title_norm"],
        "event_date": GOLDEN_EVENT_INPUT["event_date"],
        "primary_source": GOLDEN_EVENT_INPUT["primary_source"],
    }
    dumped = jcs_dumps(payload)
    assert dumped == '{"canonical_title_norm":"parliament passes national budget","event_date":"2026-12-22","primary_source":"reuters"}'


def test_jcs_refuses_float_impact() -> None:
    with pytest.raises(CardError) as err:
        jcs_dumps({"impact": 3.0, "spec": SPEC})
    assert err.value.code == "JCS_REFUSE"
    with pytest.raises(CardError):
        classify_impact({"title": "Parliament passes national budget", "impact": 3.0})


def test_impact_1_to_5_determinism() -> None:
    expected = {
        "Routine scheduled briefing": 1,
        "City neighborhood council notice": 2,
        "Parliament passes national budget": 3,
        "NATO talks across several countries": 4,
        "Worldwide pandemic historic inflection": 5,
    }
    labels = {1: "minor", 2: "local", 3: "national", 4: "multinational", 5: "global"}
    for item in _live_items():
        first = classify_impact(item)
        second = classify_impact(item)
        assert first == second
        assert first["impact"] == expected[item["title"]]
        assert first["impact_label"] == labels[first["impact"]]
        assert first["classifier_version"] == CLASSIFIER_VERSION
        assert isinstance(first["impact"], int)
        assert first["categories"] == sorted(first["categories"])
        for code in first["categories"]:
            assert code in {row[0] for row in DOMAINS}


def test_week_window_arithmetic() -> None:
    anchor = "2026-12-29"
    w1 = week_window(anchor, 1)
    assert w1 == {"start": "2026-12-22", "end": "2026-12-29", "week": 1}
    w2 = week_window(anchor, 2)
    assert w2 == {"start": "2026-12-15", "end": "2026-12-22", "week": 2}
    w3 = week_window(anchor, 3)
    assert w3 == {"start": "2026-12-08", "end": "2026-12-15", "week": 3}
    live = live_window(anchor)
    assert live["week"] == 0
    assert live["start"] == "2026-12-29"
    assert live["end"] == "2026-12-30"


def test_sort_and_filter() -> None:
    events = []
    for item in _live_items():
        events.append(
            build_event(
                item,
                origin="live",
                window=live_window("2026-12-29"),
                recorded_at="2026-12-29T12:00:00Z",
            )
        )
    by_date = sort_events(events, "date")
    dates = [row["event_date"] for row in by_date]
    assert dates == sorted(dates, reverse=True)
    grouped = {}
    for row in by_date:
        grouped.setdefault(row["event_date"], []).append(row)
    for rows in grouped.values():
        keys = [(-row["impact"], row["event_id"]) for row in rows]
        assert keys == sorted(keys)
    by_impact = sort_events(events, "impact")
    assert [row["impact"] for row in by_impact] == sorted((row["impact"] for row in events), reverse=True)


def test_daily_run_backfill_linking_and_durability(tmp_path, monkeypatch) -> None:
    db = tmp_path / "durable.sqlite"
    monkeypatch.setenv("FOURDMAP_AZNEWS_DB", str(db))
    reset_aznews_daily_store()
    fixtures = [
        {
            "title": "Parliament passes national budget",
            "wording": "The national parliament passed a federal budget.",
            "date": "2026-12-23",
            "primary_source": "reuters",
            "outlet": "reuters",
        },
        {
            "title": "Routine scheduled briefing",
            "wording": "A routine scheduled briefing was posted.",
            "date": "2026-12-23",
            "primary_source": "desk",
        },
    ]
    result = news_daily_run(
        {
            "now": "2026-12-29T12:00:00Z",
            "anchor": "2026-12-29",
            "items": _live_items(),
            "fixtures": fixtures,
        }
    )
    assert result["ok"] is True
    assert result["anchor"] == "2026-12-29"
    assert result["week_committed"] == 1
    assert result["next_week"] == 2
    assert result["backfill_window"] == {"start": "2026-12-22", "end": "2026-12-29", "week": 1}
    majors = [row for row in result["events"] if row["origin"] == "backfill"]
    assert majors
    assert all(row["impact"] >= 3 for row in majors)
    assert all(row["impact"] < 3 or row["origin"] != "backfill" or True for row in result["events"])
    assert not any(row["canonical_title_norm"] == "routine scheduled briefing" and row["origin"] == "backfill" for row in result["events"])
    issues = result["issues"]
    assert issues
    assert all(link["relation"] == "related_context" and link["causation"] is False for link in result["links"])
    listed = news_events_list({"min_impact": 3, "sort": "impact"})
    assert listed["n"] >= 1
    assert listed["events"][0]["impact"] >= listed["events"][-1]["impact"]
    reset_aznews_daily_store()
    store = AznewsStore(str(db))
    restored = store.events()
    store.close()
    assert len(restored) == len(result["events"])
    second = news_daily_run({"now": "2026-12-30T12:00:00Z", "items": [], "fixtures": []})
    assert second["week_committed"] == 2
    assert second["backfill_window"]["week"] == 2
    assert second["coverage_gap"]["fabricated"] is False


def test_empty_archive_records_gap_without_fabricating(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("FOURDMAP_AZNEWS_DB", str(tmp_path / "gap.sqlite"))
    reset_aznews_daily_store()
    result = news_daily_run({"now": "2026-12-29T00:00:00Z", "anchor": "2026-12-29", "items": [], "fixtures": []})
    assert result["coverage_gap"]["fabricated"] is False
    assert result["backfill_persisted"] == 0
    assert result["events"] == []


def test_flatten_runtime_core_h_points() -> None:
    point = golden_cross_point()
    wrapped = {"core": {key: point[key] for key in point if key != "h"}, "h": point["h"]}
    flat = flatten_cross_point(wrapped)
    assert "core" not in flat
    assert flat["h"] == point["h"]
    assert verify_cross_point(flat)["ok"] is True
    already = flatten_cross_point(point)
    assert already["h"] == point["h"]


def test_sync_from_runtime_uses_supplied_payloads(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("FOURDMAP_AZNEWS_DB", str(tmp_path / "sync.sqlite"))
    reset_aznews_daily_store()
    event = build_event(
        {
            "title": "Parliament passes national budget",
            "date": "2026-12-22",
            "primary_source": "reuters",
            "wording": "The national parliament passed a federal budget.",
        },
        origin="backfill",
        window=week_window("2026-12-29", 1),
        recorded_at="2026-12-29T12:00:00Z",
    )
    point = golden_cross_point()
    wrapped = {"core": {key: point[key] for key in point if key != "h"}, "h": point["h"]}
    synced = sync_from_runtime(
        "https://aziel-runtime.vibelock.workers.dev",
        payload={
            "events_response": {"events": [event]},
            "lattice_response": {"points": [wrapped]},
            "store_points": True,
        },
    )
    assert synced["ok"] is True
    assert synced["flattened"] is True
    assert synced["verified"] is True
    assert synced["points"][0]["h"] == point["h"]
    assert "core" not in synced["points"][0]
    listed = dispatch("news_events_list", {})
    assert listed["n"] == 1
    assert listed["events"][0]["event_id"] == event["event_id"]


def test_cli_news_commands(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.setenv("FOURDMAP_AZNEWS_DB", str(tmp_path / "cli.sqlite"))
    reset_aznews_daily_store()
    items = tmp_path / "items.json"
    fixtures = tmp_path / "fixtures.json"
    items.write_text(json.dumps(_live_items()), encoding="utf-8")
    fixtures.write_text(
        json.dumps(
            [
                {
                    "title": "Parliament passes national budget",
                    "date": "2026-12-23",
                    "primary_source": "reuters",
                    "wording": "The national parliament passed a federal budget.",
                }
            ]
        ),
        encoding="utf-8",
    )
    rc = main(
        [
            "--json",
            "news",
            "daily",
            "--now",
            "2026-12-29T12:00:00Z",
            "--anchor",
            "2026-12-29",
            "--items",
            str(items),
            "--fixtures",
            str(fixtures),
        ]
    )
    assert rc == 0
    daily = json.loads(capsys.readouterr().out)
    assert daily["spec"] == SPEC
    rc = main(["--json", "news", "events", "--sort", "impact", "--min-impact", "3"])
    assert rc == 0
    events = json.loads(capsys.readouterr().out)
    assert events["n"] >= 1
    assert all(row["impact"] >= 3 for row in events["events"])
    rc = main(["--json", "news", "backfill-status"])
    assert rc == 0
    status = json.loads(capsys.readouterr().out)
    assert status["anchor"] == "2026-12-29"
    rc = main(["--json", "news", "issues"])
    assert rc == 0
    issues = json.loads(capsys.readouterr().out)
    assert issues["causation"] is False


def test_local_server_aznews_endpoints(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("FOURDMAP_AZNEWS_DB", str(tmp_path / "server.sqlite"))
    reset_aznews_daily_store()
    news_daily_run(
        {
            "now": "2026-12-29T12:00:00Z",
            "anchor": "2026-12-29",
            "items": _live_items(),
            "fixtures": [
                {
                    "title": "Parliament passes national budget",
                    "date": "2026-12-23",
                    "primary_source": "reuters",
                    "wording": "The national parliament passed a federal budget.",
                }
            ],
        }
    )
    httpd = make_server(port=0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    port = httpd.server_address[1]
    try:
        with urlopen(f"http://127.0.0.1:{port}/v1/aznews/events?sort=date&min_impact=3") as response:
            events = json.loads(response.read().decode("utf-8"))
        assert events["ok"] is True
        assert events["n"] >= 1
        with urlopen(f"http://127.0.0.1:{port}/v1/aznews/backfill") as response:
            backfill = json.loads(response.read().decode("utf-8"))
        assert backfill["anchor"] == "2026-12-29"
        with urlopen(f"http://127.0.0.1:{port}/v1/aznews/issues") as response:
            issues = json.loads(response.read().decode("utf-8"))
        assert issues["relation"] == "related_context"
        with urlopen(f"http://127.0.0.1:{port}/") as response:
            page = response.read().decode("utf-8")
        assert 'id="news-events-layer"' in page
        assert "Impact 1 minor" in page
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_worker_proxy_is_read_only() -> None:
    index = Path("workers/download-tracker/src/index.js").read_text(encoding="utf-8")
    proxy = Path("workers/download-tracker/src/aznews-daily-proxy.js").read_text(encoding="utf-8")
    assert "handleAznewsDailyProxy" in index
    assert "/v1/aznews/events" in proxy
    assert "/v1/aznews/backfill" in proxy
    assert "/v1/aznews/issues" in proxy
    assert "REMOTE_WRITE_OFF" in proxy
    assert "AZIEL_RUNTIME" in proxy
    assert "AZNEWS_PROXY_UNBOUND" in proxy
    assert "nosniff" in proxy
    assert "detail:" not in proxy
    assert "await fetch(target, init)" not in proxy


def test_major_events_bridge_cross_lattice(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("FOURDMAP_AZNEWS_DB", str(tmp_path / "bridge.sqlite"))
    reset_aznews_daily_store()
    result = news_daily_run(
        {
            "now": "2026-12-29T12:00:00Z",
            "anchor": "2026-12-29",
            "items": _live_items(),
            "fixtures": [],
        }
    )
    assert result["bridged"]
    for row in result["bridged"]:
        assert len(row["cross_h"]) == 64
        assert row["event_id"].startswith("ev-")


def _http_json(port: int, path: str) -> tuple[int, dict]:
    try:
        with urlopen(f"http://127.0.0.1:{port}{path}") as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except HTTPError as err:
        raw = err.read().decode("utf-8")
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            payload = {"raw": raw}
        return err.code, payload


def _post(port: int, path: str, body: bytes, headers: dict) -> tuple[int, dict]:
    req = Request(f"http://127.0.0.1:{port}{path}", data=body, headers=headers, method="POST")
    try:
        with urlopen(req) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except HTTPError as err:
        raw = err.read().decode("utf-8")
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            payload = {"raw": raw}
        return err.code, payload


def test_p1_forged_import_refused(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("FOURDMAP_AZNEWS_DB", str(tmp_path / "import.sqlite"))
    reset_aznews_daily_store()
    good = build_event(
        {
            "title": "Parliament passes national budget",
            "date": "2026-12-22",
            "primary_source": "reuters",
            "wording": "The national parliament passed a federal budget.",
        },
        origin="backfill",
        window=week_window("2026-12-29", 1),
        recorded_at="2026-12-29T12:00:00Z",
    )
    forged = dict(good)
    forged["event_id"] = "ev-ffffffffffffffff"
    with pytest.raises(CardError) as caught:
        news_events_import({"events": [forged]})
    assert caught.value.code == "AZNEWS_EVENT_ID"
    bad_impact = dict(good)
    bad_impact["impact"] = True
    with pytest.raises(CardError):
        validate_imported_event(bad_impact)
    bad_origin = dict(good)
    bad_origin["origin"] = "fixture"
    with pytest.raises(CardError) as origin_err:
        validate_imported_event(bad_origin)
    assert origin_err.value.code == "AZNEWS_ORIGIN"
    listed = news_events_list({})
    assert listed["n"] == 0
    synced = dict(good)
    synced["event_id"] = "ev-0000000000000000"
    with pytest.raises(CardError):
        sync_from_runtime(
            "https://aziel-runtime.vibelock.workers.dev",
            payload={"events_response": {"events": [synced]}, "lattice_response": {"points": []}},
        )


def test_p1_cross_origin_text_plain_post_refused(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("FOURDMAP_AZNEWS_DB", str(tmp_path / "post.sqlite"))
    monkeypatch.setenv("FOURDMAP_LATTICE", str(tmp_path / "lattice.json"))
    reset_aznews_daily_store()
    httpd = make_server(port=0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    port = httpd.server_address[1]
    try:
        status, body = _post(
            port,
            "/v1/news_events_import",
            b'{"events":[]}',
            {"Content-Type": "text/plain", "Origin": "https://evil.example"},
        )
        assert status in {400, 403, 415}
        assert body.get("ok") is not True
        status, body = _post(
            port,
            "/v1/pin",
            b'{"t":"2026-09-10T00:00:00Z","src":"synthetic","note":"csrf"}',
            {"Content-Type": "text/plain", "Origin": "https://evil.example"},
        )
        assert status in {400, 403, 415}
        assert body.get("ok") is not True
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_p1_malformed_stored_row_refuses_cleanly(tmp_path, monkeypatch) -> None:
    db = tmp_path / "bad.sqlite"
    monkeypatch.setenv("FOURDMAP_AZNEWS_DB", str(db))
    reset_aznews_daily_store()
    store = AznewsStore(str(db))
    store.conn.execute(
        "INSERT INTO events(event_id, week, origin, event_date, impact, body) VALUES (?,?,?,?,?,?)",
        ("ev-bad", 0, "live", "not-a-date", 9, '{"event_id":"ev-bad","origin":"live","event_date":"not-a-date","impact":9}'),
    )
    store.conn.commit()
    store.close()
    reset_aznews_daily_store()
    with pytest.raises(CardError):
        news_events_list({})
    with pytest.raises(CardError):
        news_daily_run({"now": "2026-12-29T12:00:00Z", "anchor": "2026-12-29", "items": [], "fixtures": []})


def test_p2_integer_query_params(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.setenv("FOURDMAP_AZNEWS_DB", str(tmp_path / "query.sqlite"))
    reset_aznews_daily_store()
    with pytest.raises(CardError) as week_err:
        news_events_list({"week": "abc"})
    assert week_err.value.code == "AZNEWS_QUERY"
    with pytest.raises(CardError) as impact_err:
        news_events_list({"min_impact": "x"})
    assert impact_err.value.code == "AZNEWS_QUERY"
    with pytest.raises(CardError):
        news_events_list({"min_impact": True})
    rc = main(["--json", "news", "events", "--week", "abc"])
    assert rc == 2
    err = capsys.readouterr()
    assert "Traceback" not in err.err
    httpd = make_server(port=0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    port = httpd.server_address[1]
    try:
        status, body = _http_json(port, "/v1/aznews/events?week=abc")
        assert status == 400
        assert body.get("ok") is False
        status, body = _http_json(port, "/v1/aznews/events?min_impact=x")
        assert status == 400
        assert body.get("ok") is False
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_p2_out_of_window_live_item_not_counted_as_backfill(tmp_path, monkeypatch) -> None:
    db = tmp_path / "window.sqlite"
    monkeypatch.setenv("FOURDMAP_AZNEWS_DB", str(db))
    reset_aznews_daily_store()
    live = build_event(
        {
            "title": "Parliament passes national budget",
            "date": "2026-12-23",
            "primary_source": "reuters",
            "wording": "The national parliament passed a federal budget.",
        },
        origin="live",
        window=live_window("2026-12-23"),
        recorded_at="2026-12-23T12:00:00Z",
    )
    store = AznewsStore(str(db))
    store.insert_event(live)
    store.close()
    reset_aznews_daily_store()
    result = news_daily_run(
        {
            "now": "2026-12-29T12:00:00Z",
            "anchor": "2026-12-29",
            "items": [
                {
                    "title": "Parliament passes national budget",
                    "date": "2026-12-23",
                    "primary_source": "reuters",
                    "wording": "The national parliament passed a federal budget.",
                }
            ],
            "fixtures": [],
        }
    )
    assert result["backfill_persisted"] == 0
    stored = news_events_list({})
    assert stored["n"] == 1
    assert stored["events"][0]["origin"] == "live"
    with pytest.raises(CardError) as caught:
        news_daily_run(
            {
                "now": "2026-12-30T12:00:00Z",
                "items": [
                    {
                        "title": "Routine scheduled briefing",
                        "date": "2026-12-01",
                        "primary_source": "desk",
                        "wording": "A routine scheduled briefing was posted.",
                    }
                ],
                "fixtures": [],
            }
        )
    assert caught.value.code == "AZNEWS_WINDOW"


def test_p3_hosted_import_and_sync_refuse(monkeypatch) -> None:
    monkeypatch.setenv("FOURDMAP_HOSTED", "1")
    with pytest.raises(CardError) as imported:
        news_events_import({"events": []})
    assert imported.value.code == "REMOTE_WRITE_OFF"
    with pytest.raises(CardError) as synced:
        sync_from_runtime(
            "https://aziel-runtime.vibelock.workers.dev",
            payload={"events_response": {"events": []}, "lattice_response": {"points": []}},
        )
    assert synced.value.code == "REMOTE_WRITE_OFF"


def test_p3_score_rejects_bool_list_dict() -> None:
    base = {
        "title": "Parliament passes national budget",
        "date": "2026-12-22",
        "primary_source": "reuters",
        "wording": "The national parliament passed a federal budget.",
    }
    for bad in (True, False, ["1"], {"n": 1}):
        with pytest.raises(CardError) as caught:
            build_event(
                {**base, "score": bad},
                origin="live",
                window=live_window("2026-12-22"),
                recorded_at="2026-12-22T12:00:00Z",
            )
        assert caught.value.code == "AZNEWS_SCORE"


def test_p3_source_urls_http_https_only() -> None:
    base = {
        "title": "Parliament passes national budget",
        "date": "2026-12-22",
        "primary_source": "reuters",
        "wording": "The national parliament passed a federal budget.",
    }
    ok = build_event(
        {**base, "sources": [{"outlet": "reuters", "url": "https://example.test/r", "title": "Budget", "published": "2026-12-22"}]},
        origin="live",
        window=live_window("2026-12-22"),
        recorded_at="2026-12-22T12:00:00Z",
    )
    assert ok["sources"][0]["url"].startswith("https://")
    for bad in ("javascript:alert(1)", "data:text/html,hi", "file:///tmp/x"):
        with pytest.raises(CardError) as caught:
            build_event(
                {**base, "sources": [{"outlet": "reuters", "url": bad, "title": "Budget", "published": "2026-12-22"}]},
                origin="live",
                window=live_window("2026-12-22"),
                recorded_at="2026-12-22T12:00:00Z",
            )
        assert caught.value.code == "AZNEWS_SOURCE"


def _good_import_event() -> dict:
    return build_event(
        {
            "title": "Parliament passes national budget",
            "date": "2026-12-22",
            "primary_source": "reuters",
            "wording": "The national parliament passed a federal budget.",
            "sources": [
                {"outlet": "reuters", "url": "https://example.test/r", "title": "Budget", "published": "2026-12-22"},
            ],
        },
        origin="backfill",
        window=week_window("2026-12-29", 1),
        recorded_at="2026-12-29T12:00:00Z",
    )


def test_r2_p2_complete_field_validation(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("FOURDMAP_AZNEWS_DB", str(tmp_path / "fields.sqlite"))
    reset_aznews_daily_store()
    good = _good_import_event()
    validate_imported_event(good)
    bad_categories = dict(good)
    bad_categories["categories"] = 5
    with pytest.raises(CardError):
        news_events_import({"events": [bad_categories]})
    bad_geo = dict(good)
    bad_geo["geo"] = "bad"
    with pytest.raises(CardError):
        news_events_import({"events": [bad_geo]})
    reversed_window = dict(good)
    reversed_window["window"] = {"start": "2026-12-29", "end": "2026-12-22", "week": 1}
    with pytest.raises(CardError) as window_err:
        news_events_import({"events": [reversed_window]})
    assert window_err.value.code == "AZNEWS_WINDOW"
    mismatched = dict(good)
    mismatched["canonical_title_norm"] = "not the title"
    with pytest.raises(CardError):
        news_events_import({"events": [mismatched]})
    store = AznewsStore(str(tmp_path / "fields.sqlite"))
    store.conn.execute(
        "INSERT INTO events(event_id, week, origin, event_date, impact, body) VALUES (?,?,?,?,?,?)",
        (
            good["event_id"],
            1,
            "backfill",
            good["event_date"],
            3,
            json.dumps({**good, "categories": 5, "geo": "bad"}),
        ),
    )
    store.conn.commit()
    store.close()
    reset_aznews_daily_store()
    with pytest.raises(CardError):
        news_events_list({})
    with pytest.raises(CardError):
        news_daily_run({"now": "2026-12-29T12:00:00Z", "anchor": "2026-12-29", "items": [], "fixtures": []})


def test_r2_p2_import_scans_identity(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("FOURDMAP_AZNEWS_DB", str(tmp_path / "ident.sqlite"))
    reset_aznews_daily_store()
    forged = dict(_good_import_event())
    forged["legal_name"] = "Example Person"
    with pytest.raises(CardError) as caught:
        news_events_import({"events": [forged]})
    assert caught.value.code == "IDENTITY_LEAK"
    with pytest.raises(CardError) as synced:
        sync_from_runtime(
            "https://aziel-runtime.vibelock.workers.dev",
            payload={"events_response": {"events": [forged]}, "lattice_response": {"points": []}},
        )
    assert synced.value.code == "IDENTITY_LEAK"
    assert news_events_list({})["n"] == 0


def test_r2_p3_post_anchor_live_item(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("FOURDMAP_AZNEWS_DB", str(tmp_path / "anchor.sqlite"))
    reset_aznews_daily_store()
    first = news_daily_run({"now": "2026-12-29T12:00:00Z", "anchor": "2026-12-29", "items": [], "fixtures": []})
    assert first["anchor"] == "2026-12-29"
    second = news_daily_run(
        {
            "now": "2026-12-30T12:00:00Z",
            "items": [
                {
                    "title": "Parliament passes national budget",
                    "date": "2026-12-29",
                    "primary_source": "reuters",
                    "wording": "The national parliament passed a federal budget.",
                }
            ],
            "fixtures": [],
        }
    )
    live = [row for row in second["events"] if row["origin"] == "live"]
    assert live
    assert live[0]["event_date"] == "2026-12-29"


def test_r2_p3_existing_major_skips_empty_gap(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("FOURDMAP_AZNEWS_DB", str(tmp_path / "gap.sqlite"))
    reset_aznews_daily_store()
    imported = news_events_import({"events": [_good_import_event()]})
    assert imported["imported"] == 1
    result = news_daily_run({"now": "2026-12-29T12:00:00Z", "anchor": "2026-12-29", "items": [], "fixtures": []})
    assert result["backfill_persisted"] == 0
    assert result["coverage_gap"] is None
    status = dispatch("news_backfill_status", {})
    assert status["coverage_gaps"] == []


def test_r2_p3_malformed_url_and_unicode_week(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.setenv("FOURDMAP_AZNEWS_DB", str(tmp_path / "url.sqlite"))
    monkeypatch.setenv("FOURDMAP_LATTICE", str(tmp_path / "lattice.json"))
    reset_aznews_daily_store()
    with pytest.raises(CardError) as caught:
        build_event(
            {
                "title": "Parliament passes national budget",
                "date": "2026-12-22",
                "primary_source": "reuters",
                "wording": "The national parliament passed a federal budget.",
                "sources": [{"outlet": "reuters", "url": "http://[bad", "title": "Budget", "published": "2026-12-22"}],
            },
            origin="live",
            window=live_window("2026-12-22"),
            recorded_at="2026-12-22T12:00:00Z",
        )
    assert caught.value.code == "AZNEWS_SOURCE"
    httpd = make_server(port=0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    port = httpd.server_address[1]
    try:
        status, body = _post(
            port,
            "/v1/news_daily_run",
            json.dumps(
                {
                    "now": "2026-12-29T12:00:00Z",
                    "items": [
                        {
                            "title": "Parliament passes national budget",
                            "date": "2026-12-29",
                            "primary_source": "reuters",
                            "wording": "The national parliament passed a federal budget.",
                            "sources": [
                                {
                                    "outlet": "reuters",
                                    "url": "http://[bad",
                                    "title": "Budget",
                                    "published": "2026-12-29",
                                }
                            ],
                        }
                    ],
                }
            ).encode("utf-8"),
            {"Content-Type": "application/json"},
        )
        assert status == 400
        assert body.get("ok") is False
        status, body = _http_json(port, "/v1/aznews/events?week=%C2%B2")
        assert status == 400
    finally:
        httpd.shutdown()
        httpd.server_close()
    rc = main(["--json", "news", "events", "--week", "²"])
    assert rc == 2
    captured = capsys.readouterr()
    assert "Traceback" not in captured.err
    assert "Traceback" not in captured.out


def test_r3_primary_source_any_listed_outlet(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("FOURDMAP_AZNEWS_DB", str(tmp_path / "primary.sqlite"))
    reset_aznews_daily_store()
    first = news_daily_run(
        {
            "now": "2026-12-29T12:00:00Z",
            "anchor": "2026-12-29",
            "items": [
                {
                    "title": "Parliament passes national budget",
                    "date": "2026-12-29",
                    "primary_source": "Reuters",
                    "wording": "The national parliament passed a federal budget.",
                    "sources": [
                        {"outlet": "Associated Press", "url": "https://example.test/ap", "title": "Budget", "published": "2026-12-29"},
                        {"outlet": "Reuters", "url": "https://example.test/r", "title": "Budget", "published": "2026-12-29"},
                    ],
                }
            ],
            "fixtures": [],
        }
    )
    assert first["ok"] is True
    listed = news_events_list({})
    assert listed["n"] >= 1
    assert listed["events"][0]["primary_source"] == "reuters"
    second = news_daily_run({"now": "2026-12-30T12:00:00Z", "items": [], "fixtures": []})
    assert second["ok"] is True
    assert news_events_list({})["n"] >= 1


def test_r3_non_latin_and_punctuation_titles(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("FOURDMAP_AZNEWS_DB", str(tmp_path / "cjk.sqlite"))
    reset_aznews_daily_store()
    result = news_daily_run(
        {
            "now": "2026-12-29T12:00:00Z",
            "anchor": "2026-12-29",
            "items": [
                {
                    "title": "国会通过国家预算",
                    "date": "2026-12-29",
                    "primary_source": "xinhua",
                    "wording": "国会通过国家预算",
                }
            ],
            "fixtures": [],
        }
    )
    assert result["ok"] is True
    listed = news_events_list({})
    assert listed["n"] == 1
    assert listed["events"][0]["canonical_title_norm"] == "国会通过国家预算"
    with pytest.raises(CardError) as caught:
        news_daily_run(
            {
                "now": "2026-12-30T12:00:00Z",
                "items": [
                    {
                        "title": "!!!",
                        "date": "2026-12-30",
                        "primary_source": "desk",
                        "wording": "punctuation only",
                    }
                ],
                "fixtures": [],
            }
        )
    assert caught.value.code == "AZNEWS_EVENT"
    assert news_events_list({})["n"] == 1


def test_r3_origin_window_and_extra_keys(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("FOURDMAP_AZNEWS_DB", str(tmp_path / "keys.sqlite"))
    monkeypatch.setenv("FOURDMAP_LATTICE", str(tmp_path / "lattice.json"))
    reset_aznews_daily_store()
    good = _good_import_event()
    bad_origin = dict(good)
    bad_origin["origin"] = ["live"]
    with pytest.raises(CardError) as origin_err:
        news_events_import({"events": [bad_origin]})
    assert origin_err.value.code == "AZNEWS_ORIGIN"
    reversed_window = dict(good)
    reversed_window["window"] = {"start": "2026-12-29", "end": "2026-12-22", "week": 1}
    with pytest.raises(CardError):
        news_events_import({"events": [reversed_window]})
    empty_window = dict(good)
    empty_window["window"] = {"start": "2026-12-22", "end": "2026-12-22", "week": 1}
    with pytest.raises(CardError):
        news_events_import({"events": [empty_window]})
    outside = dict(good)
    outside["event_date"] = "2026-12-21"
    outside["event_id"] = __import__("fourdmap.aznews_daily", fromlist=["event_id_for"]).event_id_for(
        "2026-12-21", outside["canonical_title_norm"], outside["primary_source"]
    )
    with pytest.raises(CardError) as outside_err:
        news_events_import({"events": [outside]})
    assert outside_err.value.code == "AZNEWS_WINDOW"
    extra = dict(good)
    extra["note"] = "unexpected"
    with pytest.raises(CardError) as extra_err:
        news_events_import({"events": [extra]})
    assert extra_err.value.code == "AZNEWS_ITEM"
    httpd = make_server(port=0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    port = httpd.server_address[1]
    try:
        status, body = _post(
            port,
            "/v1/news_events_import",
            json.dumps({"events": [bad_origin]}).encode("utf-8"),
            {"Content-Type": "application/json"},
        )
        assert status == 400
        assert body.get("ok") is False
        assert "TypeError" not in json.dumps(body)
    finally:
        httpd.shutdown()
        httpd.server_close()
    assert news_events_list({})["n"] == 0


def test_r4_news_sync_projects_runtime_envelope(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("FOURDMAP_AZNEWS_DB", str(tmp_path / "sync-env.sqlite"))
    reset_aznews_daily_store()
    runtime_event = dict(_good_import_event())
    runtime_event.update(
        {
            "kind": "aznews-daily-event",
            "tokens": ["parliament", "budget"],
            "issue_ids": ["iss-demo"],
            "issue_links": [{"issue_id": "iss-demo", "relation": "related_context"}],
        }
    )
    synced = sync_from_runtime(
        "https://aziel-runtime.vibelock.workers.dev",
        payload={"events_response": {"events": [runtime_event]}, "lattice_response": {"points": []}},
    )
    assert synced["ok"] is True
    assert synced["imported"] == 1
    listed = news_events_list({})
    assert listed["n"] == 1
    assert "kind" not in listed["events"][0]
    unknown = dict(runtime_event)
    unknown["mystery"] = True
    with pytest.raises(CardError) as caught:
        sync_from_runtime(
            "https://aziel-runtime.vibelock.workers.dev",
            payload={"events_response": {"events": [unknown]}, "lattice_response": {"points": []}},
        )
    assert caught.value.code == "AZNEWS_ITEM"
    with pytest.raises(CardError) as direct:
        news_events_import({"events": [runtime_event]})
    assert direct.value.code == "AZNEWS_ITEM"


def test_r4_unicode_title_norm_and_event_ids() -> None:
    from fourdmap.aznews_daily import canonical_title_norm, event_id_for

    assert canonical_title_norm("Parliament passes national budget") == "parliament passes national budget"
    assert golden_event_id() == GOLDEN_EVENT_ID
    assert canonical_title_norm("Café society election") == "café society election"
    assert canonical_title_norm("国会通过国家预算") == "国会通过国家预算"
    assert canonical_title_norm("हिन्दी समाचार") == "हिन्दी समाचार"
    cafe_id = event_id_for("2026-12-22", "café society election", "reuters")
    cjk_id = event_id_for("2026-12-22", "国会通过国家预算", "reuters")
    hindi_id = event_id_for("2026-12-22", "हिन्दी समाचार", "reuters")
    assert cafe_id == "ev-cd736477b0887265"
    assert cjk_id == "ev-d8e9b3609a90210e"
    assert hindi_id == "ev-631cfaa16e1cf2a9"
    cafe = build_event(
        {
            "title": "Café society election",
            "date": "2026-12-22",
            "primary_source": "reuters",
            "wording": "Café society election coverage.",
        },
        origin="backfill",
        window=week_window("2026-12-29", 1),
        recorded_at="2026-12-29T12:00:00Z",
    )
    assert cafe["canonical_title_norm"] == "café society election"
    assert cafe["event_id"] == cafe_id


def test_r4_live_origin_requires_week_zero() -> None:
    live = build_event(
        {
            "title": "Parliament passes national budget",
            "date": "2026-12-29",
            "primary_source": "reuters",
            "wording": "The national parliament passed a federal budget.",
        },
        origin="live",
        window=live_window("2026-12-29"),
        recorded_at="2026-12-29T12:00:00Z",
    )
    bad = dict(live)
    bad["window"] = {"start": "2026-12-22", "end": "2026-12-29", "week": 1}
    with pytest.raises(CardError) as caught:
        validate_imported_event(bad)
    assert caught.value.code == "AZNEWS_WINDOW"
    backfill = dict(_good_import_event())
    backfill["window"] = {"start": "2026-12-29", "end": "2026-12-30", "week": 0}
    with pytest.raises(CardError) as backfill_err:
        validate_imported_event(backfill)
    assert backfill_err.value.code == "AZNEWS_WINDOW"
