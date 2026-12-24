# 4DMap Workbench 2.0

**Spec:** `4DM-WORKBENCH-2.0 / UI & MAP VIEWS`  
**Author:** Aziel Eliab  
**Status:** Draft implementation. No production merge or deploy.

Workbench 2.0 is an additive presentation shell over the existing 4DMap inspection frame. It does not rewrite receipts, invent coordinates, or open a second execution door.

## Layout

- Map-dominant viewport
- Collapsible left layer tree
- Right inspector opens on selection; close restores map space
- Bottom timeline
- Top bar: search, map mode, theme, workspace mode, save/load

## Views V01–V12

| ID | View | Honesty |
|----|------|---------|
| V01 | Globe | Native Three.js globe; WebGL failure holds globe and keeps flat |
| V02 | Flat 2D | Web Mercator with polar caveat |
| V03 | Satellite | Capture date and attribution; historic dates stay missing |
| V04 | Red/Black | Red outlines; disputed lines keep hatch/dash |
| V05 | Topography | Datum and exaggeration labeled |
| V06 | Bathymetry | Seafloor datum and source |
| V07 | Historical atlas | Native viewer when ungeoreferenced; no fabricated placement |
| V08 | Subsurface | Modeled vs measured; conditional depth is not a detected object |
| V09 | Atmospheric | Unlicensed feeds stay ABSENT |
| V10 | Network | No private tracking |
| V11 | Pattern | Observation vs hypothesis distinct |
| V12 | Custom canvas | Style never changes evidence |

Projection, base style, overlays, and time stay separate. Switching globe/flat preserves center, time, layers, and selection.

## Layers

The tree is wired to the 128 analytical IDs / 16 domains. Cartographic overlays use `carto.*` IDs. Unconfigured layers stay ABSENT or HELD and are never marked live.

## Time

`onTimeChange(t)` increments a generation counter and discards stale responses. Historical scrubbing never rewrites receipts. Forward-only chain order stays separate.

## Dual mode

- Standalone `4dmap ui` serves the workbench on loopback and may save investigations under `~/.4dmap/workspaces`.
- Hosted Worker `/v1` stays stateless and read-only. `ui.save` refuses with `REMOTE_WRITE_OFF`.
- FragGate remains the execution boundary.

Golden hashes stay:

- `4DM-RECEIPT-V1` = `8046c30595941e10c93f398273e6b82876a5106629e30215caaa3c3117d7befb`
- `4DM-CROSS-LATTICE-V1` = `eef40e17e4effd2dcc10e73f0b5c0d48367ce71d5df841079cec1414aa27d3bc`

## Legacy UI

Existing globe IDs, pin form, Advanced board, and cartographic switches remain on the page. Cartographic switches sit under **Cartographic switches**.
