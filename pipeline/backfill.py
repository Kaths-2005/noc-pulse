"""Backfill: merge a file of VERY late rows (beyond the 2 h watermark) into stored readings.

The main stream has already been finalised, so these rows cannot go through the watermark.
Rule R1 still decides every conflict: per (cell, ts) the row with the HIGHEST ingest_seq wins.
  - no stored reading for that (cell, ts)  -> gap filled (insert)
  - stored reading has a lower ingest_seq   -> replaced
  - stored reading has a higher ingest_seq  -> late row ignored
Analysis is recomputed from the database afterwards, so traffic is re-derived in chronological order.
"""
import sqlite3

import config
from logging_config.logger import get_logger
from .cleaner import clean_chunk
from .deduplication import deduplicate
from .reader import read_chunks


def run_backfill(late_path=None, db_path=None):
    late_path = late_path or config.DATA_DIR / "kpi_late.csv"
    log_in, log_dup, log_late = get_logger("ingestion"), get_logger("duplicates"), get_logger("late")
    rows, bad = [], 0
    for chunk in read_chunks(late_path, config.CHUNK_SIZE):
        good, b = clean_chunk(chunk)
        rows += good
        bad += b
    best = deduplicate(rows)                      # duplicates inside the late file itself (R1)
    conn = sqlite3.connect(db_path or config.DB_PATH)
    inserted = replaced = ignored = 0
    for (cell, ts), r in best.items():
        cur = conn.execute("SELECT ingest_seq FROM readings WHERE cell_id=? AND ts=?", (cell, ts)).fetchone()
        vals = (r.cell_id, r.ts, r.ingest_seq, r.dl_bytes_total, r.prb_raw, r.rrc_conn,
                r.drop_calls, r.call_attempts, r.avail_sec)
        if cur is None:
            inserted += 1
        elif r.ingest_seq > cur[0]:
            replaced += 1
        else:
            ignored += 1
            continue
        conn.execute("INSERT OR REPLACE INTO readings VALUES (?,?,?,?,?,?,?,?,?)", vals)
    total = conn.execute("SELECT COUNT(*) FROM readings").fetchone()[0]
    conn.commit()
    conn.close()
    stats = {"late_file_rows": len(rows), "late_file_duplicates_removed": len(rows) - len(best), "bad_rows": bad,
             "gaps_filled": inserted, "readings_replaced": replaced, "late_rows_ignored_lower_seq": ignored,
             "clean_readings_now": total}
    log_late.info("Backfill: %s", stats)
    log_dup.info("Backfill duplicates removed inside late file: %d", stats["late_file_duplicates_removed"])
    log_in.info("Clean readings after backfill: %d", total)
    return stats
