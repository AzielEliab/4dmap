-- AZNEWS-DAILY-1.0 append-only SQLite store. Author: Aziel Eliab only.
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS daily_meta (
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
  event_id TEXT PRIMARY KEY,
  week INTEGER NOT NULL,
  origin TEXT NOT NULL,
  event_date TEXT NOT NULL,
  impact INTEGER NOT NULL,
  body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS annotations (
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  event_id TEXT NOT NULL,
  body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS issue_links (
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  event_id TEXT NOT NULL,
  issue_id TEXT NOT NULL,
  body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS current_issues (
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  issue_id TEXT NOT NULL,
  body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS coverage_gaps (
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  week INTEGER NOT NULL,
  body TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS daily_meta_no_update BEFORE UPDATE ON daily_meta BEGIN SELECT RAISE(ABORT, 'daily_meta is append-only'); END;
CREATE TRIGGER IF NOT EXISTS daily_meta_no_delete BEFORE DELETE ON daily_meta BEGIN SELECT RAISE(ABORT, 'daily_meta is append-only'); END;
CREATE TRIGGER IF NOT EXISTS events_no_update BEFORE UPDATE ON events BEGIN SELECT RAISE(ABORT, 'events are append-only'); END;
CREATE TRIGGER IF NOT EXISTS events_no_delete BEFORE DELETE ON events BEGIN SELECT RAISE(ABORT, 'events are append-only'); END;
CREATE TRIGGER IF NOT EXISTS annotations_no_update BEFORE UPDATE ON annotations BEGIN SELECT RAISE(ABORT, 'annotations are append-only'); END;
CREATE TRIGGER IF NOT EXISTS annotations_no_delete BEFORE DELETE ON annotations BEGIN SELECT RAISE(ABORT, 'annotations are append-only'); END;
CREATE TRIGGER IF NOT EXISTS issue_links_no_update BEFORE UPDATE ON issue_links BEGIN SELECT RAISE(ABORT, 'issue_links are append-only'); END;
CREATE TRIGGER IF NOT EXISTS issue_links_no_delete BEFORE DELETE ON issue_links BEGIN SELECT RAISE(ABORT, 'issue_links are append-only'); END;
CREATE TRIGGER IF NOT EXISTS current_issues_no_update BEFORE UPDATE ON current_issues BEGIN SELECT RAISE(ABORT, 'current_issues are append-only'); END;
CREATE TRIGGER IF NOT EXISTS current_issues_no_delete BEFORE DELETE ON current_issues BEGIN SELECT RAISE(ABORT, 'current_issues are append-only'); END;
CREATE TRIGGER IF NOT EXISTS coverage_gaps_no_update BEFORE UPDATE ON coverage_gaps BEGIN SELECT RAISE(ABORT, 'coverage_gaps are append-only'); END;
CREATE TRIGGER IF NOT EXISTS coverage_gaps_no_delete BEFORE DELETE ON coverage_gaps BEGIN SELECT RAISE(ABORT, 'coverage_gaps are append-only'); END;
