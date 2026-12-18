# 4DM-LAYER-CONTRACT-1.0 — 4DMap Data-Layer Contract (Phase 0 & Phase 1)

**Author:** Aziel Eliab  
**Product:** 4DMap (`4DM-WP-1.0`)  
**Status:** Contract & Phase 1 MVP catalog (`installed: false`, `engine_installed: false`, `live: false`)

## Purpose

`4DM-LAYER-CONTRACT-1.0` defines how open geospatial and temporal datasets map onto the existing 4DMap four-axis inspection frame (`T`, `Δ`, `Γ`, `Π`) with zero spend, fail-closed provenance, explicit epistemic badges, and honest empty-era gaps.

Nothing in this contract turns 4DMap into a truth engine, Lumen, GIS, or LIVE fabric.

## Hard Invariants

1. **Honesty flags stay `false`:** `installed: false`, `engine_installed: false`, `live: false`. Any attempt to flip them raises `4DM-HONESTY-REFUSE`.
2. **Forbidden outputs refused:** `truth_score` (`4DM-TRUTH-REFUSE`) and `lumen_panel` (`4DM-LUMEN-REFUSE`) are never emitted.
3. **No invented marks:** `invent_mark` stays refused (`4DM-INVENT-REFUSE`). Pin only what the cited source file declares.
4. **Backdate rule intact (`4DM-BACKDATE-REFUSE`):** `Γ` class declarations are stamped at ingest time (`declared_at >= card genesis`), while the historical epoch being described rides on `T` (`valid_from`, `valid_to`). Deep-time BCE years use signed ISO years (e.g., `-9999` or `-009999-01-01` for 10,000 BCE).
5. **No hash, no card (`4DM-HASH-REQUIRED`):** Every `source` block must carry a 64-character lowercase hex `sha256` content hash. Test fixtures must explicitly set `fixture: true` and never fabricate live upstream hashes.
6. **Commercial-safe by default (`4DM-NONCOMMERCIAL-REFUSE`):** Datasets with `commercial_ok: false` are excluded by default unless explicitly opted in.
7. **Zero spend / keyless:** No Cesium ion tokens, no paid APIs, no requester-pays buckets. Public names use `.aziel` only.

## Epistemic Ladder

Every data-layer card declares one of six epistemic tags:

| Tag | Meaning | Examples | Display |
| --- | --- | --- | --- |
| `OBSERVED` | Recorded by an instrument or human at the time (or modern reference snapshot) | Natural Earth, GEBCO TID, Landsat, ICOADS | Plain pin / badge |
| `RECONSTRUCTED` | Observations plus statistical infill | NOAA ERSST v5 | Labeled `RECONSTRUCTED` |
| `MODELED` | Estimated from proxies and historical models | HYDE 3.3 | Labeled `MODELED`; never shown as observed |
| `PROJECTED` | Source estimate of a future epoch | Future projections | Separate label outside observed timeline |
| `POSSIBILITY` | Labeled time × geo possibility kept apart | Inferred route | Only via `possibility` op, never as a pin |
| `ABSENT` | No source covers this place and time (or layer is `HELD`) | Pre-1854 ERSST, Flight Tracks | `gap` / `Π-EMPTY`, drawn as empty, never infilled |

## Existing FragGate `4dmap` Ops (No New Door)

All layer workflows use the existing `POST /v1/fraggate/call` door with `slug: "4dmap"`:

- `card_new` — open a dataset-epoch card
- `card_pin` — pin `T` (`valid_from`, `valid_to`, `precision`) and `source` provenance
- `card_span` — link two already-pinned epoch cards on `Δ`
- `card_walk` — order existing cards into a `Π` walk
- `gap` / `absence` — record missing eras as `Π-EMPTY`
- `neighbor_cite`, `plot`, `verify_chain`, `card_export`

## Phase 1 MVP Layers

| Layer ID | Source | Epistemic | Epoch Range (`T`) | License | Status |
| --- | --- | --- | --- | --- | --- |
| `base.natural_earth` | Natural Earth | `OBSERVED` (snapshot) | Snapshot | Public domain | Available |
| `relief.gebco_2026` | GEBCO_2026 Grid + TID | `OBSERVED` (snapshot) | `2019-01-01` – `2026-12-31` | Free (GEBCO terms) | Available |
| `ocean.sst.ersst5` | NOAA ERSST v5 (`10.7289/V5T72FNM`) | `RECONSTRUCTED` | `1854-01-01` – `2026-12-31` | NOAA free open data | Available |
| `population.hyde33` | HYDE 3.3 (`10.24416/uu01-aezzit`) | `MODELED` | `-9999-01-01` – `2025-12-31` | CC BY 4.0 | Available |
| `paths.flights` | OpenSky Network | `ABSENT` (`Π-EMPTY`) | Held | Non-profit research only; no redistribution | **HELD** |

## Dual Globe Viewer Switcher (Device Default + User Override)

The 4DMap workbench supports two keyless globe viewer engines sharing one unified layer, time-slider (`T`), epistemic badge, and `Π-EMPTY` gap state:

- **Mobile / Phone default:** **MapLibre GL JS + deck.gl** (BSD-3 / MIT, lightweight vector/PMTiles + `TripsLayer` ready for `Π` walks).
- **Desktop / PC default:** **CesiumJS (keyless)** (Apache-2.0, zero Cesium ion token, true 3D terrain/bathymetry relief).
- **Internal user option:** Individuals can override the default in Layers → Globe engine (`Auto`, `MapLibre GL JS + deck.gl`, or `CesiumJS (keyless)`). Selection persists in `localStorage` (`fourdmap.viewer.engine.v1`) and switching engines preserves the active epoch `T` and toggled Phase 1 layers.
