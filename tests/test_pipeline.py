import csv
import sqlite3

import config
from pipeline.deduplication import deduplicate
from pipeline.processor import run_pipeline
from pipeline.watermark import EventTimeBuffer
from pipeline.benchmark import table_fingerprint
from tests.helpers import rd, T0, STEP

HOUR_IN_INTERVALS = 12


def test_duplicate_keeps_highest_ingest_seq_not_first():
    rows = [rd(10, "A-1", 0, dl=111), rd(30, "A-1", 0, dl=333), rd(20, "A-1", 0, dl=222)]
    kept = deduplicate(rows)
    assert len(kept) == 1
    assert kept[("A-1", T0)].dl_bytes_total == 333       # seq 30 wins, arrival order irrelevant


def test_buffer_counts_duplicates_and_keeps_highest():
    b = EventTimeBuffer(7200)
    assert b.add(rd(5, "A-1", 0, dl=1)) == "accepted"
    assert b.add(rd(9, "A-1", 0, dl=2)) == "replaced"
    assert b.add(rd(7, "A-1", 0, dl=3)) == "ignored"
    out = b.flush()
    assert [r.dl_bytes_total for r in out] == [2]
    assert b.duplicates_removed == 2


def test_out_of_order_rows_released_chronologically():
    b = EventTimeBuffer(7200)
    for r in [rd(1, "A-1", 3), rd(2, "A-1", 1), rd(3, "A-1", 2), rd(4, "A-1", 0)]:
        b.add(r)
    assert [r.ts for r in b.flush()] == [T0 + i * STEP for i in range(4)]


def test_watermark_follows_event_time_not_row_count():
    b = EventTimeBuffer(7200)
    for k in range(100):                       # 100 rows, all the same event time
        b.add(rd(k, f"C-{k}", 0))
    assert b.pop_ready() == []                 # watermark has not moved: nothing final
    b.add(rd(200, "A-1", 2 * HOUR_IN_INTERVALS + 1))   # event time jumps ahead > 2h
    ready = b.pop_ready()
    assert len(ready) == 100                   # interval 0 is now final
    assert b.watermark == T0 + (2 * HOUR_IN_INTERVALS + 1) * STEP - 7200


def test_late_row_inside_lateness_is_accepted_and_counted():
    b = EventTimeBuffer(7200)
    b.add(rd(1, "A-1", 20))                    # head of stream at interval 20
    b.pop_ready()
    status = b.add(rd(2, "A-1", 20 - 23))      # 1h55m late - still allowed
    assert status == "accepted"
    assert b.late_rows == 1 and b.too_late_dropped == 0


def test_row_after_watermark_is_dropped_without_corrupting_released_data():
    b = EventTimeBuffer(7200)
    b.add(rd(1, "A-1", 0, dl=100))
    b.add(rd(2, "A-1", 40))                    # 3h20m later -> interval 0 is final
    released = b.pop_ready()
    assert [r.dl_bytes_total for r in released] == [100]
    assert b.add(rd(3, "A-1", 0, dl=999)) == "too_late"   # arrives after watermark
    assert b.too_late_dropped == 1
    assert b.flush()[0].ts == T0 + 40 * STEP   # released data untouched


def _write_kpi(path, n_cells=6, n_int=60):
    rows, seq = [], 1
    for i in range(n_int):
        for c in range(n_cells):
            rows.append([seq, i, f"S{c}-1", 1000 * i, "", 1, 0, 1, 300]); seq += 1
    # a duplicate with a higher seq, and a late row (older event time arriving last)
    rows.append([seq, 50, "S0-1", 777, "5.5", 1, 0, 1, 300]); seq += 1
    from datetime import datetime, timezone
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["ingest_seq", "ts", "cell_id", "dl_bytes_total", "prb_util", "rrc_conn",
                    "drop_calls", "call_attempts", "avail_sec"])
        for r in rows:
            ts = datetime.fromtimestamp(T0 + r[1] * STEP, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            w.writerow([r[0], ts] + r[2:])


def test_one_worker_and_two_workers_give_identical_results(tmp_path):
    kpi = tmp_path / "k.csv"
    _write_kpi(kpi)
    s1 = run_pipeline(kpi, tmp_path / "a.db", workers=1, chunk_size=50, show_progress=False, write_status=False)
    s2 = run_pipeline(kpi, tmp_path / "b.db", workers=2, chunk_size=50, show_progress=False, write_status=False)
    assert s1["unique_readings"] == s2["unique_readings"] == 360
    assert s1["duplicate_rows_removed"] == s2["duplicate_rows_removed"] == 1
    assert table_fingerprint(tmp_path / "a.db") == table_fingerprint(tmp_path / "b.db")
    got = sqlite3.connect(tmp_path / "a.db").execute(
        "SELECT dl_bytes_total FROM readings WHERE cell_id='S0-1' AND ts=?", (T0 + 50 * STEP,)).fetchone()
    assert got[0] == 777                      # later ingest_seq won


def test_backfill_fills_gaps_replaces_lower_seq_and_ignores_higher(tmp_path):
    from pipeline.backfill import run_backfill
    kpi = tmp_path / "k.csv"
    _write_kpi(kpi, n_cells=2, n_int=10)              # seq = i*2 + c + 1
    db = tmp_path / "a.db"
    run_pipeline(kpi, db, workers=1, show_progress=False, write_status=False)
    import datetime as dt
    ts = lambda i: dt.datetime.fromtimestamp(T0 + i * STEP, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    late = tmp_path / "late.csv"
    late.write_text("ingest_seq,ts,cell_id,dl_bytes_total,prb_util,rrc_conn,drop_calls,call_attempts,avail_sec\n"
                    f"900,{ts(3)},S0-1,555,1.0,1,0,1,300\n"        # replaces (900 > stored)
                    f"1,{ts(4)},S1-1,555,1.0,1,0,1,300\n"          # ignored (stored seq is higher)
                    f"901,{ts(20)},S0-1,777,1.0,1,0,1,300\n"       # gap fill (new timestamp)
                    f"902,{ts(20)},S0-1,888,1.0,1,0,1,300\n")      # duplicate in late file: 902 wins
    st = run_backfill(late, db)
    assert (st["gaps_filled"], st["readings_replaced"], st["late_rows_ignored_lower_seq"]) == (1, 1, 1)
    conn = sqlite3.connect(db)
    assert conn.execute("SELECT dl_bytes_total FROM readings WHERE cell_id='S0-1' AND ts=?", (T0 + 20 * STEP,)).fetchone()[0] == 888
    assert conn.execute("SELECT dl_bytes_total FROM readings WHERE cell_id='S0-1' AND ts=?", (T0 + 3 * STEP,)).fetchone()[0] == 555
