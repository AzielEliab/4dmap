# Rollback

Author: Aziel Eliab.

1. Leave hosted writes unauthorized (`REMOTE_WRITE_OFF`).
2. Keep `~/.4dmap/lattice.json` and History Lock SQLite bytes.
3. Restore projections by replaying immutable receipts.
4. Append a correction receipt for any invariant failure. Do not delete original receipts.
5. Workbench 2.0 is presentation only. Roll back by serving the previous `index.html` shell. Keep workspace JSON; do not rewrite receipts.
