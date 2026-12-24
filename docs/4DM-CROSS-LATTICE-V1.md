# 4DM-CROSS-LATTICE-V1

Author: Aziel Eliab.

Additive domain-separated lattice points keep standalone 4DMap and aziel-runtime cryptographically linked. Legacy 4DM-CARD hashes and `AZRT-DUAL-LATTICE-1.0` hashes are cited, never rewritten.

```
core = {
  schema, source_surface, source_chain, source_seq,
  card_h, receipt_h, document_hash,
  runtime_primary, runtime_secondary,
  prev_cross, recorded_at
}
h = hex(SHA256(UTF8("4DM-CROSS-LATTICE-V1") || 0x00 || JCS(core)))
```

Golden fixture (standalone receipt genesis):

- `source_surface`: `standalone`
- `source_chain`: `4dm-receipt-v1`
- `source_seq`: `1`
- `receipt_h`: `8046c30595941e10c93f398273e6b82876a5106629e30215caaa3c3117d7befb`
- `prev_cross`: 64 zeros
- `recorded_at`: `2026-12-23T00:00:00Z`
- other hashes: null
- `h`: `eef40e17e4effd2dcc10e73f0b5c0d48367ce71d5df841079cec1414aa27d3bc`

Export/import: JSON or JSONL. Full-chain verify requires genesis `prev_cross`, contiguous `prev_cross` linkage, unique hashes, and monotonic `source_seq`. FragGate opt-in sync is preview-only by default. Remote writes require `authorized=true`, `confirm=true`, and `dry_run=false`.
