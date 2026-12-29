"""4DMap CLI: pin, span, join, fork, walk, doctor, ui.

Author: Aziel Eliab only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Sequence

from .card import CardError
from .ops import dispatch
from .scope import AUTHOR, DEFAULT_PORT, LIMITATION, LOOPBACK, PRODUCT, __version__


def port_number(value: str) -> int:
    """argparse type for --port: a whole number from 0 to 65535 (0 = OS-picked free port).

    Rejects out-of-range values up front with a usage error (exit 2) instead of
    letting the bind fail later with OverflowError.
    """
    try:
        port = int(value)
    except (TypeError, ValueError):
        raise argparse.ArgumentTypeError(
            f"port must be a whole number from 0 to 65535 (got {value!r})"
        ) from None
    if not 0 <= port <= 65535:
        raise argparse.ArgumentTypeError(
            f"port must be a whole number from 0 to 65535 (got {port})"
        )
    return port


class CliUsage(Exception):
    """A person can fix this without a traceback."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def _escape_lone_percent(text: str) -> str:
    """Keep %(name)s placeholders and escape a bare % so help cannot crash."""
    out: list[str] = []
    i = 0
    while i < len(text):
        if text[i] == "%":
            if i + 1 < len(text) and text[i + 1] == "%":
                out.append("%%")
                i += 2
                continue
            if i + 1 < len(text) and text[i + 1] == "(":
                out.append("%")
                i += 1
                continue
            out.append("%%")
            i += 1
            continue
        out.append(text[i])
        i += 1
    return "".join(out)


class SafeHelpFormatter(argparse.RawDescriptionHelpFormatter):
    """Help text may contain a percent sign (for example a capped score)."""

    def _iter_indented_subactions(self, action):
        for subaction in super()._iter_indented_subactions(action):
            if subaction.help is argparse.SUPPRESS:
                continue
            yield subaction

    def _format_action(self, action: argparse.Action) -> str:
        if isinstance(action, argparse._SubParsersAction):
            parts = [self._format_action(subaction) for subaction in self._iter_indented_subactions(action)]
            return self._join_parts(parts)
        return super()._format_action(action)

    def _expand_help(self, action: argparse.Action) -> str:
        params = dict(vars(action), prog=self._prog)
        for name in list(params):
            if params[name] is argparse.SUPPRESS:
                del params[name]
        for name in list(params):
            value = params[name]
            if hasattr(value, "__name__"):
                params[name] = value.__name__
        if params.get("choices") is not None:
            params["choices"] = ", ".join(str(choice) for choice in params["choices"])
        help_string = self._get_help_string(action) or ""
        return _escape_lone_percent(help_string) % params


class MapParser(argparse.ArgumentParser):
    def __init__(self, *args, **kwargs) -> None:
        kwargs.setdefault("formatter_class", SafeHelpFormatter)
        super().__init__(*args, **kwargs)

    def error(self, message: str) -> None:
        choice = re.search(r"invalid choice: '([^']*)'", message)
        if choice:
            name = choice.group(1) or "that"
            text = f'Unknown command "{name}". Try: 4dmap ui   or   4dmap --help\n'
        elif message.startswith("the following arguments are required:"):
            missing = message.split(":", 1)[1].strip()
            text = f"Missing {missing}.\nTry: {self.prog} --help\n"
        elif message.startswith("unrecognized arguments:"):
            extra = message.split(":", 1)[1].strip()
            text = f"Unexpected {extra}.\nTry: {self.prog} --help\n"
        elif "invalid" in message and "value" in message:
            text = f"{message}.\nTry: {self.prog} --help\n"
        else:
            text = f"{message}.\nTry: {self.prog} --help\n"
        self.exit(2, text)


_SKIP_PAYLOAD = {"command", "cards", "output", "bundle", "as_json", "command_json", "host", "port"}

_TITLES = {
    "pin": "Pinned a card",
    "span": "Spanned an interval",
    "join": "Joined two cards",
    "fork": "Kept both branches",
    "walk": "Walked previous hashes",
    "walk_trace": "Walked the chain with axis receipts",
    "verify_chain": "Verified the previous-hash chain",
    "verify_hash": "Verified the card hash",
    "lens": "Applied a lens",
    "cap": "Applied the ZionPattern cap",
    "card_export": "Exported cards",
    "export": "Exported cards",
    "card_import": "Imported cards",
    "import": "Imported cards",
    "frame_status": "Inspection frame status",
    "news_status": "AZNews and 4DMap status",
    "news-status": "AZNews and 4DMap status",
    "frame-status": "Inspection frame status",
    "axis_describe": "Axis description",
    "axis-describe": "Axis description",
    "memory_cite": "Memory cite",
    "memory-cite": "Memory cite",
    "memory_observe": "Memory observe packet",
    "memory-observe": "Memory observe packet",
    "library_pin": "Pinned a library event",
    "library-pin": "Pinned a library event",
    "plot": "Lattice plot",
    "possibility": "Labeled possibility",
    "pattern_recall": "Pattern recall",
    "pattern-recall": "Pattern recall",
    "lattice_tip": "Lattice tips",
    "lattice-tip": "Lattice tips",
    "poison_refuse": "Poison feature recorded on the refuse set",
    "poison-refuse": "Poison feature recorded on the refuse set",
    "neighbor_cite": "Library cite",
    "neighbor-cite": "Library cite",
    "area": "Estimated an area",
    "area_estimate": "Estimated an area",
    "demo": "Synthetic example",
    "azconsequence-status": "AZConsequence pattern-chain status",
    "azconsequence-ingest": "Ingested an AZConsequence scenario link",
    "azconsequence-verify": "Verified the AZConsequence pattern chain",
    "azconsequence-export": "Exported the AZConsequence pattern chain",
    "azconsequence-import": "Imported the AZConsequence pattern chain",
    "azconsequence-cross": "AZConsequence cross-lattice point",
}


def _welcome() -> str:
    return (
        f"4DMap {__version__} places inspection cards on a clock, an interval, a trajectory, and a pattern.\n"
        "\n"
        "Open the local workbench and pin the first card.\n"
        "\n"
        f"  4dmap ui       open http://{LOOPBACK}:{DEFAULT_PORT}/\n"
        "  4dmap doctor   self-check on this computer\n"
        "  4dmap --help   commands and examples\n"
        "\n"
        f"Author: {AUTHOR}\n"
    )


def _load_cards(path: str | None) -> list[dict]:
    if not path:
        return []
    file_path = Path(path)
    try:
        text = file_path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise CliUsage(f'No card file at "{path}". Check the path and try again.') from exc
    except OSError as exc:
        raise CliUsage(f'Could not read "{path}". Check the path and try again.') from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise CliUsage(f'"{path}" is not JSON. Use a card file from 4dmap export.') from exc
    if isinstance(data, list):
        return data
    if isinstance(data, dict) and isinstance(data.get("cards"), list):
        return data["cards"]
    if isinstance(data, dict):
        return [data]
    raise CliUsage(f'"{path}" is not a card file. Use a card file from 4dmap export.')


def _wants_json(args: argparse.Namespace) -> bool:
    return bool(getattr(args, "as_json", False) or getattr(args, "command_json", False))


def _add_field(lines: list[str], label: str, value: object) -> None:
    if value is None or isinstance(value, (dict, list)):
        return
    lines.append(f"  {label:<12} {value}")


def _human_result(command: str, result: dict) -> str:
    op = str(result.get("op") or command)
    lines = [_TITLES.get(op, _TITLES.get(command, f"Finished {command}"))]
    _add_field(lines, "id", result.get("id"))
    _add_field(lines, "hash", result.get("h"))
    _add_field(lines, "axis", result.get("axis"))
    _add_field(lines, "glyph", result.get("glyph"))
    card = result.get("card")
    if isinstance(card, dict):
        _add_field(lines, "source", card.get("src"))
        if result.get("t") is None:
            _add_field(lines, "time", card.get("t"))
    if isinstance(result.get("pi"), str):
        _add_field(lines, "pattern", result.get("pi"))
    _add_field(lines, "cards", result.get("n"))
    _add_field(lines, "verified", result.get("verified"))
    _add_field(lines, "score", result.get("score"))
    _add_field(lines, "capped", result.get("capped"))
    _add_field(lines, "surface", result.get("surface"))
    _add_field(lines, "silent", result.get("silent"))
    if result.get("synthetic") is True:
        _add_field(lines, "example", "synthetic")
    if isinstance(result.get("cards"), list) and "n" not in result:
        _add_field(lines, "cards", len(result["cards"]))
    note = result.get("note")
    if isinstance(note, str) and note and len(note) <= 160:
        _add_field(lines, "note", note)
    if command == "area":
        _add_field(lines, "radius_km", result.get("radius_km"))
        lines.append("  exact point  no")
        why = result.get("why")
        if isinstance(why, str) and why:
            lines.append(why)
    if command == "demo":
        lines.append("")
        lines.append("Next: 4dmap demo -o example.json")
    else:
        lines.append("")
        lines.append("Next: 4dmap ui")
    return "\n".join(lines) + "\n"


def _emit(result: dict, output: str | None, as_json: bool, command: str = "") -> int:
    rendered = json.dumps(result, indent=2, ensure_ascii=False)
    if output:
        Path(output).write_text(rendered + "\n", encoding="utf-8")
        return 0
    if as_json:
        print(rendered)
        return 0
    label = command or str(result.get("op") or "")
    print(_human_result(label, result), end="")
    return 0


def _build_parser() -> MapParser:
    parser = MapParser(
        prog="4dmap",
        usage="4dmap [--json] <command> [options]",
        description=(
            "4DMap places inspection cards on a clock (T), an interval (Δ), "
            "a trajectory (Γ), and a pattern (Π).\n"
            f"Author: {AUTHOR}."
        ),
        epilog=(
            "Advanced commands:\n"
            "  fork             Keep both branches of a card\n"
            "  lens             Apply a lens. Silence returns Π-EMPTY\n"
            "  cap              Apply the ZionPattern cap of 0.75\n"
            "  export           Export 4DM-CARD JSON\n"
            "  import           Import 4DM-CARD JSON\n"
            "  frame-status     Show inspection-frame status\n"
            "  axis-describe    Describe T, Δ, Γ, and Π\n"
            "  walk-trace       Walk a tip with axis receipts\n"
            "  verify-chain     Verify a previous-hash chain\n"
            "  verify-hash      Verify one card hash\n"
            "  memory-cite      Cite memory fabric on a card\n"
            "  memory-observe   Build a memory observe packet from a card\n"
            "  library-pin      Pin a library event on the lattice\n"
            "  plot             List lattice pins and trajectories\n"
            "  possibility      Show a labeled possibility on a card\n"
            "  pattern-recall   Recall patterns from the hashchain lattice\n"
            "  lattice-tip      List lattice tips\n"
            "  poison-refuse    Append a poison feature hash to the refuse set\n"
            "  neighbor-cite    Cite the Aziel Digital Library on a card\n"
            "  azconsequence-ingest  Ingest a Plane C AZConsequence scenario link\n"
            "  area             Estimate a shaded area. Not an exact point\n"
            "  history          Stage, admit, list, or verify History Lock records\n"
            "  mesh             List layers, run patterns, checkpoint, export, import\n"
            "  cross-lattice    Append, verify, export, or import cross-lattice points\n"
            "  audit            Run HA-01..HA-23 inspection engines on synthetic fixtures\n"
            "  server           Same as ui\n"
            "\n"
            "Examples:\n"
            "  4dmap\n"
            "  4dmap ui\n"
            "  4dmap pin --t 2026-09-10T00:00:00Z --src synthetic\n"
            "  4dmap doctor\n"
            "  4dmap pin --json --t 2026-09-10T00:00:00Z --src synthetic\n"
            "\n"
            "Add --json on a command for the machine object.\n"
            f"Author: {AUTHOR}"
        ),
    )
    parser.add_argument("--json", action="store_true", dest="as_json", help="Print machine JSON")
    json_flags = argparse.ArgumentParser(add_help=False)
    json_flags.add_argument("--json", action="store_true", dest="command_json", help="Print machine JSON")

    sub = parser.add_subparsers(
        dest="command",
        metavar="<command>",
        title="Common commands",
        required=False,
        prog="4dmap",
    )

    sub.add_parser("version", parents=[json_flags], help="Print the version and author")
    p_doc = sub.add_parser(
        "doctor",
        parents=[json_flags],
        help="Self-check on this computer. No network",
    )
    sub.add_parser(
        "news-status",
        parents=[json_flags],
        help="AZNews standalone and 4DMap join status. Does not fetch a feed",
    )
    p_news = sub.add_parser(
        "news",
        parents=[json_flags],
        help="Daily live news tracking and weekly historical event pinning",
        description="AZNEWS-DAILY-1.0. Impact is an integer 1..5. Links are related context, not causation.",
    )
    news_sub = p_news.add_subparsers(dest="news_cmd", metavar="<news-command>")
    p_nd = news_sub.add_parser("daily", parents=[json_flags], help="Run the live pass and one weekly backfill step")
    p_nd.add_argument("--items", default=None, help="JSON file of live news items")
    p_nd.add_argument("--fixtures", default=None, help="JSON file of archive fixtures for the backfill window")
    p_nd.add_argument("--now", default=None, help="UTC now as YYYY-MM-DD or YYYY-MM-DDTHH:MM:SSZ")
    p_nd.add_argument("--anchor", default=None, help="Optional first-run UTC anchor date")
    p_nd.add_argument("--network", action="store_true", help="Opt in to public archive fetch")
    p_ne = news_sub.add_parser("events", parents=[json_flags], help="List stored daily and historical events")
    p_ne.add_argument("--sort", choices=("date", "impact"), default="date")
    p_ne.add_argument("--min-impact", dest="min_impact", default=None)
    p_ne.add_argument("--max-impact", dest="max_impact", default=None)
    p_ne.add_argument("--origin", choices=("live", "backfill"), default=None)
    p_ne.add_argument("--category", default=None)
    p_ne.add_argument("--issue", default=None)
    p_ne.add_argument("--week", default=None)
    news_sub.add_parser("backfill-status", parents=[json_flags], help="Show the backwards weekly cursor and coverage gaps")
    news_sub.add_parser("issues", parents=[json_flags], help="List the current-issues registry")
    p_ns = news_sub.add_parser("sync", parents=[json_flags], help="Pull verified events and cross-lattice points from runtime")
    p_ns.add_argument("--runtime-url", dest="runtime_url", default="https://aziel-runtime.vibelock.workers.dev")
    p_azc_status = sub.add_parser(
        "azconsequence-status",
        parents=[json_flags],
        help=argparse.SUPPRESS,
        description="Show the AZConsequence Plane C pattern-chain status.",
    )
    p_azc_status.add_argument("-o", "--output", help="Write the machine JSON to this file")
    p_azc_in = sub.add_parser(
        "azconsequence-ingest",
        parents=[json_flags],
        help=argparse.SUPPRESS,
        description="Ingest a 4dm.pattern_chain.azconsequence.v1 envelope as a Plane C scenario link.",
    )
    p_azc_in.add_argument("--envelope", required=True, help="JSON file of one pattern-chain envelope")
    p_azc_in.add_argument("-o", "--output", help="Write the machine JSON to this file")
    p_azc_ver = sub.add_parser(
        "azconsequence-verify",
        parents=[json_flags],
        help=argparse.SUPPRESS,
        description="Verify the AZConsequence pattern chain.",
    )
    p_azc_ver.add_argument("--chain", default=None, help="Optional pattern-chain JSON file")
    p_azc_ver.add_argument("-o", "--output", help="Write the machine JSON to this file")
    p_azc_ex = sub.add_parser(
        "azconsequence-export",
        parents=[json_flags],
        help=argparse.SUPPRESS,
        description="Export the AZConsequence pattern chain as JSON.",
    )
    p_azc_ex.add_argument("-o", "--output", help="Write the machine JSON to this file")
    p_azc_im = sub.add_parser(
        "azconsequence-import",
        parents=[json_flags],
        help=argparse.SUPPRESS,
        description="Import an AZConsequence pattern-chain JSON bundle.",
    )
    p_azc_im.add_argument("--bundle", required=True, help="Pattern-chain JSON file to import")
    p_azc_im.add_argument("-o", "--output", help="Write the machine JSON to this file")
    p_azc_cross = sub.add_parser(
        "azconsequence-cross",
        parents=[json_flags],
        help=argparse.SUPPRESS,
        description="Emit or verify a 4DM-CROSS-LATTICE-V1 bridge point.",
    )
    p_azc_cross.add_argument("--point", default=None, help="JSON file of a cross-lattice point to verify")
    p_azc_cross.add_argument("-o", "--output", help="Write the machine JSON to this file")
    p_ui = sub.add_parser(
        "ui",
        help=f"Open the local workbench at http://{LOOPBACK}:{DEFAULT_PORT}/",
    )
    p_ui.add_argument("--host", default=LOOPBACK, help="Loopback address (127.0.0.1)")
    p_ui.add_argument("--port", type=port_number, default=DEFAULT_PORT, help=f"Port (default {DEFAULT_PORT})")
    sub.add_parser("server", help=argparse.SUPPRESS)
    p_shadow = sub.add_parser(
        "shadow",
        parents=[json_flags],
        help="Show links written by ShadowLock, a separate Softwares",
        description="Read ~/.shadowlock/links.json. ShadowLock is a separate Softwares. 4DMap only reads the file.",
        epilog="Example: 4dmap shadow --links examples/shadowlock-links.json",
    )
    p_shadow.add_argument(
        "--links",
        default=None,
        help="Link file. Default: ~/.shadowlock/links.json or SHADOWLOCK_LINKS",
    )

    def add_cards(target: argparse.ArgumentParser) -> None:
        target.add_argument("--cards", help="JSON file of existing cards")
        target.add_argument("-o", "--output", help="Write the machine JSON to this file")

    p_pin = sub.add_parser(
        "pin",
        parents=[json_flags],
        help="Pin a clock, interval, trajectory, or pattern card",
        description="Pin a card on T, Δ, Γ, or Π.",
        epilog="Example: 4dmap pin --t 2026-09-10T00:00:00Z --src synthetic",
    )
    p_pin.add_argument("--t", default=None, help="Clock value, such as 2026-09-10T00:00:00Z")
    p_pin.add_argument("--axis", default="T", help="T, DELTA, GAMMA, or PI")
    p_pin.add_argument("--src", default="operator", help="Source cite")
    p_pin.add_argument("--note", default="T pin", help="Short note stored on the card")
    p_pin.add_argument("--value", default=None, help="Axis value when it is not a clock time")
    add_cards(p_pin)

    p_span = sub.add_parser(
        "span",
        parents=[json_flags],
        help="Span an interval between two pins",
        description="Span an interval between two cards already in --cards.",
    )
    p_span.add_argument("--from-id", required=True, help="Id of the first card")
    p_span.add_argument("--to-id", required=True, help="Id of the second card")
    add_cards(p_span)

    p_join = sub.add_parser(
        "join",
        parents=[json_flags],
        help="Join two cards with an allowed type",
        description="Join two cards with an allowed type such as T-DELTA or T-PI.",
    )
    p_join.add_argument("--left", required=True, help="Left card id")
    p_join.add_argument("--right", required=True, help="Right card id")
    p_join.add_argument("--type", dest="join_type", required=True, help="Join type, such as T-DELTA")
    add_cards(p_join)

    p_fork = sub.add_parser(
        "fork",
        parents=[json_flags],
        help=argparse.SUPPRESS,
        description="Keep a sibling branch. Both branches stay.",
    )
    p_fork.add_argument("--id", required=True, help="Card id to fork")
    add_cards(p_fork)

    p_walk = sub.add_parser(
        "walk",
        parents=[json_flags],
        help="Walk previous hashes from a tip",
        description="Walk previous hashes from a tip id.",
    )
    p_walk.add_argument("--tip", required=True, help="Tip card id")
    add_cards(p_walk)

    p_lens = sub.add_parser(
        "lens",
        parents=[json_flags],
        help=argparse.SUPPRESS,
        description="Apply a lens. An empty or missed query returns Π-EMPTY.",
    )
    p_lens.add_argument("--query", default="", help="Text to look for")
    add_cards(p_lens)

    p_cap = sub.add_parser(
        "cap",
        parents=[json_flags],
        help=argparse.SUPPRESS,
        description="Apply the ZionPattern cap of 0.75.",
    )
    p_cap.add_argument("--score", type=float, required=True, help="Number to cap")

    p_demo = sub.add_parser(
        "demo",
        parents=[json_flags],
        help="Print the synthetic example",
        description="Print the synthetic example. It is not a real case.",
    )
    p_demo.add_argument("-o", "--output", help="Write the machine JSON to this file")

    p_export = sub.add_parser(
        "export",
        parents=[json_flags],
        help=argparse.SUPPRESS,
        description="Export cards as 4DM-CARD JSON.",
    )
    add_cards(p_export)
    p_import = sub.add_parser(
        "import",
        parents=[json_flags],
        help=argparse.SUPPRESS,
        description="Import 4DM-CARD JSON. Hashes that do not match are refused.",
    )
    p_import.add_argument("--bundle", required=True, help="JSON file to import")
    add_cards(p_import)
    p_frame = sub.add_parser(
        "frame-status",
        parents=[json_flags],
        help=argparse.SUPPRESS,
        description="Show inspection-frame status.",
    )
    add_cards(p_frame)
    p_axis = sub.add_parser(
        "axis-describe",
        parents=[json_flags],
        help=argparse.SUPPRESS,
        description="Describe T, Δ, Γ, and Π.",
    )
    p_axis.add_argument("--axis", default=None, help="One axis, or all when omitted")
    add_cards(p_axis)
    p_trace = sub.add_parser(
        "walk-trace",
        parents=[json_flags],
        help=argparse.SUPPRESS,
        description="Walk a tip and include axis receipts.",
    )
    p_trace.add_argument("--tip", required=True, help="Tip card id")
    add_cards(p_trace)
    p_chain = sub.add_parser(
        "verify-chain",
        parents=[json_flags],
        help=argparse.SUPPRESS,
        description="Verify the previous-hash chain from a tip.",
    )
    p_chain.add_argument("--tip", required=True, help="Tip card id")
    add_cards(p_chain)
    p_vh = sub.add_parser(
        "verify-hash",
        parents=[json_flags],
        help=argparse.SUPPRESS,
        description="Verify one card hash.",
    )
    p_vh.add_argument("--id", default=None, help="Card id")
    add_cards(p_vh)
    p_mc = sub.add_parser(
        "memory-cite",
        parents=[json_flags],
        help=argparse.SUPPRESS,
        description="Cite memory fabric on a card. The card itself stays unchanged.",
    )
    p_mc.add_argument("--id", required=True, help="Card id")
    add_cards(p_mc)
    p_mo = sub.add_parser(
        "memory-observe",
        parents=[json_flags],
        help=argparse.SUPPRESS,
        description="Build a memory observe packet from a card.",
    )
    p_mo.add_argument("--id", required=True, help="Card id")
    add_cards(p_mo)

    p_lib = sub.add_parser(
        "library-pin",
        parents=[json_flags],
        help=argparse.SUPPRESS,
        description="Pin a library event on the lattice.",
    )
    p_lib.add_argument("--event", required=True, help="Event name")
    p_lib.add_argument("--date", required=True, help="Paper date")
    p_lib.add_argument("--lat", default=None, help="Latitude")
    p_lib.add_argument("--lon", default=None, help="Longitude")
    p_lib.add_argument("--gazetteer-id", dest="gazetteer_id", default=None, help="Gazetteer id")
    p_lib.add_argument("--doc-id", dest="doc_id", default=None, help="Document id")
    p_lib.add_argument("--surface", default="MOCK", choices=("REAL", "MOCK"), help="MOCK or REAL")
    p_lib.add_argument("--src", default="aziel-corpus", help="Source cite")
    p_lib.add_argument("--note", default=None, help="Short note")
    p_lib.add_argument("--who", default=None, help="Person labels, separated by commas")
    p_lib.add_argument("--place", default=None, help="Place words from the report")
    p_lib.add_argument("--cause", default=None, help="Named cause, when the report gives one")
    p_lib.add_argument("--uploads", default=None, help="SHA-256 hashes, separated by commas")
    add_cards(p_lib)

    p_area = sub.add_parser(
        "area",
        parents=[json_flags],
        help=argparse.SUPPRESS,
        description="Estimate a shaded area around a reported anchor. Not an exact point.",
    )
    p_area.add_argument("--event", default=None, help="Event name")
    p_area.add_argument("--date", required=True, help="Paper date")
    p_area.add_argument("--lat", required=True, help="Reported latitude")
    p_area.add_argument("--lon", required=True, help="Reported longitude")
    p_area.add_argument("--place", default=None, help="Place words from the report")
    p_area.add_argument("--note", default=None, help="Extra report words")
    p_area.add_argument("--year", default=None, help="Era year for border names")

    p_plot = sub.add_parser(
        "plot",
        parents=[json_flags],
        help=argparse.SUPPRESS,
        description="List lattice pins and trajectories.",
    )
    add_cards(p_plot)

    p_pos = sub.add_parser(
        "possibility",
        parents=[json_flags],
        help=argparse.SUPPRESS,
        description="Show a labeled possibility on a card. Possibility and Bayesian stay separate.",
    )
    p_pos.add_argument("--id", default=None, help="Card id")
    p_pos.add_argument("--bayesian", type=float, default=None, help="Optional labeled Bayesian value")
    add_cards(p_pos)

    p_pr = sub.add_parser(
        "pattern-recall",
        parents=[json_flags],
        help=argparse.SUPPRESS,
        description="Recall patterns from the hashchain lattice.",
    )
    add_cards(p_pr)

    p_tip = sub.add_parser(
        "lattice-tip",
        parents=[json_flags],
        help=argparse.SUPPRESS,
        description="List lattice tips.",
    )
    add_cards(p_tip)

    p_poi = sub.add_parser(
        "poison-refuse",
        parents=[json_flags],
        help=argparse.SUPPRESS,
        description="Append a poison feature hash to the refuse set.",
    )
    p_poi.add_argument("--feature-h", dest="feature_h", default=None, help="Feature hash")
    p_poi.add_argument("--event", default=None, help="Event name")
    p_poi.add_argument("--date", default=None, help="Paper date")
    p_poi.add_argument("--lat", default=None, help="Latitude")
    p_poi.add_argument("--lon", default=None, help="Longitude")
    p_poi.add_argument("--gazetteer-id", dest="gazetteer_id", default=None, help="Gazetteer id")
    add_cards(p_poi)

    p_nb = sub.add_parser(
        "neighbor-cite",
        parents=[json_flags],
        help=argparse.SUPPRESS,
        description="Cite the Aziel Digital Library on a card.",
    )
    p_nb.add_argument("--id", required=True, help="Card id")
    add_cards(p_nb)

    p_hist = sub.add_parser(
        "history",
        parents=[json_flags],
        help="Stage, admit, list, or verify History Lock records",
        description="History Lock: stage source bytes, admit or refuse, list, verify.",
    )
    hist_sub = p_hist.add_subparsers(dest="history_cmd", metavar="<history-command>")
    p_hs = hist_sub.add_parser("stage", parents=[json_flags], help="Stage source bytes")
    p_hs.add_argument("--text", default=None, help="Source text")
    p_hs.add_argument("--selector", default=None, help="Exact selector")
    p_hs.add_argument("--rights", dest="rights_status", default="approved", help="Rights status")
    p_hs.add_argument("--source-class", dest="source_class", default="first_hand")
    p_hs.add_argument("--literal", default=None)
    p_ha = hist_sub.add_parser("admit", parents=[json_flags], help="Admit a staged candidate")
    p_ha.add_argument("--id", required=True, help="Candidate id")
    p_ha.add_argument("--selector", default=None)
    hist_sub.add_parser("list", parents=[json_flags], help="List admitted observations")
    hist_sub.add_parser("verify", parents=[json_flags], help="Verify History Lock rails")
    p_hr = hist_sub.add_parser("refuse", parents=[json_flags], help="Refuse a candidate")
    p_hr.add_argument("--id", required=True)

    p_mesh = sub.add_parser(
        "mesh",
        parents=[json_flags],
        help="List layers, run patterns, checkpoint, export, import",
        description="Pattern Mesh registry, jobs, checkpoints, export/import.",
    )
    mesh_sub = p_mesh.add_subparsers(dest="mesh_cmd", metavar="<mesh-command>")
    mesh_sub.add_parser("layers", parents=[json_flags], help="List 128 layers")
    p_ml = mesh_sub.add_parser("layer", parents=[json_flags], help="Layer status")
    p_ml.add_argument("--id", required=True, help="Layer id such as CIV-01")
    p_mr = mesh_sub.add_parser("register", parents=[json_flags], help="Register a pattern spec")
    p_mr.add_argument("--spec", required=True, help="JSON pattern spec")
    p_mrun = mesh_sub.add_parser("run", parents=[json_flags], help="Run a registered pattern")
    p_mrun.add_argument("--spec-hash", dest="spec_hash", required=True)
    p_ms = mesh_sub.add_parser("status", parents=[json_flags], help="Job status")
    p_ms.add_argument("--job-id", dest="job_id", required=True)
    mesh_sub.add_parser("checkpoint", parents=[json_flags], help="Emit a signed checkpoint")
    mesh_sub.add_parser("export", parents=[json_flags], help="Export History Lock bundle")
    p_mi = mesh_sub.add_parser("import", parents=[json_flags], help="Import History Lock bundle")
    p_mi.add_argument("--bundle", required=True)
    mesh_sub.add_parser("pattern", parents=[json_flags], help="List meta-pattern functions")

    p_xl = sub.add_parser(
        "cross-lattice",
        parents=[json_flags],
        help="Append, verify, export, or import cross-lattice points",
    )
    xl_sub = p_xl.add_subparsers(dest="xl_cmd", metavar="<cross-lattice-command>")
    xl_sub.add_parser("golden", parents=[json_flags], help="Print the golden cross-lattice vector")
    p_xv = xl_sub.add_parser("verify", parents=[json_flags], help="Verify a point or chain")
    p_xv.add_argument("--bundle", default=None)
    xl_sub.add_parser("export", parents=[json_flags], help="Export cross-lattice points")
    p_xi = xl_sub.add_parser("import", parents=[json_flags], help="Import a cross-lattice bundle")
    p_xi.add_argument("--bundle", required=True)
    p_xs = xl_sub.add_parser("sync", parents=[json_flags], help="Preview FragGate sync; remote writes off by default")
    p_xs.add_argument("--authorized", action="store_true")
    p_xs.add_argument("--confirm", action="store_true")
    p_xs.add_argument("--write", action="store_true", help="Request a remote write; still requires authorized and confirm")

    p_audit = sub.add_parser("audit", parents=[json_flags], help="Run an HA-01..HA-23 engine")
    p_audit.add_argument("--engine", required=True, help="HA-01 .. HA-23")
    p_audit.add_argument("--payload", default="{}", help="JSON payload")
    return parser


def _load_json_file(path: str | None) -> Any:
    if not path:
        return None
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _run_news(args: argparse.Namespace, as_json: bool) -> int:
    from .ops import dispatch

    try:
        cmd = getattr(args, "news_cmd", None) or "events"
        if cmd == "daily":
            payload: dict[str, Any] = {}
            items = _load_json_file(getattr(args, "items", None))
            fixtures = _load_json_file(getattr(args, "fixtures", None))
            if items is not None:
                payload["items"] = items if isinstance(items, list) else items.get("items") or items.get("events") or []
            if fixtures is not None:
                payload["fixtures"] = fixtures if isinstance(fixtures, list) else fixtures.get("items") or fixtures.get("fixtures") or []
            if getattr(args, "now", None):
                payload["now"] = args.now
            if getattr(args, "anchor", None):
                payload["anchor"] = args.anchor
            if getattr(args, "network", False):
                payload["network"] = True
            result = dispatch("news_daily_run", payload)
        elif cmd == "backfill-status":
            result = dispatch("news_backfill_status", {})
        elif cmd == "issues":
            result = dispatch("news_issues_list", {})
        elif cmd == "sync":
            result = dispatch("news_sync", {"runtime_url": getattr(args, "runtime_url", None)})
        else:
            payload = {
                "sort": getattr(args, "sort", None) or "date",
                "min_impact": getattr(args, "min_impact", None),
                "max_impact": getattr(args, "max_impact", None),
                "origin": getattr(args, "origin", None),
                "category": getattr(args, "category", None),
                "issue": getattr(args, "issue", None),
                "week": getattr(args, "week", None),
            }
            payload = {key: value for key, value in payload.items() if value not in (None, "")}
            result = dispatch("news_events_list", payload)
        return _emit(result, None, as_json, "news")
    except CliUsage as err:
        print(err.message, file=sys.stderr)
        return 2
    except CardError as err:
        if as_json:
            print(json.dumps(err.as_dict(), indent=2))
        else:
            print(_refuse_text(err), file=sys.stderr, end="")
        return 2
    except (OSError, json.JSONDecodeError) as err:
        print(str(err), file=sys.stderr)
        return 2


def _run_extension(args: argparse.Namespace, as_json: bool) -> int:
    from .ops import dispatch

    try:
        if args.command == "history":
            cmd = getattr(args, "history_cmd", None) or "list"
            if cmd == "stage":
                payload = {
                    "text": args.text or args.literal or "",
                    "selector": args.selector,
                    "rights_status": args.rights_status,
                    "source_class": args.source_class,
                    "literal": args.literal or args.text,
                }
                result = dispatch("history_source_stage", payload)
            elif cmd == "admit":
                result = dispatch("history_admit", {"candidate_id": args.id, "selector": args.selector})
            elif cmd == "refuse":
                result = dispatch("history_refuse", {"candidate_id": args.id})
            elif cmd == "verify":
                result = dispatch("history_verify", {})
            else:
                result = dispatch("history_event_list", {})
        elif args.command == "mesh":
            cmd = getattr(args, "mesh_cmd", None) or "layers"
            if cmd in {"layers", "pattern"}:
                result = dispatch("mesh_layer_list", {})
            elif cmd == "layer":
                result = dispatch("mesh_layer_status", {"layer_id": args.id})
            elif cmd == "register":
                result = dispatch("mesh_pattern_register", {"spec": json.loads(args.spec)})
            elif cmd == "run":
                result = dispatch("mesh_pattern_run", {"spec_hash": args.spec_hash, "cas": False})
            elif cmd == "status":
                result = dispatch("mesh_job_status", {"job_id": args.job_id})
            elif cmd == "checkpoint":
                result = dispatch("mesh_checkpoint", {})
            elif cmd == "export":
                result = dispatch("mesh_export", {})
            elif cmd == "import":
                bundle = json.loads(Path(args.bundle).read_text(encoding="utf-8"))
                result = dispatch("mesh_import", {"bundle": bundle})
            else:
                raise CliUsage("Unknown mesh command. Try: 4dmap mesh layers")
        elif args.command == "cross-lattice":
            cmd = getattr(args, "xl_cmd", None) or "golden"
            if cmd == "golden":
                result = dispatch("cross_lattice_golden", {})
            elif cmd == "verify":
                if args.bundle:
                    raw = Path(args.bundle).read_text(encoding="utf-8")
                    result = dispatch("cross_lattice_verify", {"points": json.loads(raw).get("points") if raw.strip().startswith("{") else None, "bundle": raw})
                    if result.get("ok") is not True:
                        from .cross_lattice import import_bundle, verify_cross_chain

                        result = {"ok": True, **verify_cross_chain(import_bundle(raw))}
                else:
                    result = dispatch("cross_lattice_golden", {})
                    result = dispatch("cross_lattice_verify", result["point"])
            elif cmd == "export":
                result = dispatch("cross_lattice_export", {})
            elif cmd == "import":
                raw = Path(args.bundle).read_text(encoding="utf-8")
                result = dispatch("cross_lattice_import", {"bundle": raw})
            elif cmd == "sync":
                result = dispatch(
                    "cross_lattice_sync",
                    {
                        "authorized": bool(args.authorized),
                        "confirm": bool(args.confirm),
                        "dry_run": not bool(args.write),
                    },
                )
            else:
                raise CliUsage("Unknown cross-lattice command. Try: 4dmap cross-lattice golden")
        else:
            payload = json.loads(args.payload)
            if not isinstance(payload, dict):
                raise CliUsage("JSON payload must be an object")
            payload["engine"] = args.engine
            result = dispatch("audit_engine", payload)
        output = getattr(args, "output", None)
        if output:
            return _emit(result, output, True, args.command)
        if as_json or args.command != "history":
            return _emit(result, None, True if as_json or args.command != "history" else as_json, args.command)
        return _emit(result, None, as_json, args.command)
    except CliUsage as err:
        print(err.message, file=sys.stderr)
        return 2
    except CardError as err:
        if as_json:
            print(json.dumps(err.as_dict(), indent=2))
        else:
            print(_refuse_text(err), file=sys.stderr, end="")
        return 2
    except json.JSONDecodeError as err:
        print(f"JSON payload is not valid: {err}", file=sys.stderr)
        return 2


def _azconsequence_cli(args: argparse.Namespace, as_json: bool) -> int:
    from .azconsequence import MAX_CHAIN_FILE_BYTES, durable_run, parse_json
    from .chainfile import load_cards

    command = str(args.command)
    op = command.replace("-", "_")
    try:
        payload: dict = {}
        if command == "azconsequence-ingest":
            payload = {"envelope": parse_json(Path(args.envelope).read_text(encoding="utf-8"))}
        elif command == "azconsequence-verify" and getattr(args, "chain", None):
            data = parse_json(Path(args.chain).read_text(encoding="utf-8"), max_bytes=MAX_CHAIN_FILE_BYTES)
            payload = data if isinstance(data, dict) else {"entries": data}
        elif command == "azconsequence-import":
            payload = {"bundle": parse_json(Path(args.bundle).read_text(encoding="utf-8"), max_bytes=MAX_CHAIN_FILE_BYTES)}
        elif command == "azconsequence-cross" and getattr(args, "point", None):
            payload = {"point": parse_json(Path(args.point).read_text(encoding="utf-8"))}
        cards = load_cards()
        result = durable_run(op, payload, cards)
        output = getattr(args, "output", None)
        if output:
            return _emit(result, output, True, command)
        return _emit(result, None, as_json, command)
    except FileNotFoundError as err:
        missing = getattr(err, "filename", None) or "that path"
        print(f'No file at "{missing}". Check the path and try again.', file=sys.stderr)
        return 2
    except CardError as err:
        if as_json:
            print(json.dumps(err.as_dict(), indent=2))
        else:
            print(_refuse_text(err), file=sys.stderr, end="")
        return 2


def _refuse_text(err: CardError) -> str:
    return f"{err.message}\nTry: 4dmap --help\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    raw = list(argv) if argv is not None else None
    if raw == []:
        print(_welcome(), end="")
        return 0
    args = parser.parse_args(raw)

    if not args.command:
        if _wants_json(args):
            print(
                json.dumps(
                    {
                        "ok": True,
                        "product": PRODUCT,
                        "version": __version__,
                        "author": AUTHOR,
                        "next": ["4dmap ui", "4dmap doctor", "4dmap --help"],
                    },
                    indent=2,
                )
            )
            return 0
        print(_welcome(), end="")
        return 0

    as_json = _wants_json(args)

    if args.command == "version":
        if as_json:
            print(json.dumps({"product": PRODUCT, "version": __version__, "author": AUTHOR}, indent=2))
        else:
            print(f"{PRODUCT} {__version__}")
            print(f"author {AUTHOR}")
        return 0

    if args.command == "doctor":
        from .doctor import run_doctor

        return run_doctor(as_json=as_json)

    if str(args.command or "").startswith("azconsequence-"):
        return _azconsequence_cli(args, as_json)

    if args.command in ("ui", "server"):
        from .server import cli_port_choice, port_in_use, serve

        host = getattr(args, "host", LOOPBACK)
        port, fallback = cli_port_choice(
            getattr(args, "port", DEFAULT_PORT), DEFAULT_PORT, argv=argv
        )
        try:
            serve(host=host, port=port, fallback=fallback)
        except OSError as exc:
            if not port_in_use(exc):
                raise
            print(
                f"Could not listen on {host}:{port}: address already in use "
                "(by 4DMap or another local app). Try: fourdmap ui --port <other port>",
                file=sys.stderr,
            )
            return 1
        return 0

    if args.command in {"history", "mesh", "cross-lattice", "audit"}:
        return _run_extension(args, as_json)

    if args.command == "news":
        return _run_news(args, as_json)

    if args.command == "shadow":
        from .shadowlinks import load_shadow_links, shadow_text

        result = load_shadow_links(getattr(args, "links", None))
        output = getattr(args, "output", None)
        if output or as_json:
            if not result.get("ok") and not output:
                print(json.dumps(result, indent=2, ensure_ascii=False))
                return 2
            return _emit(result, output, True, "shadow")
        if not result.get("ok"):
            print(shadow_text(result), file=sys.stderr, end="")
            return 2
        print(shadow_text(result), end="")
        return 0

    try:
        if args.command == "demo":
            from .example import EXAMPLE_CARDS

            result = {"ok": True, "synthetic": True, "cards": EXAMPLE_CARDS, "limitation": LIMITATION}
            if args.output:
                return _emit(result, args.output, True, "demo")
            return _emit(result, None, as_json, "demo")
        if args.command == "cap":
            result = dispatch("cap", {"score": args.score})
            return _emit(result, None, as_json, "cap")
        if args.command == "area":
            from .area import estimate_area

            payload = {k: v for k, v in vars(args).items() if k not in _SKIP_PAYLOAD and v is not None}
            result = estimate_area(payload)
            return _emit(result, None, as_json, "area")
        op_map = {
            "export": "card_export",
            "import": "card_import",
            "frame-status": "frame_status",
            "news-status": "news_status",
            "axis-describe": "axis_describe",
            "walk-trace": "walk_trace",
            "verify-chain": "verify_chain",
            "verify-hash": "verify_hash",
            "memory-cite": "memory_cite",
            "memory-observe": "memory_observe",
            "library-pin": "library_pin",
            "plot": "plot",
            "possibility": "possibility",
            "pattern-recall": "pattern_recall",
            "lattice-tip": "lattice_tip",
            "poison-refuse": "poison_refuse",
            "neighbor-cite": "neighbor_cite",
        }
        op = op_map.get(args.command, args.command)
        explicit_cards = getattr(args, "cards", None)
        using_lattice = not explicit_cards
        if using_lattice:
            from .chainfile import load_cards, save_cards

            cards = load_cards()
        else:
            cards = _load_cards(explicit_cards)
        payload = {k: v for k, v in vars(args).items() if k not in _SKIP_PAYLOAD and v is not None}
        if args.command == "import":
            payload["bundle"] = _load_cards(args.bundle)
            if isinstance(payload["bundle"], list):
                payload = {"cards": payload["bundle"]}
        if args.command == "possibility" and payload.get("bayesian") is not None:
            payload["bayesian"] = {"label": "bayesian", "value": payload["bayesian"], "cite": "cli"}
        result = dispatch(op, payload, cards)
        result["cards_out"] = cards
        if "card" in result and isinstance(result["card"], dict):
            cards = cards + [result["card"]]
            result["cards_out"] = cards
        if using_lattice and args.command == "import":
            seen = {card.get("h") for card in cards}
            for card in result.get("cards") or []:
                if isinstance(card, dict) and card.get("h") not in seen:
                    cards.append(card)
                    seen.add(card.get("h"))
            result["cards_out"] = cards
        if using_lattice:
            from .chainfile import save_cards

            written = save_cards(cards)
            result["lattice_file"] = str(written)
        output = getattr(args, "output", None)
        if output:
            return _emit(result, output, True, args.command)
        return _emit(result, None, as_json, args.command)
    except CliUsage as err:
        print(err.message, file=sys.stderr)
        return 2
    except CardError as err:
        if as_json:
            print(json.dumps(err.as_dict(), indent=2))
        else:
            print(_refuse_text(err), file=sys.stderr, end="")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
