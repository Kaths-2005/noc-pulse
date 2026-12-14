"""Run the pipeline with 1 and 4 workers into temporary DBs and compare."""
import hashlib
import json
import sqlite3
import tempfile
from pathlib import Path

import config
from .processor import run_pipeline


def table_fingerprint(db_path):
    """Hash of every stored reading in primary-key order - equal hash = equal results."""
    h = hashlib.sha256()
    conn = sqlite3.connect(db_path)
    for row in conn.execute("SELECT * FROM readings ORDER BY cell_id, ts"):
        h.update(repr(row).encode())
    conn.close()
    return h.hexdigest()


def run_benchmark(worker_counts=(1, 4), out_path=None):
    results = {}
    with tempfile.TemporaryDirectory() as tmp:
        for w in worker_counts:
            db = Path(tmp) / f"bench_{w}.db"
            stats = run_pipeline(db_path=db, workers=w, show_progress=False, write_status=False)
            results[f"{w}_workers"] = {"rows_per_sec": stats["rows_per_sec"],
                                       "duration_sec": stats["duration_sec"],
                                       "unique_readings": stats["unique_readings"],
                                       "fingerprint": table_fingerprint(db)}
    prints = {v["fingerprint"] for v in results.values()}
    results["results_identical"] = len(prints) == 1
    (out_path or config.DATA_DIR / "benchmark.json").write_text(json.dumps(results, indent=2))
    return results
