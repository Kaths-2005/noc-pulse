"""All tunable settings for NOC PULSE live here.

Business rules are selected by *name* (strategy strings) so a change request
usually means: change one value below, or add one small function in one module.
"""
from pathlib import Path

# ----------------------------------------------------------------- paths
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"          # git-ignored, holds the private CSVs
LOG_DIR = BASE_DIR / "logs"
KPI_CSV = DATA_DIR / "kpi_5min.csv"
CELLS_CSV = DATA_DIR / "cells.csv"
MAINTENANCE_CSV = DATA_DIR / "maintenance.csv"
DB_PATH = DATA_DIR / "noc.db"
STATUS_JSON = DATA_DIR / "pipeline_status.json"   # live progress for the dashboard

HANDOVER_REF = "NOC-2930"

# ----------------------------------------------------------------- pipeline
INTERVAL_SEC = 300            # one reading every 5 minutes
CHUNK_SIZE = 10_000           # rows per chunk read from the CSV
DEFAULT_WORKERS = 4
LATENESS_SEC = 2 * 3600       # R2: rows may arrive up to 2 h after event time

# ----------------------------------------------------------------- traffic (R3)
# "restart_uses_current": counter < previous  -> traffic = current   (original rule)
# "restart_is_zero":      counter < previous  -> traffic = 0
# "restart_skip_nan":     counter < previous  -> traffic ignored (not counted)
TRAFFIC_STRATEGY = "restart_uses_current"
BYTES_PER_GB = 1_000_000_000

# ----------------------------------------------------------------- availability / incidents (R4, R5)
DOWN_AVAIL_SEC_MAX = 0        # a cell is DOWN only when avail_sec <= this (original: == 0)
MIN_CONSECUTIVE_DOWN = 3      # CHANGE REQUEST: was 2 (R5). An incident needs 3 down intervals in a row
SITE_MERGE_TOLERANCE_MIN = 0  # 0 = merge only overlapping cell incidents; 5 = also merge touching ones
EXCLUDE_DECOMMISSIONED_DOWN = True

# ----------------------------------------------------------------- maintenance (R6)
# "entirely_inside": incident must be fully within a window of its own site  (original)
# "any_overlap":     any overlap with a window of its own site counts as planned
MAINTENANCE_STRATEGY = "entirely_inside"
IST_OFFSET_MIN = 330          # IST = UTC + 5:30

# ----------------------------------------------------------------- PRB (R7)
# Multiply raw value by this factor to get percent. Data dictionary was wrong about CHARLIE.
PRB_VENDOR_SCALE = {"ALPHA": 1.0, "BRAVO": 1.0, "CHARLIE": 100.0}

# ----------------------------------------------------------------- severity of incidents
SEVERITY_CRITICAL_CELLS = 3          # all three cells of a site down
SEVERITY_CRITICAL_MINUTES = 120
SEVERITY_MAJOR_MINUTES = 30

# ----------------------------------------------------------------- sleeping cells
SLEEP_FULL_AVAIL_SEC = 300           # cell must report (near) full availability
SLEEP_MIN_RUN_INTERVALS = 12         # >= 1 hour of consecutive suspicious intervals
SLEEP_BASELINE_MIN_BYTES = 50_000_000 # yesterday's traffic (per 5 min) must clearly exceed this;
                                      # natural night-time traffic is < 5 MB, busy hours are ~150-600 MB
SLEEP_BASELINE_FULL_BYTES = 200_000_000 # baseline this strong earns all the "baseline" points
SLEEP_ALLOW_MISSING_GAP = 2          # up to N missing readings inside a run do not break it
SLEEP_MIN_SCORE = 40                 # below this a cell is not reported
SLEEP_HIGH_CONFIDENCE = 75
SLEEP_MEDIUM_CONFIDENCE = 50
SLEEP_PRB_NEAR_ZERO = 1.0            # percent
SLEEP_SCORE_WEIGHTS = {              # must sum to 100
    "duration": 35, "baseline": 25, "rrc_zero": 20, "prb_zero": 10, "availability": 10,
}
SLEEP_DURATION_FULL_SCORE_INTERVALS = 48   # 4 h run gives the full duration points

# ----------------------------------------------------------------- health score
HEALTH_WEIGHTS = {                   # must sum to 100
    "availability": 35, "outages": 20, "sleeping": 30, "traffic": 10, "prb": 5,
}
HEALTH_HEALTHY_MIN = 80
HEALTH_ATTENTION_MIN = 50            # below this = critical
HEALTH_OUTAGE_PENALTY_PER_INCIDENT = 0.34   # 3 incidents wipe out the outage points
HEALTH_PRB_CONGESTED = 90.0          # percent
HEALTH_PRB_CONGESTED_SHARE_FOR_ZERO = 0.25  # 25% of intervals congested = 0 PRB points
