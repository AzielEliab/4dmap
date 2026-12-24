"""Workbench 2.0 security regressions for AuditBot P2/P3. Author: Aziel Eliab only."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from fourdmap.card import CardError
from fourdmap.server import make_server
from fourdmap.workbench.catalog import ui_load, ui_query, ui_save
from fourdmap.workbench.workspace import (
    default_workspace,
    load_workspace,
    save_workspace,
    validate_workspace,
    validate_workspace_id,
)


def _serve(tmp_path, monkeypatch):
    monkeypatch.setenv("FOURDMAP_LATTICE", str(tmp_path / "lattice.json"))
    monkeypatch.setenv("FOURDMAP_WORKSPACES", str(tmp_path / "ws"))
    httpd = make_server(port=0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd, thread, httpd.server_address[1]


def _post(port, path, body, headers):
    req = Request(
        f"http://127.0.0.1:{port}{path}",
        data=body if isinstance(body, bytes) else json.dumps(body).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urlopen(req) as response:
            return response.status, json.loads(response.read().decode("utf-8")), dict(response.headers)
    except HTTPError as err:
        raw = err.read().decode("utf-8")
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            payload = {"raw": raw}
        return err.code, payload, dict(err.headers)


def test_workspace_id_rejects_path_traversal() -> None:
    for bad in ("../../../../tmp/pwn", "../victim", "/tmp/abs", "a/b", "id.json", "", "x" * 65, "has space"):
        with pytest.raises(CardError) as caught:
            validate_workspace_id(bad)
        assert caught.value.code == "WORKSPACE_ID_INVALID"
    assert validate_workspace_id("ok_ID-9") == "ok_ID-9"


def test_save_load_reject_traversal_ids(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("FOURDMAP_WORKSPACES", str(tmp_path / "ws"))
    ws = default_workspace()
    ws["workspace_id"] = "../../../../tmp/pwn"
    with pytest.raises(CardError) as caught:
        save_workspace(ws)
    assert caught.value.code == "WORKSPACE_ID_INVALID"
    with pytest.raises(CardError) as caught:
        load_workspace("../victim")
    assert caught.value.code == "WORKSPACE_ID_INVALID"
    with pytest.raises(CardError) as caught:
        ui_load({"workspace_id": "/tmp/abs"})
    assert caught.value.code == "WORKSPACE_ID_INVALID"


def test_symlink_inside_workspace_folder_refused(tmp_path, monkeypatch) -> None:
    folder = tmp_path / "ws"
    folder.mkdir()
    monkeypatch.setenv("FOURDMAP_WORKSPACES", str(folder))
    victim = tmp_path / "victim.json"
    victim.write_text("{}", encoding="utf-8")
    link = folder / "safeid.json"
    link.symlink_to(victim)
    with pytest.raises(CardError) as caught:
        load_workspace("safeid")
    assert caught.value.code == "WORKSPACE_PATH_REFUSE"
    ws = default_workspace()
    ws["workspace_id"] = "safeid"
    with pytest.raises(CardError) as caught:
        save_workspace(ws)
    assert caught.value.code == "WORKSPACE_PATH_REFUSE"
    assert victim.read_text(encoding="utf-8") == "{}"


def test_audit_mode_refuses_save_and_read_only_false() -> None:
    ws = default_workspace(mode="audit")
    assert ws["read_only"] is True
    with pytest.raises(CardError) as caught:
        save_workspace(ws)
    assert caught.value.code == "WORKSPACE_READ_ONLY"
    bad = default_workspace(mode="audit")
    bad["read_only"] = False
    with pytest.raises(CardError) as caught:
        validate_workspace(bad)
    assert caught.value.code == "WORKSPACE_READ_ONLY"


def test_workspace_size_cap_and_quota(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("FOURDMAP_WORKSPACES", str(tmp_path / "ws"))
    ws = default_workspace()
    ws["filters"] = {"blob": "x" * (600 * 1024)}
    with pytest.raises(CardError) as caught:
        save_workspace(ws)
    assert caught.value.code == "WORKSPACE_TOO_LARGE"
    folder = tmp_path / "ws"
    folder.mkdir()
    for i in range(256):
        (folder / f"id{i:03d}.json").write_text("{}", encoding="utf-8")
    fresh = default_workspace()
    with pytest.raises(CardError) as caught:
        save_workspace(fresh)
    assert caught.value.code == "WORKSPACE_QUOTA"
    overwrite = default_workspace()
    overwrite["workspace_id"] = "id000"
    saved = save_workspace(overwrite)
    assert saved["ok"] is True


def test_ui_query_typed_validation() -> None:
    with pytest.raises(CardError) as caught:
        ui_query({"generation": True, "snapshot_root": "genesis", "t": "1914"})
    assert caught.value.code == "UI_GENERATION_INVALID"
    with pytest.raises(CardError) as caught:
        ui_query({"year": "1914"})
    assert caught.value.code == "UI_YEAR_INVALID"
    with pytest.raises(CardError) as caught:
        ui_query({"requested_layers": "CIV-01"})
    assert caught.value.code == "UI_LAYERS_INVALID"
    ok = ui_query({"year": 1914, "requested_layers": ["CIV-01"], "view": "V01"})
    assert ok["ok"] is True
    assert ok["queried_layers"] == ["CIV-01"]


def test_ui_post_hardening_and_security_headers(tmp_path, monkeypatch) -> None:
    httpd, thread, port = _serve(tmp_path, monkeypatch)
    try:
        with urlopen(f"http://127.0.0.1:{port}/") as response:
            headers = {k.lower(): v for k, v in response.headers.items()}
            assert headers.get("x-content-type-options") == "nosniff"
            assert headers.get("x-frame-options") == "DENY"
            csp = headers.get("content-security-policy") or ""
            assert "frame-ancestors 'none'" in csp
            assert "default-src 'self'" in csp

        status, payload, _ = _post(
            port,
            "/v1/ui/query",
            {"view": "V01", "year": 1914},
            {"Content-Type": "application/json"},
        )
        assert status == 200
        assert payload["ok"] is True

        status, payload, _ = _post(
            port,
            "/v1/ui/query",
            {"view": "V01"},
            {"Content-Type": "text/plain"},
        )
        assert status == 415
        assert payload["code"] == "UI_CONTENT_TYPE"

        status, payload, _ = _post(
            port,
            "/v1/ui/query",
            {"view": "V01"},
            {"Content-Type": "application/json", "Origin": "http://evil.example"},
        )
        assert status == 403
        assert payload["code"] == "UI_ORIGIN_REFUSE"

        status, payload, _ = _post(
            port,
            "/v1/ui/query",
            {"view": "V01"},
            {"Content-Type": "application/json", "Host": "evil.example"},
        )
        assert status == 403
        assert payload["code"] == "UI_HOST_REFUSE"

        huge = b'{"pad":"' + (b"a" * (1024 * 1024 + 10)) + b'"}'
        status, payload, _ = _post(
            port,
            "/v1/ui/query",
            huge,
            {"Content-Type": "application/json", "Content-Length": str(len(huge))},
        )
        assert status == 413
        assert payload["code"] == "UI_BODY_TOO_LARGE"

        status, payload, _ = _post(
            port,
            "/v1/ui/save",
            {"workspace": default_workspace()},
            {"Content-Type": "application/json; charset=utf-8", "Origin": f"http://127.0.0.1:{port}"},
        )
        assert status == 200
        assert payload["ok"] is True
    finally:
        httpd.shutdown()
        thread.join(timeout=2)


def test_workbench_js_uses_textcontent_not_innerhtml_interpolation() -> None:
    js = Path(__file__).resolve().parents[2] / "fourdmap" / "static" / "workbench.js"
    text = js.read_text(encoding="utf-8")
    assert "tbody.innerHTML" not in text
    assert "td.textContent" in text
    assert "saveBtn.disabled = mode === \"audit\"" in text
