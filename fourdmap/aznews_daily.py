"""AZNEWS-DAILY-1.0: daily live news tracking and backwards weekly pinning.

Impact is an integer 1..5. Evidence ``score`` stays a separate field.
JCS-hashed documents refuse floats. Historical events do not require images
or exact coordinates. Current-issue links use relation ``related_context``
and never claim causation.

Author: Aziel Eliab only.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import unicodedata
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

from .card import CardError, make_card, scan_identity
from .cross_lattice import cite_legacy_card, verify_cross_point
from .jcs import jcs_bytes, jcs_dumps
from .pattern_mesh.registry import DOMAINS
from .rfc3339 import validate_recorded_at
from .scope import AUTHOR, GENESIS_PREV, PI_EMPTY, PIN_FRAME_KIND

SPEC = "AZNEWS-DAILY-1.0"
CLASSIFIER_VERSION = "AZNEWS-IMPACT-1.0"
ENV_DB = "FOURDMAP_AZNEWS_DB"
ENV_NOW = "FOURDMAP_AZNEWS_NOW"
ENV_NETWORK = "FOURDMAP_AZNEWS_NETWORK"
MAJOR_IMPACT = 3
ISSUE_BOUND = 32
USER_AGENT = "Mozilla/5.0"
IMPACT_LABELS = {
    1: "minor",
    2: "local",
    3: "national",
    4: "multinational",
    5: "global",
}
DOMAIN_CODES = tuple(code for code, _label in DOMAINS)
DOMAIN_SET = frozenset(DOMAIN_CODES)

# Keyword tables are part of AZNEWS-IMPACT-1.0. Matching is whole-token or
# phrase containment on the normalized haystack. Order does not affect output.
DOMAIN_KEYWORDS: dict[str, tuple[str, ...]] = {
    "CIV": (
        "election", "parliament", "congress", "government", "treaty", "diplomacy",
        "war", "coup", "president", "minister", "sanction", "united nations",
        "nato", "legislation", "cabinet", "referendum",
    ),
    "ECO": (
        "market", "inflation", "tariff", "trade", "currency", "bank", "gdp",
        "recession", "stock", "debt", "unemployment", "budget",
    ),
    "AGR": (
        "famine", "crop", "harvest", "livestock", "agriculture", "food security",
        "irrigation",
    ),
    "HLT": (
        "pandemic", "epidemic", "outbreak", "vaccine", "hospital", "disease",
        "public health", "mortality",
    ),
    "SOC": (
        "protest", "migration", "religion", "education", "refugee", "culture",
        "demographic",
    ),
    "SAF": (
        "terror", "crime", "shooting", "police", "unrest", "riot",
        "assassination", "corruption",
    ),
    "TRN": (
        "airport", "railway", "shipping", "highway", "infrastructure", "outage",
        "transit",
    ),
    "ENV": (
        "earthquake", "hurricane", "flood", "wildfire", "climate", "tsunami",
        "cyclone", "volcano", "drought", "disaster",
    ),
    "AST": ("eclipse", "meteor", "solar", "nasa", "space", "asteroid"),
    "BIO": ("extinction", "species", "pathogen", "wildlife", "biodiversity"),
    "PSY": ("panic", "sentiment", "trauma", "morale"),
    "INF": ("cyber", "hack", "leak", "media", "internet", "broadcast"),
    "INS": ("alliance", "corporation", "humanitarian", "institution", "ngo"),
    "PHY": ("tectonic", "sea level", "glacier", "geomagnetic", "groundwater"),
    "IND": ("factory", "mining", "manufacturing", "industrial"),
    "ARC": ("archaeological", "excavation", "artifact", "heritage"),
}

SCOPE_GLOBAL = (
    "worldwide", "globally", "global", "world war", "pandemic",
    "historic inflection", "united nations", "planet",
)
SCOPE_MULTI = (
    "multinational", "nato", "european union", "g7", "g20",
    "several countries", "cross-border", "systemic", "cross border",
)
SCOPE_NATIONAL = (
    "nationwide", "national", "parliament", "congress", "federal",
    "countrywide", "legislature",
)
SCOPE_LOCAL = (
    "city", "municipal", "regional", "province", "county", "neighborhood",
    "local",
)
SCOPE_MINOR = ("routine", "scheduled", "briefing", "local meeting", "notice")
BLACK_SWAN = (
    "unprecedented", "black swan", "first time in", "unexpected collapse",
    "sudden", "never before",
)
STOPWORDS = frozenset(
    {
        "about", "after", "again", "against", "being", "could", "their",
        "there", "these", "those", "through", "under", "until", "where",
        "which", "while", "would", "from", "have", "this", "that", "with",
        "were", "will", "into", "over", "than", "then", "them", "they",
        "been", "also", "more", "most", "some", "such", "only", "other",
        "news", "says", "said", "report",
    }
)
_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
_DECIMAL_RE = re.compile(r"^-?(?:0|[1-9]\d*)(?:\.\d+)?$")
_TOKEN_RE = re.compile(r"[a-z0-9]{4,}")
RUNTIME_ENVELOPE_KEYS = frozenset({"kind", "tokens", "issue_ids", "issue_links"})
EVENT_KEYS = frozenset(
    {
        "spec",
        "event_id",
        "origin",
        "event_date",
        "recorded_at",
        "impact",
        "impact_label",
        "impact_reasons",
        "categories",
        "classifier_version",
        "window",
        "sources",
        "place",
        "geo",
        "title",
        "canonical_title_norm",
        "primary_source",
        "score",
    }
)

GOLDEN_EVENT_INPUT = {
    "event_date": "2026-12-22",
    "canonical_title_norm": "parliament passes national budget",
    "primary_source": "reuters",
}

_STORE: "AznewsStore | None" = None


def aznews_db_path() -> str:
    override = os.environ.get(ENV_DB)
    if override:
        return override
    return str(Path.home() / ".4dmap" / "aznews.sqlite")


def reset_aznews_daily_store() -> None:
    global _STORE
    if _STORE is not None:
        try:
            _STORE.close()
        except Exception:
            pass
    _STORE = None


def daily_store() -> "AznewsStore":
    global _STORE
    path = aznews_db_path()
    if _STORE is None or _STORE.path != path:
        reset_aznews_daily_store()
        _STORE = AznewsStore(path)
    return _STORE


def _utc_now(payload: dict[str, Any] | None = None) -> datetime:
    payload = payload or {}
    raw = payload.get("now") or os.environ.get(ENV_NOW)
    if raw:
        text = str(raw).strip()
        if text.endswith("Z") and "T" in text:
            return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        if _DATE_RE.match(text):
            return datetime.strptime(text, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        raise CardError("AZNEWS_CLOCK", "now must be YYYY-MM-DD or YYYY-MM-DDTHH:MM:SSZ")
    return datetime.now(timezone.utc).replace(microsecond=0)


def _rfc3339(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _iso_date(value: Any) -> str:
    text = str(value or "").strip()
    if "T" in text:
        text = text.split("T", 1)[0]
    if " " in text:
        text = text.split(" ", 1)[0]
    match = _DATE_RE.match(text)
    if not match:
        raise CardError("AZNEWS_CLOCK", "event_date must be ISO UTC YYYY-MM-DD")
    year, month, day = (int(part) for part in match.groups())
    try:
        date(year, month, day)
    except ValueError as exc:
        raise CardError("AZNEWS_CLOCK", "event_date is not a real UTC date") from exc
    return text


def canonical_title_norm(title: Any) -> str:
    """Match JS: String(title).normalize("NFKC").toLowerCase() then L/N/M tokens."""
    text = unicodedata.normalize("NFKC", str(title or "")).lower()
    tokens: list[str] = []
    current: list[str] = []
    for ch in text:
        if unicodedata.category(ch)[0] in {"L", "N", "M"}:
            current.append(ch)
            continue
        if current:
            tokens.append("".join(current))
            current = []
    if current:
        tokens.append("".join(current))
    return " ".join(tokens)


def project_runtime_event(raw: Any) -> Any:
    """Strip only the four known aziel-runtime envelope fields before validation."""
    if not isinstance(raw, dict):
        return raw
    return {key: value for key, value in raw.items() if key not in RUNTIME_ENVELOPE_KEYS}


def _haystack(*parts: Any) -> str:
    return canonical_title_norm(" ".join(str(part or "") for part in parts))


def _contains(haystack: str, phrase: str) -> bool:
    needle = canonical_title_norm(phrase)
    if not needle:
        return False
    if " " in needle:
        return f" {needle} " in f" {haystack} "
    return needle in haystack.split()


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def event_id_for(event_date: str, title_norm: str, primary_source: str) -> str:
    body = {
        "canonical_title_norm": title_norm,
        "event_date": event_date,
        "primary_source": primary_source,
    }
    return "ev-" + _sha256_hex(jcs_bytes(body))[:16]


def golden_event_id() -> str:
    return event_id_for(
        GOLDEN_EVENT_INPUT["event_date"],
        GOLDEN_EVENT_INPUT["canonical_title_norm"],
        GOLDEN_EVENT_INPUT["primary_source"],
    )


def week_window(anchor: str, week: int) -> dict[str, Any]:
    if not isinstance(week, int) or isinstance(week, bool) or week < 1:
        raise CardError("AZNEWS_WINDOW", "backfill week must be an integer >= 1")
    start_anchor = date.fromisoformat(_iso_date(anchor))
    start = start_anchor - timedelta(days=7 * week)
    end = start_anchor - timedelta(days=7 * (week - 1))
    return {"start": start.isoformat(), "end": end.isoformat(), "week": week}


def live_window(today: str) -> dict[str, Any]:
    day = date.fromisoformat(_iso_date(today))
    nxt = day + timedelta(days=1)
    return {"start": day.isoformat(), "end": nxt.isoformat(), "week": 0}


def _in_half_open(day: str, window: dict[str, Any]) -> bool:
    return window["start"] <= day < window["end"]


def _decimal_or_none(value: Any, name: str) -> str | None:
    if value in (None, ""):
        return None
    if isinstance(value, bool) or isinstance(value, (list, dict)):
        raise CardError("AZNEWS_GEO", f"{name} must be a decimal string or omitted")
    if isinstance(value, float):
        text = format(value, "f").rstrip("0").rstrip(".")
    elif isinstance(value, int):
        text = str(value)
    else:
        text = str(value).strip()
    if not _DECIMAL_RE.match(text):
        raise CardError("AZNEWS_GEO", f"{name} must be a decimal string")
    return text


def _impact_int(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise CardError("AZNEWS_IMPACT", "impact must be an integer 1..5")
    if value < 1 or value > 5:
        raise CardError("AZNEWS_IMPACT", "impact must be an integer 1..5")
    return value


def _source_url(raw: Any) -> str:
    text = str(raw or "").strip()
    if not text:
        return ""
    try:
        parsed = urlparse(text)
    except ValueError as exc:
        raise CardError("AZNEWS_SOURCE", "source url is malformed") from exc
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise CardError("AZNEWS_SOURCE", "source url must use the http or https scheme")
    return text


def _query_int(value: Any, name: str, *, minimum: int | None = None, maximum: int | None = None) -> int:
    if isinstance(value, bool) or isinstance(value, (list, dict, float)):
        raise CardError("AZNEWS_QUERY", f"{name} must be an integer")
    if isinstance(value, int):
        number = value
    elif isinstance(value, str) and re.fullmatch(r"-?\d+", value.strip() or ""):
        try:
            number = int(value.strip())
        except ValueError as exc:
            raise CardError("AZNEWS_QUERY", f"{name} must be an integer") from exc
    else:
        raise CardError("AZNEWS_QUERY", f"{name} must be an integer")
    if minimum is not None and number < minimum:
        raise CardError("AZNEWS_QUERY", f"{name} must be >= {minimum}")
    if maximum is not None and number > maximum:
        raise CardError("AZNEWS_QUERY", f"{name} must be <= {maximum}")
    return number


def _score_value(raw: Any) -> Any:
    if raw in (None, ""):
        return None
    if isinstance(raw, bool) or isinstance(raw, (list, dict)):
        raise CardError("AZNEWS_SCORE", "score must be a number or decimal string")
    if isinstance(raw, float):
        return _decimal_or_none(raw, "score")
    if isinstance(raw, int):
        return raw
    if isinstance(raw, str):
        return _decimal_or_none(raw, "score")
    raise CardError("AZNEWS_SCORE", "score must be a number or decimal string")


def _refuse_hosted_write() -> None:
    if os.environ.get("FOURDMAP_HOSTED") == "1":
        raise CardError("REMOTE_WRITE_OFF", "hosted/remote writes are disabled unless authorized=true and confirm=true")


def _sources(raw: Any) -> list[dict[str, Any]]:
    if raw in (None, ""):
        return []
    if not isinstance(raw, list):
        raise CardError("AZNEWS_SOURCE", "sources must be a list")
    out: list[dict[str, Any]] = []
    for row in raw:
        if not isinstance(row, dict):
            raise CardError("AZNEWS_SOURCE", "each source must be an object")
        item = {
            "outlet": str(row.get("outlet") or row.get("source") or "").strip(),
            "url": _source_url(row.get("url")),
            "title": str(row.get("title") or "").strip(),
            "published": str(row.get("published") or row.get("date") or "").strip(),
        }
        out.append(item)
    out.sort(key=lambda row: (row["outlet"], row["url"], row["title"], row["published"]))
    return out


def primary_source_of(payload: dict[str, Any], sources: list[dict[str, Any]]) -> str:
    explicit = str(payload.get("primary_source") or "").strip()
    if explicit:
        return canonical_title_norm(explicit) or explicit.lower()
    if sources:
        outlet = sources[0]["outlet"] or sources[0]["url"] or "unknown"
        return canonical_title_norm(outlet) or "unknown"
    fallback = str(payload.get("outlet") or payload.get("source") or "unknown").strip()
    return canonical_title_norm(fallback) or "unknown"


def classify_domains(text: str) -> list[str]:
    found = [code for code in DOMAIN_CODES if any(_contains(text, word) for word in DOMAIN_KEYWORDS[code])]
    return sorted(found)


def classify_impact(payload: dict[str, Any]) -> dict[str, Any]:
    """Deterministic AZNEWS-IMPACT-1.0 classifier. Integer impact only."""
    title = str(payload.get("title") or payload.get("headline") or payload.get("event") or "")
    wording = str(payload.get("wording") or payload.get("body") or payload.get("text") or "")
    place = str(payload.get("place") or "")
    haystack = _haystack(title, wording, place)
    sources = _sources(payload.get("sources") if payload.get("sources") is not None else [])
    if not sources and (payload.get("outlet") or payload.get("url")):
        sources = _sources(
            [
                {
                    "outlet": payload.get("outlet") or payload.get("source") or "",
                    "url": payload.get("url") or "",
                    "title": title,
                    "published": payload.get("published") or payload.get("date") or "",
                }
            ]
        )
    outlets = sorted({row["outlet"].lower() for row in sources if row["outlet"]})
    categories = classify_domains(haystack)
    reasons: list[str] = []
    impact = 1
    if any(_contains(haystack, word) for word in SCOPE_MINOR):
        reasons.append("scope:minor")
    if any(_contains(haystack, word) for word in SCOPE_LOCAL) or place:
        impact = max(impact, 2)
        reasons.append("scope:local")
    if any(_contains(haystack, word) for word in SCOPE_NATIONAL):
        impact = max(impact, 3)
        reasons.append("scope:national")
    if any(_contains(haystack, word) for word in SCOPE_MULTI):
        impact = max(impact, 4)
        reasons.append("scope:multinational")
    if any(_contains(haystack, word) for word in SCOPE_GLOBAL):
        impact = max(impact, 5)
        reasons.append("scope:global")
    black = bool(payload.get("black_swan")) or any(_contains(haystack, word) for word in BLACK_SWAN)
    if black:
        impact = min(5, max(impact, 4) if impact >= 3 else impact + 1)
        reasons.append("black_swan")
    if len(outlets) >= 3:
        impact = min(5, impact + 1)
        reasons.append(f"corroboration:{len(outlets)}")
    elif len(outlets) == 2:
        reasons.append("corroboration:2")
    elif len(outlets) == 1:
        reasons.append("corroboration:1")
    if not reasons:
        reasons.append("default:minor")
    for code in categories:
        reasons.append(f"domain:{code}")
    if payload.get("impact") is not None:
        # Classification stays rule-based. A supplied impact must still be an integer 1..5.
        _impact_int(payload.get("impact"))
    impact = _impact_int(impact)
    reasons = sorted(set(reasons))
    return {
        "impact": impact,
        "impact_label": IMPACT_LABELS[impact],
        "impact_reasons": reasons,
        "categories": categories,
        "classifier_version": CLASSIFIER_VERSION,
        "sources": sources,
        "outlet_count": len(outlets),
        "black_swan": black,
    }


def _place_geo(payload: dict[str, Any]) -> tuple[str | None, dict[str, Any]]:
    place = str(payload.get("place") or "").strip() or None
    geo_raw = payload.get("geo") if isinstance(payload.get("geo"), dict) else {}
    lat = payload.get("lat") if payload.get("lat") not in (None, "") else geo_raw.get("lat")
    lon = payload.get("lon") if payload.get("lon") not in (None, "") else geo_raw.get("lon")
    lat_s = _decimal_or_none(lat, "lat")
    lon_s = _decimal_or_none(lon, "lon")
    if (lat_s is None) != (lon_s is None):
        raise CardError("AZNEWS_GEO", "lat and lon must be supplied together")
    geo = {"lat": lat_s, "lon": lon_s}
    return place, geo


def build_event(
    payload: dict[str, Any],
    *,
    origin: str,
    window: dict[str, Any],
    recorded_at: str,
) -> dict[str, Any]:
    if origin not in {"live", "backfill"}:
        raise CardError("AZNEWS_ORIGIN", "origin must be live or backfill")
    scan_identity(payload)
    title = str(payload.get("title") or payload.get("headline") or payload.get("event") or "").strip()
    if not title:
        raise CardError("AZNEWS_EVENT", "an event needs a title")
    event_date = _iso_date(payload.get("event_date") or payload.get("date") or payload.get("published"))
    classified = classify_impact({**payload, "title": title})
    sources = classified["sources"]
    title_norm = canonical_title_norm(title)
    if not title_norm:
        raise CardError("AZNEWS_EVENT", "title normalizes to empty")
    primary = primary_source_of(payload, sources)
    place, geo = _place_geo(payload)
    recorded = validate_recorded_at(recorded_at, code="AZNEWS_CLOCK")
    week = window["week"]
    if not isinstance(week, int) or isinstance(week, bool) or week < 0:
        raise CardError("AZNEWS_WINDOW", "window.week must be an integer >= 0")
    event = {
        "spec": SPEC,
        "event_id": event_id_for(event_date, title_norm, primary),
        "origin": origin,
        "event_date": event_date,
        "recorded_at": recorded,
        "impact": classified["impact"],
        "impact_label": classified["impact_label"],
        "impact_reasons": classified["impact_reasons"],
        "categories": classified["categories"],
        "classifier_version": CLASSIFIER_VERSION,
        "window": {"start": window["start"], "end": window["end"], "week": week},
        "sources": sources,
        "place": place,
        "geo": geo,
        "title": title,
        "canonical_title_norm": title_norm,
        "primary_source": primary,
        "score": _score_value(payload.get("score")),
    }
    # Refuse floats anywhere in the stored event document.
    jcs_dumps({k: v for k, v in event.items() if k != "score" or not isinstance(v, float)})
    _refuse_floats(event)
    return _validate_complete_event(event)


def _refuse_floats(value: Any, path: str = "$") -> None:
    if isinstance(value, float):
        raise CardError("JCS_REFUSE", f"floating-point number at {path} is refused; use a decimal string")
    if isinstance(value, dict):
        for key, item in value.items():
            _refuse_floats(item, f"{path}.{key}")
        return
    if isinstance(value, list):
        for i, item in enumerate(value):
            _refuse_floats(item, f"{path}[{i}]")


def sort_events(events: list[dict[str, Any]], sort: str = "date") -> list[dict[str, Any]]:
    mode = str(sort or "date").strip().lower()
    if mode not in {"date", "impact"}:
        raise CardError("AZNEWS_SORT", "sort must be date or impact")
    checked = [_checked_event_row(row) for row in events]
    if mode == "impact":
        return sorted(checked, key=lambda row: (-int(row["impact"]), _neg_date(row["event_date"]), row["event_id"]))
    return sorted(checked, key=lambda row: (_neg_date(row["event_date"]), -int(row["impact"]), row["event_id"]))


def _neg_date(value: str) -> tuple[int, int, int]:
    try:
        year, month, day = (int(part) for part in str(value).split("-"))
    except (TypeError, ValueError) as exc:
        raise CardError("AZNEWS_CLOCK", "event_date must be ISO UTC YYYY-MM-DD") from exc
    return (-year, -month, -day)


def _require_str(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise CardError("AZNEWS_ITEM", f"{name} must be a non-empty string")
    return value.strip()


def _validate_categories(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        raise CardError("AZNEWS_CATEGORY", "categories must be a list of Pattern Mesh domain codes")
    out: list[str] = []
    for item in raw:
        if not isinstance(item, str) or not item or item not in DOMAIN_SET:
            raise CardError("AZNEWS_CATEGORY", "categories must be Pattern Mesh domain code strings")
        out.append(item)
    if out != sorted(out) or len(out) != len(set(out)):
        raise CardError("AZNEWS_CATEGORY", "categories must be a sorted unique list of domain codes")
    return out


def _validate_geo(raw: Any) -> dict[str, Any] | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise CardError("AZNEWS_GEO", "geo must be null or an object with decimal-string lat/lon")
    lat = raw.get("lat")
    lon = raw.get("lon")
    if lat is not None and not isinstance(lat, str):
        raise CardError("AZNEWS_GEO", "geo.lat must be a decimal string or null")
    if lon is not None and not isinstance(lon, str):
        raise CardError("AZNEWS_GEO", "geo.lon must be a decimal string or null")
    lat_s = _decimal_or_none(lat, "lat")
    lon_s = _decimal_or_none(lon, "lon")
    if (lat_s is None) != (lon_s is None):
        raise CardError("AZNEWS_GEO", "lat and lon must be supplied together")
    return {"lat": lat_s, "lon": lon_s}


def _validate_window(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise CardError("AZNEWS_WINDOW", "window must be an object with start, end, and week")
    start = _iso_date(raw.get("start"))
    end = _iso_date(raw.get("end"))
    week = raw.get("week")
    if isinstance(week, bool) or not isinstance(week, int) or week < 0:
        raise CardError("AZNEWS_WINDOW", "window.week must be an integer >= 0")
    if week >= 1 and not (start < end):
        raise CardError("AZNEWS_WINDOW", "backfill window requires start < end")
    if week == 0 and start > end:
        raise CardError("AZNEWS_WINDOW", "live window.start must be <= window.end")
    return {"start": start, "end": end, "week": week}


def _validate_complete_event(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise CardError("AZNEWS_ITEM", "event must be an object")
    scan_identity(raw)
    _refuse_floats(raw)
    extra = sorted(set(raw) - EVENT_KEYS)
    if extra:
        raise CardError("AZNEWS_ITEM", f"unexpected event keys refused: {extra}")
    if raw.get("spec") != SPEC:
        raise CardError("AZNEWS_SPEC", "event spec must be AZNEWS-DAILY-1.0")
    event_date = _iso_date(raw.get("event_date"))
    origin = raw.get("origin")
    if not isinstance(origin, str) or origin not in {"live", "backfill"}:
        raise CardError("AZNEWS_ORIGIN", "origin must be live or backfill")
    impact = _impact_int(raw.get("impact"))
    label = raw.get("impact_label")
    if label != IMPACT_LABELS[impact]:
        raise CardError("AZNEWS_IMPACT", "impact_label must match impact")
    reasons = raw.get("impact_reasons")
    if not isinstance(reasons, list) or any(not isinstance(item, str) or not item for item in reasons):
        raise CardError("AZNEWS_IMPACT", "impact_reasons must be a list of strings")
    categories = _validate_categories(raw.get("categories"))
    window = _validate_window(raw.get("window"))
    if origin == "live" and window["week"] != 0:
        raise CardError("AZNEWS_WINDOW", "live events require window.week == 0")
    if origin == "backfill" and window["week"] < 1:
        raise CardError("AZNEWS_WINDOW", "backfill events require window.week >= 1")
    if origin == "backfill":
        if not (window["start"] <= event_date < window["end"]):
            raise CardError("AZNEWS_WINDOW", "backfill event_date must fall in [start, end)")
    elif not (window["start"] <= event_date <= window["end"]):
        raise CardError("AZNEWS_WINDOW", "live event_date must fall in [start, end]")
    title = _require_str(raw.get("title"), "title")
    title_norm = _require_str(raw.get("canonical_title_norm"), "canonical_title_norm")
    if title_norm != canonical_title_norm(title):
        raise CardError("AZNEWS_EVENT", "canonical_title_norm must match the normalized title")
    primary = _require_str(raw.get("primary_source"), "primary_source")
    if primary != (canonical_title_norm(primary) or primary):
        raise CardError("AZNEWS_SOURCE", "primary_source must be a normalized outlet string")
    sources = _sources(raw.get("sources") if raw.get("sources") is not None else [])
    if sources:
        outlets = {
            canonical_title_norm(row["outlet"]) or row["outlet"]
            for row in sources
            if row.get("outlet")
        }
        if outlets and primary not in outlets:
            raise CardError("AZNEWS_SOURCE", "primary_source must match one of the source outlets")
    geo = _validate_geo(raw.get("geo"))
    place = raw.get("place")
    if place is not None and not isinstance(place, str):
        raise CardError("AZNEWS_ITEM", "place must be a string or null")
    recorded = validate_recorded_at(raw.get("recorded_at"), code="AZNEWS_CLOCK")
    expected = event_id_for(event_date, title_norm, primary)
    got = str(raw.get("event_id") or "")
    if got != expected:
        raise CardError("AZNEWS_EVENT_ID", "event_id does not match the canonical JCS hash")
    checked = dict(raw)
    checked.update(
        {
            "spec": SPEC,
            "event_id": expected,
            "origin": origin,
            "event_date": event_date,
            "recorded_at": recorded,
            "impact": impact,
            "impact_label": IMPACT_LABELS[impact],
            "impact_reasons": list(reasons),
            "categories": categories,
            "window": window,
            "sources": sources,
            "place": place,
            "geo": geo,
            "title": title,
            "canonical_title_norm": title_norm,
            "primary_source": primary,
        }
    )
    if "score" in raw:
        checked["score"] = _score_value(raw.get("score"))
    _refuse_floats(checked)
    return checked


def _checked_event_row(row: Any) -> dict[str, Any]:
    try:
        return _validate_complete_event(row)
    except CardError:
        raise
    except (TypeError, ValueError, KeyError) as exc:
        raise CardError("AZNEWS_ITEM", "stored event row is malformed") from exc


def validate_imported_event(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise CardError("AZNEWS_ITEM", "imported events must be objects")
    scan_identity(raw)
    return _validate_complete_event(raw)


def filter_events(events: list[dict[str, Any]], payload: dict[str, Any]) -> list[dict[str, Any]]:
    rows = [_checked_event_row(row) for row in events]
    if payload.get("min_impact") not in (None, ""):
        minimum = _impact_int(_query_int(payload["min_impact"], "min_impact", minimum=1, maximum=5))
        rows = [row for row in rows if int(row["impact"]) >= minimum]
    if payload.get("max_impact") not in (None, ""):
        maximum = _impact_int(_query_int(payload["max_impact"], "max_impact", minimum=1, maximum=5))
        rows = [row for row in rows if int(row["impact"]) <= maximum]
    origin = str(payload.get("origin") or "").strip().lower()
    if origin:
        if origin not in {"live", "backfill"}:
            raise CardError("AZNEWS_ORIGIN", "origin must be live or backfill")
        rows = [row for row in rows if row.get("origin") == origin]
    category = str(payload.get("category") or "").strip().upper()
    if category:
        if category not in DOMAIN_SET:
            raise CardError("AZNEWS_CATEGORY", f"unknown Pattern Mesh domain {category}")
        rows = [row for row in rows if category in (row.get("categories") or [])]
    week = payload.get("week")
    if week not in (None, ""):
        week_n = _query_int(week, "week", minimum=0)
        kept = []
        for row in rows:
            window = row.get("window") if isinstance(row.get("window"), dict) else {}
            stored_week = window.get("week")
            if isinstance(stored_week, bool) or not isinstance(stored_week, int):
                raise CardError("AZNEWS_ITEM", "stored event row is malformed")
            if stored_week == week_n:
                kept.append(row)
        rows = kept
    issue_id = str(payload.get("issue_id") or payload.get("issue") or "").strip()
    if issue_id:
        linked = {link["event_id"] for link in daily_store().issue_links() if isinstance(link, dict) and link.get("issue_id") == issue_id}
        rows = [row for row in rows if row.get("event_id") in linked]
    return rows


def salient_tokens(*parts: Any) -> list[str]:
    text = _haystack(*parts)
    tokens = [tok for tok in _TOKEN_RE.findall(text) if tok not in STOPWORDS]
    return sorted(set(tokens))


def flatten_cross_point(point: Any) -> dict[str, Any]:
    """Flatten runtime ``{core, h}`` points into Python's flat 4DM-CROSS-LATTICE-V1."""
    if not isinstance(point, dict):
        raise CardError("CROSS_REFUSE", "cross-lattice point is not an object")
    if isinstance(point.get("core"), dict) and point.get("h"):
        flat = dict(point["core"])
        flat["h"] = point["h"]
        extra = sorted(set(point) - {"core", "h"})
        if extra:
            raise CardError("CROSS_REFUSE", f"extra runtime wrapper fields refused: {extra}")
        verify_cross_point(flat)
        return flat
    verify_cross_point(point)
    return dict(point)


class AznewsStore:
    def __init__(self, path: str | Path | None = None) -> None:
        raw = str(path) if path is not None else aznews_db_path()
        self.path = raw
        if raw == ":memory:":
            self.conn = sqlite3.connect(":memory:", check_same_thread=False)
        else:
            file_path = Path(raw).expanduser()
            file_path.parent.mkdir(parents=True, exist_ok=True)
            self.path = str(file_path)
            self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys=ON")
        self._migrate()

    def _migrate(self) -> None:
        sql_path = Path(__file__).resolve().parents[1] / "migrations" / "002_aznews_daily.sql"
        if sql_path.is_file():
            self.conn.executescript(sql_path.read_text(encoding="utf-8"))
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def append_meta(self, body: dict[str, Any]) -> None:
        _refuse_floats(body)
        self.conn.execute("INSERT INTO daily_meta(body) VALUES (?)", (jcs_dumps(body),))
        self.conn.commit()

    def latest_meta(self) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT body FROM daily_meta ORDER BY seq DESC LIMIT 1").fetchone()
        if not row:
            return None
        return json.loads(row["body"])

    def insert_event(self, event: dict[str, Any]) -> bool:
        event = _validate_complete_event(event)
        _refuse_floats(event)
        existing = self.conn.execute("SELECT event_id FROM events WHERE event_id=?", (event["event_id"],)).fetchone()
        if existing:
            return False
        self.conn.execute(
            "INSERT INTO events(event_id, week, origin, event_date, impact, body) VALUES (?,?,?,?,?,?)",
            (
                event["event_id"],
                int(event["window"]["week"]),
                event["origin"],
                event["event_date"],
                int(event["impact"]),
                jcs_dumps(event),
            ),
        )
        self.conn.commit()
        return True

    def events(self) -> list[dict[str, Any]]:
        rows = self.conn.execute("SELECT body FROM events").fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            try:
                body = json.loads(row["body"])
            except (TypeError, ValueError, json.JSONDecodeError) as exc:
                raise CardError("AZNEWS_ITEM", "stored event row is malformed") from exc
            out.append(_checked_event_row(body))
        return out

    def append_annotation(self, event_id: str, body: dict[str, Any]) -> None:
        _refuse_floats(body)
        self.conn.execute("INSERT INTO annotations(event_id, body) VALUES (?,?)", (event_id, jcs_dumps(body)))
        self.conn.commit()

    def append_issue_link(self, event_id: str, issue_id: str, body: dict[str, Any]) -> bool:
        _refuse_floats(body)
        existing = self.conn.execute(
            "SELECT seq FROM issue_links WHERE event_id=? AND issue_id=?",
            (event_id, issue_id),
        ).fetchone()
        if existing:
            return False
        self.conn.execute(
            "INSERT INTO issue_links(event_id, issue_id, body) VALUES (?,?,?)",
            (event_id, issue_id, jcs_dumps(body)),
        )
        self.conn.commit()
        return True

    def issue_links(self) -> list[dict[str, Any]]:
        rows = self.conn.execute("SELECT body FROM issue_links ORDER BY seq ASC").fetchall()
        return [json.loads(row["body"]) for row in rows]

    def append_issue(self, issue: dict[str, Any]) -> None:
        _refuse_floats(issue)
        self.conn.execute(
            "INSERT INTO current_issues(issue_id, body) VALUES (?,?)",
            (issue["issue_id"], jcs_dumps(issue)),
        )
        self.conn.commit()

    def latest_issues(self) -> list[dict[str, Any]]:
        rows = self.conn.execute("SELECT issue_id, body, seq FROM current_issues ORDER BY seq ASC").fetchall()
        latest: dict[str, dict[str, Any]] = {}
        for row in rows:
            latest[row["issue_id"]] = json.loads(row["body"])
        issues = [row for row in latest.values() if row.get("active") is not False]
        issues.sort(key=lambda row: (_neg_date(str(row.get("last_seen") or "0001-01-01")), row["issue_id"]))
        return issues[:ISSUE_BOUND]

    def append_gap(self, week: int, body: dict[str, Any]) -> None:
        _refuse_floats(body)
        self.conn.execute("INSERT INTO coverage_gaps(week, body) VALUES (?,?)", (week, jcs_dumps(body)))
        self.conn.commit()

    def gaps(self) -> list[dict[str, Any]]:
        rows = self.conn.execute("SELECT body FROM coverage_gaps ORDER BY seq ASC").fetchall()
        return [json.loads(row["body"]) for row in rows]


def _cluster_issues(events: list[dict[str, Any]], recorded_at: str) -> list[dict[str, Any]]:
    majors = [row for row in events if row.get("origin") == "live" and int(row.get("impact") or 0) >= MAJOR_IMPACT]
    clusters: list[dict[str, Any]] = []
    for event in sorted(majors, key=lambda row: row["event_id"]):
        tokens = set(salient_tokens(event.get("title"), event.get("canonical_title_norm"), event.get("place")))
        cats = set(event.get("categories") or [])
        placed = False
        for cluster in clusters:
            shared_cats = cats & set(cluster["categories"])
            shared_toks = tokens & set(cluster["tokens"])
            if shared_cats and shared_toks:
                cluster["event_ids"].append(event["event_id"])
                cluster["tokens"] = sorted(set(cluster["tokens"]) | tokens)
                cluster["categories"] = sorted(set(cluster["categories"]) | cats)
                cluster["last_seen"] = max(cluster["last_seen"], event["event_date"])
                cluster["impact"] = max(int(cluster["impact"]), int(event["impact"]))
                placed = True
                break
        if not placed:
            seed = {
                "categories": sorted(cats),
                "tokens": sorted(tokens),
                "event_ids": [event["event_id"]],
                "title": event.get("title"),
                "last_seen": event["event_date"],
                "impact": int(event["impact"]),
            }
            issue_id = "iss-" + _sha256_hex(
                jcs_bytes({"categories": seed["categories"], "tokens": seed["tokens"][:8], "title": canonical_title_norm(seed["title"])})
            )[:12]
            seed["issue_id"] = issue_id
            clusters.append(seed)
    out = []
    for cluster in clusters:
        issue = {
            "spec": SPEC,
            "issue_id": cluster["issue_id"],
            "title": cluster["title"],
            "categories": cluster["categories"],
            "tokens": cluster["tokens"],
            "event_ids": sorted(set(cluster["event_ids"])),
            "impact": cluster["impact"],
            "impact_label": IMPACT_LABELS[int(cluster["impact"])],
            "last_seen": cluster["last_seen"],
            "recorded_at": recorded_at,
            "active": True,
            "relation_note": "related_context only; not causation",
        }
        out.append(issue)
    out.sort(key=lambda row: (-int(row["impact"]), _neg_date(row["last_seen"]), row["issue_id"]))
    return out[:ISSUE_BOUND]


def _link_issues(store: AznewsStore, events: list[dict[str, Any]], issues: list[dict[str, Any]], recorded_at: str) -> list[dict[str, Any]]:
    links = []
    for event in events:
        event_tokens = set(salient_tokens(event.get("title"), event.get("canonical_title_norm"), event.get("place")))
        event_cats = set(event.get("categories") or [])
        for issue in issues:
            shared_cats = sorted(event_cats & set(issue.get("categories") or []))
            shared_toks = sorted(event_tokens & set(issue.get("tokens") or []))
            if not shared_cats or not shared_toks:
                continue
            body = {
                "kind": "news_issue_link",
                "spec": SPEC,
                "event_id": event["event_id"],
                "issue_id": issue["issue_id"],
                "relation": "related_context",
                "causation": False,
                "shared_categories": shared_cats,
                "shared_tokens": shared_toks,
                "recorded_at": recorded_at,
            }
            store.append_issue_link(event["event_id"], issue["issue_id"], body)
            links.append(body)
    links.sort(key=lambda row: (row["issue_id"], row["event_id"]))
    return links


def _network_enabled(payload: dict[str, Any]) -> bool:
    if payload.get("network") is True:
        return True
    return os.environ.get(ENV_NETWORK) == "1"


def _fetch_json(url: str) -> Any:
    req = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urlopen(req, timeout=20) as resp:
        raw = resp.read()
    return json.loads(raw.decode("utf-8"))


def _fetch_text(url: str) -> str:
    req = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/json"})
    with urlopen(req, timeout=20) as resp:
        return resp.read().decode("utf-8", errors="replace")


def fetch_archive_window(window: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
    """Optional public archive adapter. Offline by default. Never fabricates events."""
    fixtures = payload.get("fixtures") or payload.get("archive_items") or []
    items: list[dict[str, Any]] = []
    if isinstance(fixtures, list):
        for row in fixtures:
            if isinstance(row, dict):
                items.append(row)
    status = "fixture" if items else "offline"
    note = "Archive adapter stayed offline. Local stored items only."
    if _network_enabled(payload) and not items:
        fetched, status, note = _fetch_public_archive(window)
        items.extend(fetched)
    in_window = []
    for row in items:
        try:
            day = _iso_date(row.get("event_date") or row.get("date") or row.get("published"))
        except CardError:
            continue
        if _in_half_open(day, window):
            in_window.append(row)
    if not in_window:
        return {
            "ok": False,
            "status": "empty" if status != "offline" else "offline",
            "items": [],
            "note": note if status != "fixture" else "Archive fixture window was empty. No events were invented.",
        }
    return {"ok": True, "status": status, "items": in_window, "note": note}


def _fetch_public_archive(window: dict[str, Any]) -> tuple[list[dict[str, Any]], str, str]:
    items: list[dict[str, Any]] = []
    errors: list[str] = []
    start = date.fromisoformat(window["start"])
    end = date.fromisoformat(window["end"])
    day = start
    while day < end:
        wiki = (
            "https://en.wikipedia.org/w/api.php?"
            + urlencode(
                {
                    "action": "parse",
                    "page": f"Portal:Current_events/{day.strftime('%Y_%B')}_{day.day}",
                    "prop": "wikitext",
                    "format": "json",
                }
            )
        )
        try:
            data = _fetch_json(wiki)
            text = str(((data.get("parse") or {}).get("wikitext") or {}).get("*") or "")
            for line in text.splitlines():
                stripped = line.strip()
                if stripped.startswith("*"):
                    title = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]+)\]\]", r"\1", stripped.lstrip("* ").strip())
                    title = re.sub(r"<[^>]+>", "", title).strip()
                    if title:
                        items.append(
                            {
                                "title": title[:240],
                                "event_date": day.isoformat(),
                                "outlet": "wikipedia-current-events",
                                "url": f"https://en.wikipedia.org/wiki/Portal:Current_events/{day.strftime('%Y_%B')}_{day.day}",
                                "wording": title,
                            }
                        )
        except (HTTPError, URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
            errors.append(f"wikipedia:{day.isoformat()}:{exc.__class__.__name__}")
        day += timedelta(days=1)
    gdelt = (
        "https://api.gdeltproject.org/api/v2/doc/doc?"
        + urlencode(
            {
                "query": "sourcelang:english",
                "mode": "ArtList",
                "maxrecords": "50",
                "format": "json",
                "startdatetime": window["start"].replace("-", "") + "000000",
                "enddatetime": window["end"].replace("-", "") + "000000",
            }
        )
    )
    try:
        data = _fetch_json(gdelt)
        for art in data.get("articles") or []:
            if not isinstance(art, dict):
                continue
            title = str(art.get("title") or "").strip()
            seen = str(art.get("seendate") or "")[:8]
            if not title or len(seen) != 8:
                continue
            event_date = f"{seen[0:4]}-{seen[4:6]}-{seen[6:8]}"
            items.append(
                {
                    "title": title[:240],
                    "event_date": event_date,
                    "outlet": str(art.get("domain") or "gdelt"),
                    "url": str(art.get("url") or ""),
                    "wording": title,
                }
            )
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
        errors.append(f"gdelt:{exc.__class__.__name__}")
    if items:
        return items, "network", "Public archive adapter returned items."
    if errors:
        return [], "offline", "Archive source offline or empty: " + ",".join(errors[:8])
    return [], "empty", "Archive source returned no items. No events were invented."


def _local_items_for_window(store: AznewsStore, window: dict[str, Any], extra: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for event in store.events():
        if _in_half_open(event["event_date"], window):
            rows.append(event)
    for item in extra:
        rows.append(item)
    return rows


def _cluster_backfill(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    kept: dict[str, dict[str, Any]] = {}
    for event in sorted(candidates, key=lambda row: row["event_id"]):
        prior = kept.get(event["event_id"])
        if prior is None:
            kept[event["event_id"]] = event
            continue
        merged_sources = _sources((prior.get("sources") or []) + (event.get("sources") or []))
        prior["sources"] = merged_sources
        if int(event["impact"]) > int(prior["impact"]):
            prior["impact"] = event["impact"]
            prior["impact_label"] = event["impact_label"]
            prior["impact_reasons"] = event["impact_reasons"]
    return list(kept.values())


def _bridge_major(event: dict[str, Any], recorded_at: str) -> dict[str, Any] | None:
    if int(event.get("impact") or 0) < MAJOR_IMPACT:
        return None
    from .ext_ops import history_engine

    eng = history_engine()
    card = make_card(
        id="4dm-" + event["event_id"][3:],
        t={
            "kind": PIN_FRAME_KIND,
            "clock": event["event_date"] + "T00:00:00Z",
            "event": event.get("title") or event["canonical_title_norm"],
            "place": event.get("place"),
            "lat": (event.get("geo") or {}).get("lat"),
            "lon": (event.get("geo") or {}).get("lon"),
            "surface": "REAL",
            "join": "aznews-daily",
            "news_id": event["event_id"],
            "impact": str(event["impact"]),
        },
        src="aznews-daily",
        note=f"AZNEWS-DAILY-1.0 major event {event['event_id']}",
        prev=GENESIS_PREV,
        pi=PI_EMPTY,
    )
    existing = {point.get("card_h") for point in eng.store.cross_points()}
    if card["h"] in existing:
        return None
    seq = str(len(eng.store.cross_points()) + 1)
    prev = eng.store.cross_points()[-1]["h"] if eng.store.cross_points() else GENESIS_PREV
    point = cite_legacy_card(card, recorded_at=recorded_at, seq=seq, prev_cross=prev)
    eng.store.append_cross(point)
    return {"card_h": card["h"], "cross_h": point["h"], "event_id": event["event_id"]}


def ensure_anchor(store: AznewsStore, payload: dict[str, Any], today: str, recorded_at: str) -> dict[str, Any]:
    meta = store.latest_meta()
    if meta and meta.get("anchor"):
        return meta
    anchor = _iso_date(payload.get("anchor") or today)
    body = {
        "spec": SPEC,
        "anchor": anchor,
        "next_week": 1,
        "last_run": recorded_at,
        "classifier_version": CLASSIFIER_VERSION,
        "recorded_at": recorded_at,
    }
    store.append_meta(body)
    return body


def news_daily_run(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = payload or {}
    _refuse_hosted_write()
    store = daily_store()
    moment = _utc_now(payload)
    recorded_at = _rfc3339(moment)
    today = moment.date().isoformat()
    meta = ensure_anchor(store, payload, today, recorded_at)
    live_win = live_window(today)
    week = _query_int(meta.get("next_week") or 1, "next_week", minimum=1)
    window = week_window(str(meta["anchor"]), week)
    live_items = list(payload.get("items") or payload.get("live_items") or [])
    stored_live = []
    deferred_backfill: list[dict[str, Any]] = []
    for raw in live_items:
        if not isinstance(raw, dict):
            raise CardError("AZNEWS_ITEM", "live items must be objects")
        day = _iso_date(raw.get("event_date") or raw.get("date") or raw.get("published"))
        anchor = str(meta["anchor"])
        if anchor <= day <= today:
            item_window = {
                "start": day if day < today else live_win["start"],
                "end": live_win["end"],
                "week": 0,
            }
            event = build_event(raw, origin="live", window=item_window, recorded_at=recorded_at)
            store.insert_event(_validate_complete_event(event))
            stored_live.append(event)
        elif _in_half_open(day, window):
            deferred_backfill.append(raw)
        else:
            raise CardError(
                "AZNEWS_WINDOW",
                "live items must fall between the fixed anchor and today, or in the current backfill window",
            )
    # Reclassify already stored live rows into the current-issue registry.
    live_now = [row for row in store.events() if row.get("origin") == "live"]
    issues = _cluster_issues(live_now, recorded_at)
    for issue in issues:
        store.append_issue(issue)
    archive = fetch_archive_window(window, payload)
    local_extra = []
    for raw in archive["items"]:
        local_extra.append(raw)
    for raw in deferred_backfill:
        local_extra.append(raw)
    for raw in payload.get("stored_items") or []:
        if isinstance(raw, dict):
            local_extra.append(raw)
    candidates = []
    stored_live_ids = {row["event_id"] for row in store.events() if row.get("origin") == "live"}
    for raw in _local_items_for_window(store, window, local_extra):
        if raw.get("spec") == SPEC and raw.get("event_id"):
            event = _checked_event_row(raw)
            if event.get("origin") == "live" or event["event_id"] in stored_live_ids:
                continue
        else:
            event = build_event(raw, origin="backfill", window=window, recorded_at=recorded_at)
        if int(event["impact"]) >= MAJOR_IMPACT and _in_half_open(event["event_date"], window):
            event = dict(event)
            event["origin"] = "backfill"
            event["window"] = window
            event = _validate_complete_event(event)
            candidates.append(event)
    clustered = _cluster_backfill(candidates)
    newly = []
    for event in clustered:
        if event["event_id"] in stored_live_ids:
            continue
        if store.insert_event(_validate_complete_event(event)):
            newly.append(event)
    gap = None
    existing_major = any(
        int(row.get("impact") or 0) >= MAJOR_IMPACT and _in_half_open(str(row.get("event_date") or ""), window)
        for row in store.events()
    )
    if not newly and not existing_major:
        gap = {
            "spec": SPEC,
            "week": week,
            "window": window,
            "status": archive["status"] if not archive["ok"] else "empty",
            "note": archive["note"]
            if not archive["ok"]
            else "No major events (impact >= 3) were newly inserted for this window. No events were invented.",
            "fabricated": False,
            "recorded_at": recorded_at,
        }
        store.append_gap(week, gap)
    links = _link_issues(store, store.events(), store.latest_issues(), recorded_at)
    bridged = []
    if payload.get("bridge", True) is not False:
        for event in store.events():
            if int(event.get("impact") or 0) >= MAJOR_IMPACT:
                point = _bridge_major(event, recorded_at)
                if point:
                    bridged.append(point)
    next_meta = {
        "spec": SPEC,
        "anchor": meta["anchor"],
        "next_week": week + 1,
        "last_week": week,
        "last_window": window,
        "last_run": recorded_at,
        "classifier_version": CLASSIFIER_VERSION,
        "recorded_at": recorded_at,
    }
    store.append_meta(next_meta)
    events = sort_events(store.events(), "date")
    return {
        "ok": True,
        "op": "news_daily_run",
        "spec": SPEC,
        "author": AUTHOR,
        "anchor": meta["anchor"],
        "live_window": live_win,
        "backfill_window": window,
        "week_committed": week,
        "next_week": week + 1,
        "live_classified": len(stored_live),
        "backfill_persisted": len(newly),
        "coverage_gap": gap,
        "issues": store.latest_issues(),
        "links": links,
        "bridged": bridged,
        "events": events,
        "n": len(events),
        "classifier_version": CLASSIFIER_VERSION,
        "golden_event_id": golden_event_id(),
        "causation": False,
        "fabricated": False,
    }


def news_events_list(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = payload or {}
    store = daily_store()
    rows = filter_events(store.events(), payload)
    rows = sort_events(rows, str(payload.get("sort") or "date"))
    return {
        "ok": True,
        "op": "news_events_list",
        "spec": SPEC,
        "sort": str(payload.get("sort") or "date"),
        "events": rows,
        "n": len(rows),
        "classifier_version": CLASSIFIER_VERSION,
        "author": AUTHOR,
    }


def news_backfill_status(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = payload or {}
    _ = payload
    store = daily_store()
    meta = store.latest_meta() or {}
    return {
        "ok": True,
        "op": "news_backfill_status",
        "spec": SPEC,
        "anchor": meta.get("anchor"),
        "next_week": meta.get("next_week") or 1,
        "last_week": meta.get("last_week"),
        "last_window": meta.get("last_window"),
        "last_run": meta.get("last_run"),
        "coverage_gaps": store.gaps(),
        "classifier_version": CLASSIFIER_VERSION,
        "author": AUTHOR,
        "fabricated": False,
    }


def news_issues_list(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = payload or {}
    _ = payload
    store = daily_store()
    issues = store.latest_issues()
    return {
        "ok": True,
        "op": "news_issues_list",
        "spec": SPEC,
        "issues": issues,
        "links": store.issue_links(),
        "n": len(issues),
        "relation": "related_context",
        "causation": False,
        "author": AUTHOR,
    }


def news_events_import(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = payload or {}
    _refuse_hosted_write()
    store = daily_store()
    imported = 0
    checked_events = []
    for raw in payload.get("events") or []:
        checked_events.append(validate_imported_event(raw))
    for event in checked_events:
        if store.insert_event(event):
            imported += 1
    points = []
    for raw in payload.get("points") or payload.get("cross_points") or []:
        points.append(flatten_cross_point(raw))
    return {
        "ok": True,
        "op": "news_events_import",
        "imported": imported,
        "points": points,
        "n_points": len(points),
        "author": AUTHOR,
    }


def sync_from_runtime(
    base_url: str,
    *,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload = payload or {}
    _refuse_hosted_write()
    parsed = urlparse(str(base_url or "").rstrip("/"))
    if parsed.scheme not in {"https", "http"} or not parsed.netloc:
        raise CardError("SYNC_REFUSE", "runtime base_url must be an http(s) URL")
    origin = f"{parsed.scheme}://{parsed.netloc}"
    events_url = origin + "/v1/aznews/events"
    lattice_url = origin + "/v1/cross_lattice_export"
    events_body = payload.get("events_response")
    lattice_body = payload.get("lattice_response")
    if events_body is None:
        events_body = _fetch_json_or_refuse(events_url)
    if lattice_body is None:
        try:
            lattice_body = _fetch_json_or_refuse(lattice_url)
        except CardError:
            lattice_body = {"points": []}
    raw_events = events_body.get("events") if isinstance(events_body, dict) else events_body
    if not isinstance(raw_events, list):
        raw_events = []
    raw_points = []
    if isinstance(lattice_body, dict):
        raw_points = lattice_body.get("points") or (lattice_body.get("bundle") or {}).get("points") or []
    elif isinstance(lattice_body, list):
        raw_points = lattice_body
    flat_points = [flatten_cross_point(point) for point in raw_points]
    projected_events = [project_runtime_event(row) for row in raw_events]
    imported = news_events_import({"events": projected_events, "points": flat_points})
    if payload.get("store_points", True) is not False and flat_points:
        from .ext_ops import history_engine

        eng = history_engine()
        existing = {point["h"] for point in eng.store.cross_points()}
        for point in flat_points:
            if point["h"] not in existing:
                eng.store.append_cross(point)
                existing.add(point["h"])
    return {
        "ok": True,
        "op": "news_sync",
        "spec": SPEC,
        "runtime": origin,
        "events": raw_events,
        "points": flat_points,
        "imported": imported["imported"],
        "n_points": len(flat_points),
        "flattened": True,
        "verified": True,
        "author": AUTHOR,
    }


def _fetch_json_or_refuse(url: str) -> Any:
    try:
        return _fetch_json(url)
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
        raise CardError("SYNC_REFUSE", f"runtime fetch failed for {url}: {exc.__class__.__name__}") from exc


def run_aznews_daily(op: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = payload or {}
    if op == "news_daily_run":
        return news_daily_run(payload)
    if op == "news_events_list":
        return news_events_list(payload)
    if op == "news_backfill_status":
        return news_backfill_status(payload)
    if op == "news_issues_list":
        return news_issues_list(payload)
    if op == "news_events_import":
        return news_events_import(payload)
    if op == "news_sync":
        return sync_from_runtime(str(payload.get("runtime_url") or payload.get("base_url") or ""), payload=payload)
    raise CardError("UNKNOWN_OP", f"unknown op {op}")
