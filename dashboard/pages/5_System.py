import json
import subprocess
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st

import config
from api.routes import get_results
from dashboard import common as c
from logging_config.logger import read_recent_activity

c.setup("System")
st.subheader("System monitoring")
r = c.load()
p = r.pipeline_stats
live = {}
try:
    live = json.loads(config.STATUS_JSON.read_text())
except (OSError, ValueError):
    pass
state = live.get("state") or p.get("state", "unknown")
c.kpi_row([("Pipeline status", state.upper(), f"last success {p.get('finished_utc', 'n/a')} (UTC)", "ok" if state == "done" else "warn"),
           ("Workers", p.get("workers", "n/a"), f"chunk {p.get('chunk_size', 'n/a'):,} rows" if p else "", "info"),
           ("Rows / second", f"{p.get('rows_per_sec', 0):,.0f}", f"{p.get('duration_sec', 0)} s total", "info"),
           ("Rows read", f"{p.get('total_rows_read', 0):,}", f"{p.get('unique_readings', 0):,} unique", "info")])
st.write("")
c.kpi_row([("Duplicates removed", f"{p.get('duplicate_rows_removed', 0):,}", "kept highest ingest_seq", "warn"),
           ("Late rows", f"{p.get('late_rows_received', 0):,}", "arrived behind the stream head (<= 2 h)", "warn"),
           ("Dropped after watermark", p.get("rows_dropped_after_watermark", 0), "too late to include", "ok" if not p.get("rows_dropped_after_watermark") else "bad"),
           ("Detections", f"{r.summary['total_incidents']} incidents / {r.summary['sleeping_suspects']} suspects", f"analysis {r.summary['compute_seconds']} s", "info")])
st.write("")
st.progress(min(1.0, float(live.get("percent", 100 if state == "done" else 0)) / 100), text=f"Processing progress ({live.get('percent', 100)}%)")

bench = config.DATA_DIR / "benchmark.json"
if bench.exists():
    b = json.loads(bench.read_text())
    st.markdown("##### Worker comparison (last benchmark)")
    st.dataframe([{"workers": k.split("_")[0], "rows/sec": v["rows_per_sec"], "seconds": v["duration_sec"]}
                  for k, v in b.items() if isinstance(v, dict)], hide_index=True)
    st.caption(f"Results identical across worker counts: {b.get('results_identical')}")

st.markdown("##### Controls")
a, b2 = st.columns(2)
if a.button("Recalculate analysis (after a config change)"):
    get_results(force=True)
    st.success("Analysis recomputed from the stored readings.")
w = b2.selectbox("Workers for re-ingest", [1, 2, 4], index=2)
if b2.button("Re-ingest CSV with selected workers"):
    with st.spinner("Streaming kpi_5min.csv ..."):
        out = subprocess.run([sys.executable, str(config.BASE_DIR / "main.py"), "ingest", "--workers", str(w)],
                             capture_output=True, text=True, cwd=config.BASE_DIR)
    get_results(force=True)
    st.success("Done.") if out.returncode == 0 else st.error(out.stderr[-400:])

st.markdown("##### Recent logs")
for l in reversed(read_recent_activity(40)):
    cls = "err" if "| ERROR" in l else "warn" if "| WARNING" in l else ""
    st.markdown(f'<div class="logline {cls}">{l.replace("<", "&lt;")}</div>', unsafe_allow_html=True)
