# Workspace migration

Author: Aziel Eliab.

`4dm.workspace.v2` is the Workbench 2.0 presentation object.

- Unknown layer IDs are kept in `held_ids`. They are not deleted.
- Legacy `4dm.workspace.v1` or untyped settings migrate onto v2.
- Unknown schemas load as HELD.
- Saved views are not reproducible scientific runs unless dataset hashes, model hashes, and registry version are bound.
- Legacy 4DM-WP-1.0 cards and hash algorithms are unchanged.
