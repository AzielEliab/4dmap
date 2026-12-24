# 4DM-HISTORY-LOCK-1.0

Author: Aziel Eliab. Inspection frame. Not a truth engine.

History Lock adds append-only evidence, derivation, control, and legacy-bridge rails beside the existing 4DM-CARD lattice. Legacy card bytes, IDs, hashes, and forks stay unchanged.

## Receipt

```
payload_hash = hex(SHA256(JCS(payload)))
h = hex(SHA256(UTF8("4DM-RECEIPT-V1") || 0x00 || JCS(core)))
```

Golden vector: payload `{"event":"SYNTHETIC","unit":"count","value":"42"}` → `h = 8046c30595941e10c93f398273e6b82876a5106629e30215caaa3c3117d7befb`.

## Planes

- A: authenticated source evidence and directly attested observation
- B: versioned deterministic calculation
- C: explicit hypothesis

No automatic promotion to A. Synthetic fixtures stay isolated.

## Time and place

TimeSpec uses half-open intervals `[start, end)`. Unknown dates stay null. Unplaced records stay searchable. `0,0` is not a default coordinate.

## Storage

Local SQLite (`FOURDMAP_HISTORY_DB` or `~/.4dmap/history.sqlite`) with WAL. The legacy lattice file remains the source of existing 4DM-CARD receipts.

## Hosted surface

Hosted `/v1` stays stateless. New writes default OFF unless `authorized=true` and `confirm=true`.
