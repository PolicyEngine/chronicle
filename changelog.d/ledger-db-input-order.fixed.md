Write ledger database tables in primary-key order so permuting facts, cells or rows produces byte-identical SQLite files.
Rebuilding with this release can change the sha256 of `ledger.db` even when the build ID stays the same.
Some concept alignments keep a different evidence note because the writer now chooses by the fact's place in its table, then by its source record id.
