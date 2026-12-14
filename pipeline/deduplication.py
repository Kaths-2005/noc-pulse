"""R1: one reading per (cell, timestamp) - keep the row with the HIGHEST ingest_seq."""


def pick_winner(existing, new):
    """Return the row to keep. Never 'first one wins'."""
    return new if new.ingest_seq > existing.ingest_seq else existing


def deduplicate(rows):
    """Batch helper (used in tests): dict {(cell_id, ts): winning row}."""
    best = {}
    for r in rows:
        key = (r.cell_id, r.ts)
        best[key] = pick_winner(best[key], r) if key in best else r
    return best
