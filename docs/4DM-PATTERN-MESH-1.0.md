# 4DM-PATTERN-MESH-1.0

Author: Aziel Eliab.

128 layers across 16 domains (`CIV`…`ARC`, eight layers each) and 16 meta-pattern functions (`MP-01`…`MP-16`). Registry contract: `4DM-LAYER-CONTRACT-2.0`.

Defaults: `enabled=false`, status `ABSENT` or `HELD`. A layer is not live because a switch is present. `TRN-02` flight networks stay `HELD`.

Pattern jobs are idempotent by spec hash and ordered inputs. Cycles refuse. ZionPattern cap remains 75% for its own outputs only.

CLI: `4dmap mesh layers`, `4dmap mesh register`, `4dmap mesh run`, `4dmap mesh checkpoint`.
