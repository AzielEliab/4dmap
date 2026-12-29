# AZNEWS-DAILY-1.0

Daily live news tracking and backwards weekly historical event pinning for standalone 4DMap.

Author: Aziel Eliab. Softwares bucket: Plain. Inspection frame, not a truth engine.

## Impact

Integer only, 1 through 5. `fourdmap/jcs.py` refuses floats.

| impact | label | meaning |
| --- | --- | --- |
| 1 | minor | routine / localized |
| 2 | local | local / limited regional |
| 3 | national | national / major regional; historical backfill threshold |
| 4 | multinational | major multinational / systemic |
| 5 | global | global / historic inflection |

Classifier version: `AZNEWS-IMPACT-1.0`. Pattern Mesh domain codes are the 16 codes in `fourdmap/pattern_mesh/`. Evidence `score` stays a separate field.

## Event identity

`event_id` is `"ev-" + sha256(JCS({event_date, canonical_title_norm, primary_source}))[:16]`.

Golden input:

```json
{"canonical_title_norm":"parliament passes national budget","event_date":"2026-12-22","primary_source":"reuters"}
```

Golden `event_id`: `ev-e3a257dfb1f0bc43`.

## Weekly cursor

Anchor UTC date `A` is set on first run. Week `k = 1, 2, 3, ...` covers `[A - 7*k days, A - 7*(k-1) days)`. Live rows use `week: 0`. The week advances only after the window is committed. Offline or empty archives write `coverage_gaps` and do not invent events.

## Linking and sort

Current-issue links use `relation: "related_context"` and do not claim causation. Default read sort is `event_date` descending, then `impact` descending, then `event_id` ascending.

## Stores and surfaces

Durable SQLite: `~/.4dmap/aznews.sqlite`, override `FOURDMAP_AZNEWS_DB`, `:memory:` for tests. Existing `fourdmap/aznews.py` join desk stays backward-compatible.

Standalone `4dmap news daily` bridges major events (`impact >= 3`) onto local `4DM-CROSS-LATTICE-V1` via `cite_legacy_card()`. Runtime sync flattens `{core, h}` points into the flat Python cross-lattice format before verification.

Hosted worker `/v1/aznews/events`, `/v1/aznews/backfill`, and `/v1/aznews/issues` are a read-only `AZIEL_RUNTIME` proxy. Writes fail closed.
