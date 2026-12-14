RECEIPT: DGP1.eyJ2IjoxLCJyIjoiMjMyMTAxIiwibiI6IkthdGhsZWVuIE1vbmlzIiwicyI6MTc5NzIyNzYzMjk3OSwiYSI6eyJhMSI6IjI3MywxOTQiLCJhMiI6IjY3MzE1Ljk3IiwiYTMiOiIyMCIsImE0IjoiNDIuMDMiLCJhNSI6Ik1INzQ4My0zLCBNSDM0MDYtMSwgTUg1NjQ3LTIsIE1INDM1My0xIiwiYTYiOiI2NzMxOC42NSIsImE3IjoiMTgifSwidCI6eyJhMSI6WzI2OTA3MTcsMjY5MDcxN10sImEyIjpbMjg4NDI3NCwyODg0Mjc0XSwiYTMiOlszNjI4ODQzLDM2MjkwOTBdLCJhNCI6WzM2NDM2NjMsMzY0MzY2M10sImE1IjpbMzY1NDE1NSwzNjU0MTU1XSwiYTYiOls1NzgxOTIyLDU3ODE5MjJdLCJhNyI6WzU3OTAxOTcsNTc5MDQ4Nl19LCJjciI6NTAyNzc3MywiZyI6OTI2NzM1OH0.1v74uix

# NOC PULSE - Observe. Detect. Respond.

Handover reference: **NOC-2930** (present as `handover_ref` in every JSON API response).

## 1. Project description
NOC PULSE is a network-operations handover platform for a 480-cell mobile network (160 sites x 3 cells,
vendors ALPHA / BRAVO / CHARLIE). It streams 48 hours of 5-minute KPI readings, cleans them (duplicates,
late arrivals, counter resets), detects outages and sleeping-cell suspects, scores cell health, explains every alert
in plain language and generates a shift-handover report - all from the real data, nothing hard-coded.

## 2. Features
- Streaming ingestion (chunked, order-preserving, 1..N workers, rows/sec + progress)
- R1 duplicate resolution (highest `ingest_seq` wins), R2 event-time watermark (2 h lateness)
- R3 traffic from a running counter (restart handling), R7 vendor-aware PRB normalisation
- R4/R5 availability + incidents merged to site level, R6 planned/unplanned (IST -> UTC)
- Explainable sleeping-cell detector with suspicion score, Network Health Score, rule-based alert explanations
- Streamlit dashboard (Overview + handover, Incidents, Heatmap + cell history, Sleeping cells, Health, System)
- Standard-library JSON API, rotating categorised logs, 50 pytest tests

## 3. Architecture
```
kpi_5min.csv --reader(chunks, arrival order)--> cleaner (worker pool, ordered results)
   --> EventTimeBuffer (dedup + watermark, chronological release) --> SQLite `readings`
SQLite + cells.csv + maintenance.csv --> analysis/engine.py  (one Results object)
   traffic.py  prb.py  incidents.py  maintenance.py  sleeping_cells.py  health_score.py
   --> intelligence/alert_explanation.py --> api/routes.py (JSON)  and  dashboard/ (Streamlit)
```
Each rule lives in exactly one module; thresholds and rule choices live in `config.py`. Dashboard pages and API
only read the `Results` object - they hold no business logic.

## 4. Technology stack
Python 3.13, SQLite, pandas/numpy (analysis only), concurrent.futures, Streamlit, Plotly, pytest, Git.

## 5. Installation
```
pip install -r requirements.txt
mkdir -p data      # copy kpi_5min.csv, cells.csv, maintenance.csv into data/  (git-ignored, never committed)
```

## 6. How to run
```
python main.py ingest --workers 4     # stream the CSV into data/noc.db
python main.py analyze                # headline numbers (A6 traffic, A7 unplanned incidents, ...)
streamlit run dashboard/app.py        # dashboard
python main.py serve --port 8000      # JSON API: /api/summary /traffic /cells /incidents /sleeping-cells /health /processing /logs
python main.py benchmark              # 1 vs 4 workers + identical-result check
python -m pytest -q
```

## 7. Data dictionary discrepancy (R7)
The dictionary says every vendor sends PRB as a percentage. The data shows otherwise:

| Vendor | min | max | mean (raw) | Interpretation |
|---|---|---|---|---|
| ALPHA | 0 | 99.5 | 42.07 | percent |
| BRAVO | 0 | 99.5 | 41.94 | percent |
| CHARLIE | 0 | 0.995 | 0.42 | **ratio 0..1** -> multiply by 100 |

Empty PRB values (1,373 rows) are excluded from the mean. Mean PRB after normalisation: **42.03 %**.
The factor is `PRB_VENDOR_SCALE` in `config.py`; raw values are stored so the rule can change without re-ingesting.

## 8. Data processing methodology
- **Streaming:** the CSV is read in 10,000-row chunks; chunks go to a process pool and results are consumed in
  FIFO order so arrival order is preserved. Only the stateless cleaning is parallel; deduplication and the watermark
  run in the main process because they must see rows in arrival order.
- **R1:** within the buffer, for each (cell, timestamp) the row with the highest `ingest_seq` is kept.
  5,375 duplicate rows were removed (278,569 -> 273,194 unique readings).
- **R2 watermark:** `watermark = max event time seen - 2 h` (event time, never row count). Timestamps older than the watermark
  are final and released chronologically; the rest of the data stays buffered until the end of the file.
  Rows are "late" when they arrive behind the newest event time (32,125 here, max lateness 1 h 55 m).
  A row whose timestamp is already final ("after the watermark") is **counted, logged and dropped** - merging it would
  silently change numbers already emitted. None occurred in this data (0 dropped).
- **R3 traffic:** per cell, in chronological order after deduplication: first reading = 0; counter >= previous -> difference;
  counter < previous -> restart, traffic = current counter. A missing interval is skipped (next reading is compared with the last real one).
  Total = **67,315.97 GB** (verified with an independent pandas calculation straight from the raw CSV).
- **R4/R5:** down only when `avail_sec = 0` (777 rows have partial availability, not down). Missing readings are never down and break a run.
  Four cells are decommissioned and simply stop reporting at `decommissioned_at`; after that moment nothing is faulty. An incident is >= 2 consecutive down readings; cell incidents of one site that overlap are merged.
  Start = first down reading, End = end of the last down interval, Duration = End - Start. Result: 28 site incidents.
- **R6:** maintenance windows are converted IST -> UTC (-5:30). Planned = entirely inside a window of the same site (8 planned, **20 unplanned**).
  Two approved windows (CHG-13022 at MH3121, CHG-48836 at MH9364) show no outage at all - an approved window does not prove work happened; they are reported as info alerts.
- **Sleeping cells:** a day-2 interval is suspicious if availability is full, traffic = 0 and the same time of day on day 1 carried >= 50 MB per 5 min.
  Windows need >= 1 hour (12 intervals), small gaps of missing readings are bridged. Score = duration 35 + baseline strength 25 + zero RRC 20 + near-zero PRB 10 + availability 10.
  Natural night-time quiet (day 1 also quiet) and decommissioned cells are excluded. Four suspects: MH7483-3, MH3406-1, MH5647-2, MH4353-1 (suspicion only, not confirmed failure).
- **Health score:** availability 35, outages 20, sleeping 30, traffic 10, PRB 5. Traffic is judged against the cell's own history, so a naturally quiet cell is not penalised.

## 9. Change-request implementation
Procedure under time pressure: (1) read the new rule, (2) find the one module below, (3) change a `config.py` value or add one small
strategy function, (4) `python -m pytest -q`, (5) `python main.py analyze` (or the System page "Recalculate" button).
`python main.py analyze --set KEY=VALUE` tries a change for one run without editing files.

| If the rule about ... changes | Module | Config key |
|---|---|---|
| counter restart / traffic maths (A6) | `analysis/traffic.py` | `TRAFFIC_STRATEGY` |
| what counts as down | `analysis/incidents.py` | `DOWN_AVAIL_SEC_MAX` |
| consecutive intervals / merging (A7) | `analysis/incidents.py` | `MIN_CONSECUTIVE_DOWN`, `SITE_MERGE_TOLERANCE_MIN` |
| planned vs unplanned (A7) | `analysis/maintenance.py` | `MAINTENANCE_STRATEGY`, `IST_OFFSET_MIN` |
| PRB scaling | `analysis/prb.py` | `PRB_VENDOR_SCALE` |
| lateness / watermark | `pipeline/watermark.py` | `LATENESS_SEC` (needs re-ingest) |
| duplicate rule | `pipeline/deduplication.py` | - (needs re-ingest) |
| sleeping / health thresholds | `sleeping_cells.py`, `health_score.py` | `SLEEP_*`, `HEALTH_*` |

**Change request applied (shown in the invigilator session):**
1. `kpi_late.csv` (94 rows, more than 2 h late) is merged by `python main.py backfill` (`pipeline/backfill.py`):
   R1 still decides - highest `ingest_seq` wins. 72 gaps filled, 22 readings replaced, 0 ignored.
   One filled gap revealed a full-site outage at MH6527 (all 3 cells, 40 min, unplanned).
2. `MIN_CONSECUTIVE_DOWN` changed from 2 to 3 in `config.py`.
Result: clean readings 273,266; traffic 67,318.65 GB; mean PRB 42.02 %; 18 unplanned incidents (26 site incidents, 8 planned);
sleeping suspects unchanged. Before the change: 273,194 / 67,315.97 GB / 42.03 % / 20 unplanned.

Everything except the pipeline rules recalculates from stored readings without re-ingesting. No change request has been guessed or pre-applied.

## 10. Features not completed
- Live (continuously arriving) ingestion; the pipeline processes the file as a batch stream.
- No authentication on the API/dashboard (local use only).
- Heatmap y-axis labels are tiny with all 480 cells; zoom or use the vendor / "only cells with issues" filters.
- Sidebar entry for the overview page is labelled "app" (Streamlit uses the file name).

## 11. Performance comparison (measured with `python main.py benchmark`, 2-core machine, 278,569 rows)
| Workers | Rows / second | Seconds |
|---|---|---|
| 1 | 95,699 | 2.91 |
| 4 | 100,755 | 2.77 |

Results are byte-for-byte identical (same fingerprint of the stored readings). The 4-worker gain is small because cleaning is cheap;
the sequential dedup/watermark stage and SQLite inserts dominate, and this machine has only 2 cores. Numbers vary between runs.

## 12. Known limitations
- Sleeping-cell detection needs a day-1 baseline, so it only analyses day 2; day boundaries are UTC midnights. Thresholds were calibrated on this dataset.
- A reading that arrives after its interval is final is dropped, even if it would have had a higher `ingest_seq`.
- Partial availability (0 < avail_sec < 300) is not treated as down, as specified.
- Health score weights are judgement calls (all in `config.py`), not an industry standard.
- Incident severity thresholds (3 cells or >= 120 min = critical, >= 30 min = major) are assumptions.
