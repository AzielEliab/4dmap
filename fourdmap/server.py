"""Loopback-only 4DMap workbench. Binds 127.0.0.1. No telemetry."""

from __future__ import annotations

import sys

import os

import errno

import base64
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .anomalies import list_anomalies
from .card import CardError
from .chainfile import load_cards, save_cards
from .data_layers import evaluate_layers_at_epoch, list_phase1_catalog
from .viewer import viewer_config
from .earth import describe_frame
from .features import list_features, list_subsurface
from .layers import fetch_satellite, fetch_topography, lidar_lookup, street_lookup
from .ling import collect_corpus, propose
from .names import border_note, era_label, label_cards
from .ops import dispatch
from .pattern import pattern_matrix
from .scope import AUTHOR, DEFAULT_PORT, LIVE_OPS, LOOPBACK, __version__
from .shadowlinks import load_shadow_links
from .uploads import list_uploads, log_upload
from .workbench.catalog import UI_OPS, dispatch_ui, ui_catalog, ui_registry

STATIC = Path(__file__).resolve().parent / "static"
UI_POST_MAX_BYTES = 1 * 1024 * 1024
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; connect-src 'self'; worker-src 'self'; "
        "frame-ancestors 'none'; base-uri 'self'; object-src 'none'"
    ),
}
_STATIC_TYPES = {
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".geojson": "application/geo+json; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".txt": "text/plain; charset=utf-8",
}


# --- Port fallback (ARCH-001 port collisions) ---------------------------------
# The documented default port stays the first try. When the caller did not pick a
# port and the default is taken (EADDRINUSE on bind), bind the next free port in
# default..default+PORT_FALLBACK_SPAN directly (no connect_ex probe). An explicit
# --port never moves: it fails with an accurate "already in use" message.
PORT_FALLBACK_SPAN = 20


def port_in_use(exc: OSError) -> bool:
    return exc.errno == errno.EADDRINUSE or getattr(exc, "winerror", None) == 10048


def bind_with_fallback(factory, host: str, port: int, fallback: bool):
    """Call factory(host, candidate) which binds; return (server, bound_port).

    factory must raise OSError (or the app's own bind error) when the port is taken.
    """
    port = int(port)
    if not fallback or port <= 0:
        return factory(host, port), port
    last_exc: OSError | None = None
    for candidate in range(port, min(port + PORT_FALLBACK_SPAN, 65535) + 1):
        try:
            return factory(host, candidate), candidate
        except OSError as exc:
            if not port_in_use(exc):
                raise
            last_exc = exc
    raise OSError(
        errno.EADDRINUSE,
        f"no free port in {port}-{min(port + PORT_FALLBACK_SPAN, 65535)} ({last_exc})",
    )


def cli_port_choice(port, default_port: int, argv=None, env_names=()):
    """Return (port, fallback). fallback is False when --port (or a port env var) was given."""
    # argv=None means the process arguments; pass the argv that argparse parsed.
    args = list(sys.argv[1:] if argv is None else argv)
    if any(a == "--port" or a.startswith("--port=") for a in args):
        return (default_port if port is None else int(port)), False
    for name in env_names:
        raw = (os.environ.get(name) or "").strip()
        if raw:
            try:
                return int(raw), False
            except ValueError:
                raise ValueError(f"{name} must be an integer port (got {raw!r}).") from None
    return (default_port if port is None else int(port)), True
# --- end port fallback --------------------------------------------------------


def make_server(

host: str = LOOPBACK, port: int = DEFAULT_PORT) -> ThreadingHTTPServer:
    if host not in {"127.0.0.1", "localhost", LOOPBACK}:
        raise ValueError("4dmap ui binds loopback only")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args) -> None:  # noqa: A003
            return

        def _send(self, status: int, body: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "private, no-store")
            self.send_header("Content-Length", str(len(body)))
            for key, value in SECURITY_HEADERS.items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)

        def _bound_port(self) -> int:
            return int(self.server.server_address[1])

        def _ui_post_guard(self) -> tuple[int, dict] | None:
            port = self._bound_port()
            host = (self.headers.get("Host") or "").strip().lower()
            allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}
            if host not in allowed_hosts:
                return 403, {"ok": False, "refused": True, "code": "UI_HOST_REFUSE", "message": "Host must be loopback for this server port"}
            origin = self.headers.get("Origin")
            if origin:
                allowed_origins = {
                    f"http://127.0.0.1:{port}",
                    f"http://localhost:{port}",
                    f"http://[::1]:{port}",
                }
                if origin.strip().rstrip("/") not in allowed_origins:
                    return 403, {"ok": False, "refused": True, "code": "UI_ORIGIN_REFUSE", "message": "Origin must be loopback for this server port"}
            ctype = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            if ctype != "application/json":
                return 415, {"ok": False, "refused": True, "code": "UI_CONTENT_TYPE", "message": "Content-Type must be application/json"}
            raw_len = self.headers.get("Content-Length")
            try:
                length = int(raw_len or "0")
            except ValueError:
                return 400, {"ok": False, "refused": True, "code": "UI_LENGTH_INVALID", "message": "Content-Length must be an integer"}
            if length > UI_POST_MAX_BYTES:
                return 413, {"ok": False, "refused": True, "code": "UI_BODY_TOO_LARGE", "message": "UI POST body exceeds 1 MiB"}
            return None

        def _json(self, status: int, result: dict) -> None:
            self._send(status, json.dumps(result, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def _static_file(self, path: str) -> None:
            rel = path[len("/static/") :]
            if not rel or ".." in rel.split("/"):
                self._send(404, b'{"error":"not found"}', "application/json; charset=utf-8")
                return
            root = STATIC.resolve()
            file = (root / rel).resolve()
            if not str(file).startswith(str(root)) or not file.is_file():
                self._send(404, b'{"error":"not found"}', "application/json; charset=utf-8")
                return
            ctype = _STATIC_TYPES.get(file.suffix.lower(), "application/octet-stream")
            self._send(200, file.read_bytes(), ctype)

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            path = parsed.path
            if path in {"/", "/index.html"}:
                html = (STATIC / "index.html").read_bytes()
                self._send(200, html, "text/html; charset=utf-8")
                return
            if path.startswith("/static/"):
                self._static_file(path)
                return
            if path == "/v1/shadow_links":
                result = load_shadow_links()
                status = 200 if result.get("ok") else 400
                self._json(status, result)
                return
            if path == "/v1/uploads":
                try:
                    rows = list_uploads()
                except CardError as err:
                    self._json(400, err.as_dict())
                    return
                self._json(200, {"ok": True, "op": "uploads", "uploads": rows, "n": len(rows)})
                return
            if path == "/v1/layers/catalog":
                qs = parse_qs(parsed.query)
                include_held = (qs.get("include_held") or ["true"])[0].lower() != "false"
                include_nc = (qs.get("include_non_commercial") or ["false"])[0].lower() == "true"
                self._json(200, list_phase1_catalog(include_held=include_held, include_non_commercial=include_nc))
                return
            if path == "/v1/layers/epoch":
                qs = parse_qs(parsed.query)
                epoch = (qs.get("epoch") or ["1914"])[0]
                raw_layers = (qs.get("layers") or [""])[0]
                layer_ids = [s.strip() for s in raw_layers.split(",") if s.strip()] or None
                try:
                    self._json(200, evaluate_layers_at_epoch(epoch, layer_ids=layer_ids))
                except CardError as err:
                    self._json(400, err.as_dict())
                return
            if path == "/v1/viewer/config":
                qs = parse_qs(parsed.query)
                pref = (qs.get("preference") or ["auto"])[0]
                ua = self.headers.get("User-Agent", "")
                vw_raw = (qs.get("viewport_width") or [""])[0]
                vw = int(vw_raw) if vw_raw.isdigit() else None
                coarse = (qs.get("coarse_pointer") or ["false"])[0].lower() == "true"
                touch_raw = (qs.get("max_touch_points") or ["0"])[0]
                touch = int(touch_raw) if touch_raw.isdigit() else 0
                self._json(
                    200,
                    viewer_config(
                        pref,
                        user_agent=ua,
                        viewport_width=vw,
                        coarse_pointer=coarse,
                        max_touch_points=touch,
                    ),
                )
                return
            if path == "/v1/layers/frame":
                qs = parse_qs(parsed.query)
                year = (qs.get("year") or ["1914"])[0]
                layer = (qs.get("layer") or ["satellite"])[0]
                product = (qs.get("product") or [""])[0]
                day = (qs.get("day") or [""])[0]
                self._json(200, {"ok": True, **describe_frame(layer, year, product or None, day or None)})
                return
            if path == "/v1/places/era":
                qs = parse_qs(parsed.query)
                year = (qs.get("year") or ["1914"])[0]
                if (qs.get("lat") or [""])[0] and (qs.get("lon") or [""])[0]:
                    try:
                        lat = float((qs.get("lat") or [""])[0])
                        lon = float((qs.get("lon") or [""])[0])
                    except ValueError:
                        self._json(400, {"ok": False, "message": "Latitude and longitude must be numbers."})
                        return
                    place = (qs.get("place") or [""])[0]
                    self._json(200, era_label(lat, lon, year, place))
                    return
                self._json(200, {"ok": True, "year": year, "pins": label_cards(load_cards(), year), "source": "aourednik/historical-basemaps"})
                return
            if path == "/v1/borders":
                qs = parse_qs(parsed.query)
                year = (qs.get("year") or ["1914"])[0]
                self._json(200, border_note(year))
                return
            if path == "/v1/anomalies":
                qs = parse_qs(parsed.query)
                year = (qs.get("year") or ["1914"])[0]
                types = (qs.get("types") or [""])[0]
                self._json(200, list_anomalies(year, types))
                return
            if path == "/v1/features":
                qs = parse_qs(parsed.query)
                year = (qs.get("year") or ["1914"])[0]
                types = (qs.get("types") or [""])[0]
                self._json(200, list_features(year, types, load_cards()))
                return
            if path == "/v1/subsurface":
                qs = parse_qs(parsed.query)
                year = (qs.get("year") or ["1914"])[0]
                types = (qs.get("types") or [""])[0]
                lat_text = (qs.get("lat") or [""])[0]
                lon_text = (qs.get("lon") or [""])[0]
                lat = lon = None
                if lat_text or lon_text:
                    try:
                        lat = float(lat_text)
                        lon = float(lon_text)
                    except ValueError:
                        self._json(400, {"ok": False, "message": "Latitude and longitude must be numbers."})
                        return
                self._json(200, list_subsurface(year, types, lat, lon, cards=load_cards()))
                return
            if path == "/v1/pattern":
                links = load_shadow_links()
                matrix = pattern_matrix(load_cards(), links.get("links") if isinstance(links, dict) else None)
                self._json(200, matrix)
                return
            if path == "/v1/corpus":
                self._json(200, collect_corpus(load_cards(), public=True))
                return
            if path == "/v1/tiles/topography":
                qs = parse_qs(parsed.query)
                year_text = (qs.get("year") or [""])[0]
                year = int(year_text) if year_text.isdigit() else None
                fetched = fetch_topography(year)
                if not fetched.get("available"):
                    fetched.pop("body", None)
                    self._json(502, fetched)
                    return
                self._send(200, fetched["body"], fetched.get("content_type") or "image/jpeg")
                return
            if path == "/v1/tiles/satellite":
                qs = parse_qs(parsed.query)
                year_text = (qs.get("year") or [""])[0]
                day = (qs.get("day") or [""])[0]
                year = int(year_text) if year_text.isdigit() else None
                fetched = fetch_satellite(year, day or None)
                if not fetched.get("available"):
                    fetched.pop("body", None)
                    frame = describe_frame("satellite", year or 1914, day=day or None) if year or day else {}
                    fetched.setdefault("note", frame.get("note"))
                    fetched.setdefault("frame_year", frame.get("frame_year"))
                    self._json(502, fetched)
                    return
                self._send(200, fetched["body"], fetched.get("content_type") or "image/jpeg")
                return
            if path in {"/v1/tiles/street", "/v1/tiles/lidar"}:
                qs = parse_qs(parsed.query)
                try:
                    lat = float((qs.get("lat") or [""])[0])
                    lon = float((qs.get("lon") or [""])[0])
                except ValueError:
                    message = "not available here" if path.endswith("street") else "no LiDAR here"
                    self._json(200, {"ok": True, "available": False, "message": message, "reason": "A pin anchor is required."})
                    return
                result = street_lookup(lat, lon) if path.endswith("street") else lidar_lookup(lat, lon)
                if path.endswith("lidar"):
                    year_text = (qs.get("year") or ["1914"])[0]
                    frame = describe_frame("lidar", year_text)
                    result["era_note"] = frame["note"]
                    result["source"] = frame["source"]
                    result["message"] = f"{frame['note']} {result.get('message') or ''}".strip()
                self._json(200, result)
                return
            if path in {"/v1/ui/registry", "/v1/ui_registry"}:
                self._json(200, ui_registry())
                return
            if path in {"/v1/ui/catalog", "/v1/ui_catalog"}:
                qs = parse_qs(parsed.query)
                payload = {
                    "q": (qs.get("q") or [""])[0],
                    "theme": (qs.get("theme") or ["aziel_dark"])[0],
                    "year": int((qs.get("year") or ["1914"])[0]) if str((qs.get("year") or ["1914"])[0]).lstrip("-").isdigit() else 1914,
                    "offline": (qs.get("offline") or ["false"])[0].lower() == "true",
                }
                self._json(200, ui_catalog(payload))
                return
            if path == "/v1/aznews/events":
                qs = parse_qs(parsed.query)
                payload = {key: (qs.get(key) or [""])[0] for key in ("sort", "min_impact", "max_impact", "origin", "category", "issue_id", "issue", "week")}
                payload = {key: value for key, value in payload.items() if value not in (None, "")}
                try:
                    from .aznews_daily import news_events_list

                    self._json(200, news_events_list(payload))
                except CardError as err:
                    self._json(400, err.as_dict())
                except (TypeError, ValueError, KeyError):
                    self._json(400, {"ok": False, "refused": True, "code": "AZNEWS_QUERY", "message": "news event query is malformed"})
                return
            if path == "/v1/aznews/backfill":
                try:
                    from .aznews_daily import news_backfill_status

                    self._json(200, news_backfill_status())
                except CardError as err:
                    self._json(400, err.as_dict())
                return
            if path == "/v1/aznews/issues":
                try:
                    from .aznews_daily import news_issues_list

                    self._json(200, news_issues_list())
                except CardError as err:
                    self._json(400, err.as_dict())
                return
            if path == "/v1/health":
                payload = {
                    "ok": True,
                    "product": "4dmap",
                    "version": __version__,
                    "author": AUTHOR,
                    "loopback": True,
                    "ops": list(LIVE_OPS),
                    "domains_are_doors": False,
                    "role": "inspection",
                }
                self._json(200, payload)
                return
            self._send(404, b'{"error":"not found"}', "application/json; charset=utf-8")

        def do_POST(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            if path.startswith("/v1/"):
                blocked = self._ui_post_guard()
                if blocked:
                    self._json(blocked[0], blocked[1])
                    return
            length = int(self.headers.get("Content-Length") or "0")
            if path.startswith("/v1/ui") and length > UI_POST_MAX_BYTES:
                self._json(413, {"ok": False, "refused": True, "code": "UI_BODY_TOO_LARGE", "message": "UI POST body exceeds 1 MiB"})
                return
            raw = self.rfile.read(length) if length else b"{}"
            if path.startswith("/v1/ui") and len(raw) > UI_POST_MAX_BYTES:
                self._json(413, {"ok": False, "refused": True, "code": "UI_BODY_TOO_LARGE", "message": "UI POST body exceeds 1 MiB"})
                return
            op_guess = path[4:].strip("/") if path.startswith("/v1/") else ""
            try:
                text = raw.decode("utf-8") or "{}"
                if op_guess.startswith("azconsequence_"):
                    from .azconsequence import MAX_CHAIN_FILE_BYTES, MAX_JSON_BYTES, parse_json

                    limit = MAX_CHAIN_FILE_BYTES if op_guess == "azconsequence_import" else MAX_JSON_BYTES
                    body = parse_json(text, max_bytes=limit)
                else:
                    body = json.loads(text)
            except CardError as err:
                self._json(400, err.as_dict())
                return
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._send(400, b'{"error":"JSON body required"}', "application/json")
                return
            if not isinstance(body, dict):
                self._send(400, b'{"error":"JSON object required"}', "application/json")
                return
            if path == "/v1/upload":
                self._upload(body)
                return
            if path.startswith("/v1/ui"):
                op = path[4:].strip("/").replace("/", ".")
                if op in {"ui.registry", "ui_registry"}:
                    self._json(200, ui_registry(body))
                    return
                if op in {"ui.catalog", "ui_catalog"}:
                    self._json(200, ui_catalog(body))
                    return
                try:
                    self._json(200, dispatch_ui(op, body.get("payload") or body))
                except CardError as err:
                    self._json(400, err.as_dict())
                except Exception as err:  # noqa: BLE001 — fail closed, keep the workbench up
                    self._json(400, {"ok": False, "refused": True, "code": "UI_QUERY_FAIL", "message": str(err)})
                return
            if not path.startswith("/v1/"):
                self._send(404, b'{"error":"not found"}', "application/json")
                return
            op = path[4:].strip("/")
            explicit = "cards" in body and body.get("cards") is not None
            try:
                cards = body.get("cards") if explicit else load_cards()
                if cards is None:
                    cards = []
                payload = body.get("payload") or body
                if str(op).startswith("azconsequence_"):
                    from .azconsequence import durable_run

                    result = durable_run(op, payload, cards)
                else:
                    result = dispatch(op, payload, cards)
                if not explicit:
                    merged = list(cards)
                    seen = {card.get("h") for card in merged}
                    fresh = result.get("card")
                    if isinstance(fresh, dict) and fresh.get("h") not in seen:
                        merged.append(fresh)
                        seen.add(fresh.get("h"))
                    if op == "card_import":
                        for card in result.get("cards") or []:
                            if isinstance(card, dict) and card.get("h") not in seen:
                                merged.append(card)
                                seen.add(card.get("h"))
                    path_written = save_cards(merged)
                    result["cards_out"] = merged
                    result["lattice_file"] = str(path_written)
                self._json(200, result)
            except CardError as err:
                self._json(400, err.as_dict())

        def _upload(self, body: dict) -> None:
            encoded = body.get("content_b64") or ""
            try:
                content = base64.b64decode(str(encoded), validate=True)
            except (ValueError, TypeError):
                self._json(400, {"ok": False, "refused": True, "code": "UPLOAD_REFUSE", "message": "upload content_b64 is not base64"})
                return
            try:
                entry = log_upload(str(body.get("name") or "upload"), content)
            except CardError as err:
                self._json(400, err.as_dict())
                return
            candidates: list = []
            try:
                text = content.decode("utf-8")
            except UnicodeDecodeError:
                text = ""
            if text.strip():
                candidates = propose(text, source="upload", name=entry["name"], cards=load_cards()).get("candidates") or []
            self._json(200, {"ok": True, "op": "upload", "upload": entry, "candidates": candidates})

    return ThreadingHTTPServer((host, port), Handler)


def serve(host: str = LOOPBACK, port: int = DEFAULT_PORT, *, fallback: bool = False) -> None:
    requested_port = port
    httpd, _bound = bind_with_fallback(
        lambda h, p: make_server(host=h, port=p), host, port, fallback
    )
    port = int(httpd.server_address[1])
    if port != int(requested_port):
        print(
            f"Port {requested_port} is already in use (by 4DMap or another local app); "
            f"using port {port} instead."
        )
    print(f"Open http://{host}:{port}/")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        httpd.shutdown()
