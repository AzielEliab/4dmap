"""Local SQLite persistence for History Lock. WAL. Append-only receipts.

Legacy ~/.4dmap/lattice.json remains the source of existing 4DM-CARD receipts.

Author: Aziel Eliab only.
"""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any

from ..card import CardError
from ..jcs import jcs_dumps

ENV_PATH = "FOURDMAP_HISTORY_DB"
MIGRATION = Path(__file__).resolve().parents[2] / "migrations" / "001_history_lock.sql"


def history_db_path() -> Path:
    override = os.environ.get(ENV_PATH)
    if override:
        return Path(override).expanduser()
    return Path.home() / ".4dmap" / "history.sqlite"


class HistoryStore:
    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path else history_db_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.path))
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.execute("PRAGMA recursive_triggers=ON")
        self._migrate()

    def _migrate(self) -> None:
        sql = MIGRATION.read_text(encoding="utf-8") if MIGRATION.is_file() else ""
        if sql:
            self.conn.executescript(sql)
        else:
            self.conn.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS objects (bytes_hash TEXT PRIMARY KEY, mime TEXT, size INTEGER NOT NULL, body BLOB NOT NULL);
                CREATE TABLE IF NOT EXISTS receipts (h TEXT PRIMARY KEY, rail TEXT NOT NULL, kind TEXT NOT NULL, id TEXT NOT NULL, seq TEXT NOT NULL, prev TEXT NOT NULL, recorded_at TEXT NOT NULL, payload_hash TEXT NOT NULL, body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS candidates (id TEXT PRIMARY KEY, state TEXT NOT NULL, body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS observations (id TEXT PRIMARY KEY, plane TEXT NOT NULL, lineage_group TEXT, body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS deps (src TEXT NOT NULL, dst TEXT NOT NULL, PRIMARY KEY (src, dst));
                CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, status TEXT NOT NULL, body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS cross_points (h TEXT PRIMARY KEY, prev_cross TEXT NOT NULL, body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS checkpoints (id TEXT PRIMARY KEY, body TEXT NOT NULL);
                CREATE TRIGGER IF NOT EXISTS receipts_no_update BEFORE UPDATE ON receipts BEGIN SELECT RAISE(ABORT, 'receipts are append-only'); END;
                CREATE TRIGGER IF NOT EXISTS receipts_no_delete BEFORE DELETE ON receipts BEGIN SELECT RAISE(ABORT, 'receipts are append-only'); END;
                CREATE TRIGGER IF NOT EXISTS cross_points_no_update BEFORE UPDATE ON cross_points BEGIN SELECT RAISE(ABORT, 'cross_points are append-only'); END;
                CREATE TRIGGER IF NOT EXISTS cross_points_no_delete BEFORE DELETE ON cross_points BEGIN SELECT RAISE(ABORT, 'cross_points are append-only'); END;
                CREATE TRIGGER IF NOT EXISTS checkpoints_no_update BEFORE UPDATE ON checkpoints BEGIN SELECT RAISE(ABORT, 'checkpoints are append-only'); END;
                CREATE TRIGGER IF NOT EXISTS checkpoints_no_delete BEFORE DELETE ON checkpoints BEGIN SELECT RAISE(ABORT, 'checkpoints are append-only'); END;
                """
            )
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def put_object(self, digest: str, body: bytes, mime: str | None = None) -> dict[str, Any]:
        existing = self.conn.execute("SELECT bytes_hash, size, mime FROM objects WHERE bytes_hash=?", (digest,)).fetchone()
        if existing:
            return {"bytes_hash": digest, "size": existing["size"], "mime": existing["mime"], "deduped": True}
        self.conn.execute(
            "INSERT INTO objects(bytes_hash, mime, size, body) VALUES (?,?,?,?)",
            (digest, mime, len(body), body),
        )
        self.conn.commit()
        return {"bytes_hash": digest, "size": len(body), "mime": mime, "deduped": False}

    def get_object(self, digest: str) -> bytes:
        row = self.conn.execute("SELECT body FROM objects WHERE bytes_hash=?", (digest,)).fetchone()
        if not row:
            raise CardError("NOT_FOUND", f"object {digest} not found")
        return bytes(row["body"])

    def append_receipt(self, receipt: dict[str, Any]) -> None:
        self.conn.execute(
            "INSERT INTO receipts(h, rail, kind, id, seq, prev, recorded_at, payload_hash, body) VALUES (?,?,?,?,?,?,?,?,?)",
            (
                receipt["h"],
                receipt["rail"],
                receipt["kind"],
                receipt["id"],
                receipt["seq"],
                receipt["prev"],
                receipt["recorded_at"],
                receipt["payload_hash"],
                json.dumps(receipt, ensure_ascii=False),
            ),
        )
        self.conn.commit()

    def receipts(self, rail: str | None = None) -> list[dict[str, Any]]:
        if rail:
            rows = self.conn.execute("SELECT body FROM receipts WHERE rail=? ORDER BY recorded_at, seq", (rail,)).fetchall()
        else:
            rows = self.conn.execute("SELECT body FROM receipts ORDER BY recorded_at, seq").fetchall()
        return [json.loads(row["body"]) for row in rows]

    def receipt_by_hash(self, h: str) -> dict[str, Any]:
        row = self.conn.execute("SELECT body FROM receipts WHERE h=?", (h,)).fetchone()
        if not row:
            raise CardError("NOT_FOUND", f"receipt {h} not found")
        return json.loads(row["body"])

    def tips(self, rail: str) -> list[str]:
        rows = self.receipts(rail)
        prevs = {r["prev"] for r in rows}
        hashes = [r["h"] for r in rows]
        return [h for h in hashes if h not in prevs]

    def next_seq(self, rail: str, prev: str) -> str:
        rows = [r for r in self.receipts(rail) if r.get("prev") == prev]
        if not rows:
            # seq is per-rail monotonic on each branch; use count+1 of rail as fallback when genesis
            n = len(self.receipts(rail))
            return str(n + 1)
        return str(max(int(r["seq"]) for r in self.receipts(rail)) + 1)

    def put_candidate(self, cid: str, state: str, body: dict[str, Any], *, create: bool = False) -> None:
        existing = self.conn.execute("SELECT state, body FROM candidates WHERE id=?", (cid,)).fetchone()
        if existing and create:
            raise CardError("CANDIDATE_EXISTS", f"candidate {cid} already exists; re-stage cannot overwrite")
        if existing and existing["state"] == "admitted":
            prior = json.loads(existing["body"])
            if prior.get("obs_id") and state != "admitted":
                raise CardError("CANDIDATE_LOCKED", "Plane A admitted candidate cannot be overwritten")
        if existing:
            self.conn.execute(
                "UPDATE candidates SET state=?, body=? WHERE id=?",
                (state, json.dumps(body, ensure_ascii=False), cid),
            )
        else:
            self.conn.execute(
                "INSERT INTO candidates(id, state, body) VALUES (?,?,?)",
                (cid, state, json.dumps(body, ensure_ascii=False)),
            )
        self.conn.commit()

    def get_candidate(self, cid: str) -> dict[str, Any]:
        row = self.conn.execute("SELECT state, body FROM candidates WHERE id=?", (cid,)).fetchone()
        if not row:
            raise CardError("NOT_FOUND", f"candidate {cid} not found")
        data = json.loads(row["body"])
        data["state"] = row["state"]
        return data

    def list_candidates(self) -> list[dict[str, Any]]:
        rows = self.conn.execute("SELECT id, state, body FROM candidates").fetchall()
        out = []
        for row in rows:
            data = json.loads(row["body"])
            data["id"] = row["id"]
            data["state"] = row["state"]
            out.append(data)
        return out

    def put_observation(self, oid: str, plane: str, lineage: str | None, body: dict[str, Any]) -> None:
        existing = self.conn.execute("SELECT id FROM observations WHERE id=?", (oid,)).fetchone()
        if existing:
            raise CardError("OBS_EXISTS", f"observation {oid} already exists; overwrite refused")
        self.conn.execute(
            "INSERT INTO observations(id, plane, lineage_group, body) VALUES (?,?,?,?)",
            (oid, plane, lineage, json.dumps(body, ensure_ascii=False)),
        )
        self.conn.commit()

    def observation_by_id(self, oid: str) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT body FROM observations WHERE id=?", (oid,)).fetchone()
        if not row:
            return None
        return json.loads(row["body"])

    def observations(self, plane: str | None = None) -> list[dict[str, Any]]:
        if plane:
            rows = self.conn.execute("SELECT body FROM observations WHERE plane=?", (plane,)).fetchall()
        else:
            rows = self.conn.execute("SELECT body FROM observations").fetchall()
        return [json.loads(row["body"]) for row in rows]

    def add_dep(self, src: str, dst: str) -> None:
        self.conn.execute("INSERT OR IGNORE INTO deps(src, dst) VALUES (?,?)", (src, dst))
        self.conn.commit()

    def deps(self) -> list[tuple[str, str]]:
        rows = self.conn.execute("SELECT src, dst FROM deps").fetchall()
        return [(row["src"], row["dst"]) for row in rows]

    def put_job(self, jid: str, status: str, body: dict[str, Any]) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO jobs(id, status, body) VALUES (?,?,?)",
            (jid, status, json.dumps(body, ensure_ascii=False)),
        )
        self.conn.commit()

    def get_job(self, jid: str) -> dict[str, Any]:
        row = self.conn.execute("SELECT status, body FROM jobs WHERE id=?", (jid,)).fetchone()
        if not row:
            raise CardError("NOT_FOUND", f"job {jid} not found")
        data = json.loads(row["body"])
        data["status"] = row["status"]
        return data

    def append_cross(self, point: dict[str, Any]) -> None:
        self.conn.execute(
            "INSERT INTO cross_points(h, prev_cross, body) VALUES (?,?,?)",
            (point["h"], point["prev_cross"], json.dumps(point, ensure_ascii=False)),
        )
        self.conn.commit()

    def cross_points(self) -> list[dict[str, Any]]:
        rows = self.conn.execute("SELECT body FROM cross_points").fetchall()
        return [json.loads(row["body"]) for row in rows]

    def put_checkpoint(self, cid: str, body: dict[str, Any]) -> None:
        self.conn.execute(
            "INSERT INTO checkpoints(id, body) VALUES (?,?)",
            (cid, json.dumps(body, ensure_ascii=False)),
        )
        self.conn.commit()

    def get_checkpoint(self, cid: str) -> dict[str, Any]:
        row = self.conn.execute("SELECT body FROM checkpoints WHERE id=?", (cid,)).fetchone()
        if not row:
            raise CardError("NOT_FOUND", f"checkpoint {cid} not found")
        return json.loads(row["body"])
