-- Additive History Lock projections. Legacy lattice.json is untouched.
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;
PRAGMA recursive_triggers=ON;

CREATE TABLE IF NOT EXISTS objects (
  bytes_hash TEXT PRIMARY KEY,
  mime TEXT,
  size INTEGER NOT NULL,
  body BLOB NOT NULL
);

CREATE TABLE IF NOT EXISTS receipts (
  h TEXT PRIMARY KEY,
  rail TEXT NOT NULL,
  kind TEXT NOT NULL,
  id TEXT NOT NULL,
  seq TEXT NOT NULL,
  prev TEXT NOT NULL,
  recorded_at TEXT NOT NULL,
  payload_hash TEXT NOT NULL,
  body TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS receipts_rail_seq ON receipts(rail, seq);
CREATE INDEX IF NOT EXISTS receipts_prev ON receipts(prev);

CREATE TABLE IF NOT EXISTS candidates (
  id TEXT PRIMARY KEY,
  state TEXT NOT NULL,
  body TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS observations (
  id TEXT PRIMARY KEY,
  plane TEXT NOT NULL,
  lineage_group TEXT,
  body TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS deps (
  src TEXT NOT NULL,
  dst TEXT NOT NULL,
  PRIMARY KEY (src, dst)
);

CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY,
  status TEXT NOT NULL,
  body TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cross_points (
  h TEXT PRIMARY KEY,
  prev_cross TEXT NOT NULL,
  body TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS checkpoints (
  id TEXT PRIMARY KEY,
  body TEXT NOT NULL
);

CREATE TRIGGER IF NOT EXISTS receipts_no_update
BEFORE UPDATE ON receipts
BEGIN
  SELECT RAISE(ABORT, 'receipts are append-only');
END;

CREATE TRIGGER IF NOT EXISTS receipts_no_delete
BEFORE DELETE ON receipts
BEGIN
  SELECT RAISE(ABORT, 'receipts are append-only');
END;

CREATE TRIGGER IF NOT EXISTS cross_points_no_update
BEFORE UPDATE ON cross_points
BEGIN
  SELECT RAISE(ABORT, 'cross_points are append-only');
END;

CREATE TRIGGER IF NOT EXISTS cross_points_no_delete
BEFORE DELETE ON cross_points
BEGIN
  SELECT RAISE(ABORT, 'cross_points are append-only');
END;

CREATE TRIGGER IF NOT EXISTS checkpoints_no_update
BEFORE UPDATE ON checkpoints
BEGIN
  SELECT RAISE(ABORT, 'checkpoints are append-only');
END;

CREATE TRIGGER IF NOT EXISTS checkpoints_no_delete
BEFORE DELETE ON checkpoints
BEGIN
  SELECT RAISE(ABORT, 'checkpoints are append-only');
END;
