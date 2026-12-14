"""Pipeline orchestrator: reader -> (parallel) cleaner -> dedup+watermark -> SQLite.

Parallelism
-----------
Workers only do the stateless part (parsing/cleaning a chunk). Chunks are sent to
the pool in file order and their results are consumed in the SAME order
(a small queue of futures), so arrival order is preserved. The stateful part
(deduplication + watermark) runs in the main process because it must see rows
in arrival order.
"""
import json
import sqlite3
import time
from collections import deque
from concurrent.futures import ProcessPoolExecutor

import config
from logging_config.logger import get_logger
from .cleaner import clean_chunk
from .reader import read_chunks
from .watermark import EventTimeBuffer

SCHEMA = """
DROP TABLE IF EXISTS readings;
CREATE TABLE readings (
    cell_id TEXT NOT NULL, ts INTEGER NOT NULL, ingest_seq INTEGER NOT NULL,
    dl_bytes_total INTEGER, prb_raw REAL, rrc_conn INTEGER, drop_calls INTEGER,
    call_attempts INTEGER, avail_sec INTEGER,
    PRIMARY KEY (cell_id, ts)) WITHOUT ROWID;
DROP TABLE IF EXISTS pipeline_runs;
CREATE TABLE pipeline_runs (id INTEGER PRIMARY KEY AUTOINCREMENT, finished_utc TEXT, stats_json TEXT);
"""


def _write_status(status):
    try:
        config.STATUS_JSON.write_text(json.dumps(status))
    except OSError:
        pass


def run_pipeline(kpi_path=None, db_path=None, workers=None, chunk_size=None,
                 lateness_sec=None, show_progress=True, write_status=True):
    """Ingest the KPI CSV into SQLite. Returns a stats dict."""
    kpi_path = kpi_path or config.KPI_CSV
    db_path = db_path or config.DB_PATH
    workers = workers or config.DEFAULT_WORKERS
    chunk_size = chunk_size or config.CHUNK_SIZE
    lateness_sec = config.LATENESS_SEC if lateness_sec is None else lateness_sec

    log_in, log_dup = get_logger("ingestion"), get_logger("duplicates")
    log_late, log_perf = get_logger("late"), get_logger("performance")
    log_err = get_logger("errors")

    file_size = kpi_path.stat().st_size if hasattr(kpi_path, "stat") else 0
    log_in.info("Pipeline start: file=%s workers=%d chunk=%d lateness=%ds",
                getattr(kpi_path, "name", kpi_path), workers, chunk_size, lateness_sec)

    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA journal_mode=OFF")
    conn.execute("PRAGMA synchronous=OFF")
    conn.executescript(SCHEMA)

    buf = EventTimeBuffer(lateness_sec)
    rows_read = bad_rows = written = 0
    bytes_read = [0]
    t0 = time.perf_counter()
    status = {"state": "running", "workers": workers, "rows_read": 0, "percent": 0.0,
              "rows_per_sec": 0.0, "duplicates_removed": 0, "late_rows": 0,
              "too_late_dropped": 0, "rows_written": 0}

    def sink(readings):
        nonlocal written
        if readings:
            conn.executemany("INSERT INTO readings VALUES (?,?,?,?,?,?,?,?,?)",
                             [(r.cell_id, r.ts, r.ingest_seq, r.dl_bytes_total, r.prb_raw,
                               r.rrc_conn, r.drop_calls, r.call_attempts, r.avail_sec)
                              for r in readings])
            written += len(readings)

    def handle(result):
        nonlocal rows_read, bad_rows
        readings, bad = result
        bad_rows += bad
        rows_read += len(readings) + bad
        for r in readings:
            outcome = buf.add(r)
            if outcome == "too_late" and buf.too_late_dropped <= 5:
                log_late.warning("Row beyond watermark dropped: cell=%s ts=%d seq=%d",
                                 r.cell_id, r.ts, r.ingest_seq)
            elif outcome in ("replaced", "ignored") and buf.duplicates_removed <= 5:
                log_dup.info("Duplicate resolved (%s): cell=%s ts=%d seq=%d", outcome,
                             r.cell_id, r.ts, r.ingest_seq)
        sink(buf.pop_ready())

    def report(final=False):
        elapsed = max(time.perf_counter() - t0, 1e-9)
        status.update(rows_read=rows_read, rows_per_sec=round(rows_read / elapsed, 1),
                      percent=round(100.0 * bytes_read[0] / file_size, 1) if file_size else 0.0,
                      duplicates_removed=buf.duplicates_removed, late_rows=buf.late_rows,
                      too_late_dropped=buf.too_late_dropped, rows_written=written)
        if write_status:
            _write_status(status)
        if show_progress:
            print(f"\r  {status['percent']:5.1f}%  rows={rows_read:,}  {status['rows_per_sec']:,.0f} rows/s",
                  end="\n" if final else "", flush=True)

    try:
        chunks = read_chunks(kpi_path, chunk_size, bytes_read)
        if workers <= 1:
            for chunk in chunks:                       # same code path, no pool
                handle(clean_chunk(chunk))
                report()
        else:
            window = workers * 2                       # bounded look-ahead, keeps memory small
            pending = deque()
            with ProcessPoolExecutor(max_workers=workers) as pool:
                for chunk in chunks:
                    pending.append(pool.submit(clean_chunk, chunk))
                    if len(pending) >= window:
                        handle(pending.popleft().result())   # FIFO = arrival order kept
                        report()
                while pending:
                    handle(pending.popleft().result())
                    report()
        sink(buf.flush())                              # end of stream
        conn.commit()
    except Exception as exc:                           # log, mark failed, re-raise
        log_err.error("Pipeline failed: %s", exc)
        status["state"] = "failed"
        if write_status:
            _write_status(status)
        conn.close()
        raise

    elapsed = time.perf_counter() - t0
    stats = {
        "workers": workers, "chunk_size": chunk_size, "lateness_sec": lateness_sec,
        "total_rows_read": rows_read, "bad_rows": bad_rows,
        "duplicate_rows_removed": buf.duplicates_removed,
        "late_rows_received": buf.late_rows, "rows_dropped_after_watermark": buf.too_late_dropped,
        "unique_readings": written, "rows_processed": rows_read,
        "duration_sec": round(elapsed, 3), "rows_per_sec": round(rows_read / elapsed, 1),
        "state": "done", "finished_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    conn.execute("INSERT INTO pipeline_runs (finished_utc, stats_json) VALUES (?,?)",
                 (stats["finished_utc"], json.dumps(stats)))
    conn.commit()
    conn.close()
    status.update(state="done", percent=100.0)
    if write_status:
        _write_status({**status, **stats})
    if show_progress:
        report(final=True)
    log_in.info("Rows read=%d unique=%d bad=%d", rows_read, written, bad_rows)
    log_dup.info("Duplicate rows removed=%d (kept highest ingest_seq)", buf.duplicates_removed)
    log_late.info("Late rows received=%d, dropped after watermark=%d",
                  buf.late_rows, buf.too_late_dropped)
    log_perf.info("Processed %d rows in %.2fs = %.0f rows/s with %d worker(s)",
                  rows_read, elapsed, stats["rows_per_sec"], workers)
    if buf.too_late_dropped or bad_rows:
        get_logger("errors").warning("bad_rows=%d too_late_dropped=%d", bad_rows, buf.too_late_dropped)
    return stats
