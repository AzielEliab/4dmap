# Changelog

## Unreleased — AZNEWS-DAILY-1.0 daily news and weekly historical pinning

Author: Aziel Eliab. Spec: AZNEWS-DAILY-1.0. Draft only. No production merge or deploy.

- Standalone daily live news tracking plus a fixed-anchor backwards weekly cursor. Week k covers `[A - 7k days, A - 7(k-1) days)` UTC.
- Impact is an integer 1..5 (`minor`/`local`/`national`/`multinational`/`global`) from classifier `AZNEWS-IMPACT-1.0`. Evidence `score` stays separate. JCS refuses floats.
- Major historical backfill pins events with impact >= 3. Empty or offline archives record honest coverage gaps and do not invent events.
- Current-issue links use relation `related_context` and do not claim causation.
- CLI `4dmap news daily|events|backfill-status|issues|sync`. Local `GET /v1/aznews/events|backfill|issues`. Hosted worker proxies those reads through `AZIEL_RUNTIME` and fail-closes writes.
- Golden vectors `4DM-RECEIPT-V1`, `4DM-CROSS-LATTICE-V1`, and `4DM-PATTERN-AZCONSEQUENCE-V1` stay unchanged.
- Import and sync recompute `event_id` and refuse forged rows. Local POST `/v1/` requires loopback Host, optional loopback Origin, and JSON Content-Type. Query integers refuse non-integers. Live items stay in the live window or the current backfill window. Hosted import/sync refuse. Source URLs are http/https only. The hosted proxy requires the `AZIEL_RUNTIME` binding and JSON upstream.
- Import, sync, and read validate every stored event field, including categories, geo, window order, title identity, and source URLs. Import and sync run identity scanning. Live items dated from the fixed anchor through today stay live. An existing major event in the backfill window does not write an empty coverage gap. Malformed URLs and Unicode week digits refuse cleanly.
- Write and read validators match: `primary_source` may name any listed outlet, local inserts run the full event validator, Unicode titles keep a non-empty normalized form, punctuation-only titles refuse, unhashable `origin` values refuse, and imported events reject extra keys plus inconsistent windows.
- `news_sync` strips only the known runtime envelope fields `kind`, `tokens`, `issue_ids`, and `issue_links` before validation. Direct import still refuses those keys. Title normalization matches the shared NFKC + lowercase L/N/M token rule, including combining marks. Live events require `window.week == 0`; backfill events require `window.week >= 1`.

## Unreleased — Workbench 2.0 UI and map views

Author: Aziel Eliab. Spec: 4DM-WORKBENCH-2.0. Draft only. No production merge or deploy.

- Map-dominant workbench with layer tree, inspector, timeline, 12 views, themes, and three workspace modes.
- Honest satellite/historical/availability rules. Timeline generation counter. Local saved investigations.
- Hosted `/v1` stays stateless. Golden receipt and cross-lattice hashes unchanged.
- Local `ui.save` / `ui.load` validate `workspace_id`, contain paths, reject symlinks, and harden loopback POST headers. Audit mode stays read-only.
- Layer tree and selection boxes show clean human labels. Canonical registry IDs stay on `data-layer-id`, payloads, and Inspector detail.

## Unreleased — History Lock, Pattern Mesh, HA-01..HA-13, cross-lattice, and AZConsequence

Author: Aziel Eliab. Softwares bucket: Plain. Draft only. No production merge or deploy.

- Gate Zero: JCS SHA-256 `4DM-RECEIPT-V1` with golden vector `8046c30595941e10c93f398273e6b82876a5106629e30215caaa3c3117d7befb`.
- Four append-only rails, planes A/B/C, TimeSpec half-open intervals, SQLite persistence, CLI `4dmap history` and `4dmap mesh`.
- 128 layers / 16 domains / 16 meta-patterns. Unknown layers stay ABSENT or HELD.
- Historical Audit HA-01..HA-10, ChronoAtlas HA-11, Lost Trace HA-12, DepthTrace HA-13 on synthetic fixtures.
- Additive `4DM-CROSS-LATTICE-V1` golden vector `eef40e17e4effd2dcc10e73f0b5c0d48367ce71d5df841079cec1414aa27d3bc`. Legacy 4DM-CARD hashes and runtime dual-lattice hashes are cited, never rewritten.
- Hosted `/v1` stays stateless. New writes default OFF unless authorized and confirmed.
- Incoming `4dm.pattern_chain.azconsequence.v1` envelopes ingest on a separate append-only chain.
- `link_kind` is `scenario_link_only`. `baseline_promotion` stays false. `personal` stays false. `public_info` stays true.
- Hashes use RFC 8785 JCS with domain `4DM-PATTERN-AZCONSEQUENCE-V1`. Cross-lattice points use `4DM-CROSS-LATTICE-V1`.
- Legacy 4DM-CARD bytes, ids, and hashes stay unchanged. No public write endpoint.
- Import accepts only an exact prefix extension of the stored Plane C chain (`AZC-IMPORT-ROLLBACK` otherwise).
- CLI and loopback chain writes use an exclusive file lock and atomic replace.
- Incoming entries stay capped at 64 KiB. Stored chain files and import bundles use a separate larger limit.

## Unreleased — AZNews desk beside the inspection frame

Author: Aziel Eliab. Spec: 4DM-WP-1.0. Softwares bucket: Plain.

- `news_ingest` stores a story with no pin. `pin` still works with no story.
- `news_pin` and `news_open` are the join. A fixture or a supplied story does not mark it live.
- The join is marked live only after one complete fetched item is stored off the map and read back from the pin. 4DMap is not marked live. AZNews is not a Softwares card. This package does not fetch a feed and does not update AZ-OS, AZInterface, or aziel-runtime.

## 0.3.0 — library pin frames + hashchain lattice memory

Author: Aziel Eliab. Spec: 4DM-WP-1.0. Softwares bucket: Plain. Growth-ON.

### Aziel Digital Library pairing

- Accept/emit **4DM-PIN-FRAME** from library ingest: paper `date` × `event` × `lat`/`lon` or opaque `gazetteer_id`.
- Never uses upload time. Incomplete place+date refuses (`ANCHOR_INCOMPLETE`).
- Malformed / poison anchors refuse. Gazetteer ids are not DNS; no fake ICANN.
- Each pin is **REAL** or **MOCK**. Scores are not courtroom proof. Not GIS.

### Possibility vs Bayesian (labeled)

- `possibility` = time×geo plausibility. `bayesian` = cited belief input.
- Never collapsed into one unlabeled number (`SCORE_COLLAPSE`).
- Hooks write lattice-linked receipts (`prev` = pin hash). NO-REWRITE.

### Adaptive pattern memory = hashchain lattice

- `pattern_recall` walks tips / prev-hash / pin receipts. Not a detached ML store.
- Recurring event patterns are feature hashes only.
- `poison_refuse` appends a refuse-set card (feature hash only).
- `lattice_tip` lists append-only tips. `plot` draws pins + trajectories (inspection, not GIS).
- `neighbor_cite` cites Aziel Digital Library + inspection companions on a declared card.

### Dual surface + discovery

- Worker UI + local `4dmap ui`: library ingest form, REAL/MOCK plot, labeled scores.
- OpenAPI / MCP / skill list the new ops. Growth-ON because Worker discovery changed.
- Counted tarball: `4dmap-0.3.0.tar.gz`.

Demo path: library ingest JSON → `POST /v1/library_pin` → 4DM-PIN-FRAME on T. Cite https://www.azielcorpuslibrary.net/map and `/v1/verify-geo`.

## 0.2.0 — inspection-frame capability pack

Author: Aziel Eliab. Spec: 4DM-WP-1.0. Softwares bucket: Plain.

### Axis frame

- `pin` / `card_pin` write T, Δ, Γ, or Π (default T).
- `span` / `card_span` record from/to axes on the Δ receipt.
- `walk` returns per-step axis traces; `walk_trace` is the explicit receipt walk.
- Every write that produces a card attaches a non-hashed **4DM-CARD** receipt (axis, glyph, src, companion cite). Canonical `h` is unchanged.

### Companion cites

- TemporalLock, StaticClock, ChronoLock, TrajectoryLock, SpectralLock are **inspection inputs only**.
- Typed joins and spans cite `src` companions. Products are not merged. No second door.

### New FragGate-safe ops (LIVE_OPS)

- `card_new`, `card_export`, `card_import` (4DM-CARD-JSON)
- `frame_status` (MASTER-33: `domains_are_doors:false`, inspection after AZPIPE)
- `axis_describe`
- `walk_trace`, `verify_chain`, `verify_hash`
- FragGate aliases: `card_pin`, `card_span`, `card_join`, `card_walk`, `card_list`

Refused: `truth_score`, `lumen_panel`, `invent_mark`, `backdate_class`, `wipe`, `purge`, `delete_all`, `merge_products`, `enable_door`.

### Dual surface

- Worker UI (black/gold): pin across axes, companion src select, walk/trace/verify, frame status, axis describe, JSON export/import.
- OpenAPI, MCP, skill, `/llms.txt`, `cite.json` updated.
- Counted tarball name: `4dmap-0.2.0.tar.gz`.
- Hosted `workers/download-tracker/public/4dmap-0.2.0.tar.gz` as Worker `DEFAULT_ASSET` (rebuild: `tools/pack_counted_tarball.sh`). Nested `*.tar.gz` omitted. Fixes 404 `asset not hosted` when catalog/runtime ask for 0.2.0.
- Local `4dmap ui` workbench mirrors the new ops.

### AKM-TRIAD-1.0 fabric pairing (optional)

- `memory_cite` / `memory_observe` build a fabric cite or FragGate observation packet from a 4DM-CARD.
- AKM is LIVE fabric — not a Softwares-tab slug, not a companion software, not a second door.
- Posterior ≠ truth. No history rewrite. Card `h` / `prev` unchanged.
- Agent path for memory writes remains FragGate `memory_*`.

### Framing

- Mesh stays default-off. GET never enables.
- 4DMap remains an inspection frame, not a Softwares door. FragGate is THE single door.
- Pipeline copy uses Internal Domain Layer (`domains_are_doors:false`). Domain Door wording scrubbed.

## 0.1.0

Initial dual-surface Worker UI + Python engine (pin/span/join/walk).
