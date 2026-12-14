"""R4/R5: down intervals -> cell incidents -> merged site incidents.

* DOWN only when avail_sec <= config.DOWN_AVAIL_SEC_MAX (original: == 0).
* A missing reading is NEVER down and it breaks a run (we cannot prove the outage).
* Readings of a decommissioned cell at/after decommissioned_at are ignored.
* Incident = >= MIN_CONSECUTIVE_DOWN consecutive down intervals of one cell.
* Cell incidents of the same site that overlap in time become ONE site incident.

Times: start_ts = first down reading; last_down_ts = last down reading;
end_ts = last_down_ts + 5 min (the moment the last down interval ends).
duration = end_ts - start_ts.
"""
import numpy as np

import config
from logging_config.logger import get_logger


def find_runs(flags, min_len):
    """Inclusive (start, end) index pairs of True-runs at least min_len long."""
    runs, j, n = [], 0, len(flags)
    while j < n:
        if flags[j]:
            k = j
            while k + 1 < n and flags[k + 1]:
                k += 1
            if k - j + 1 >= min_len:
                runs.append((j, k))
            j = k + 1
        else:
            j += 1
    return runs


def down_matrix(ds):
    """True where a reading exists AND the cell reports no availability."""
    down = ds.present & (ds.avail <= config.DOWN_AVAIL_SEC_MAX)
    if config.EXCLUDE_DECOMMISSIONED_DOWN:
        ts = ds.t0 + np.arange(ds.n_int) * config.INTERVAL_SEC
        for i, dec in enumerate(ds.cells.decommissioned_ts.to_numpy()):
            if dec == dec:                       # not NaN
                down[i, ts >= dec] = False
    return down


def cell_incidents(ds):
    down = down_matrix(ds)
    out = []
    for i in range(ds.n_cells):
        for s, e in find_runs(down[i], config.MIN_CONSECUTIVE_DOWN):
            out.append({"cell_id": ds.cells.cell_id[i], "site_id": ds.cells.site_id[i],
                        "start_ts": ds.ts_of(s), "last_down_ts": ds.ts_of(e)})
    return out


def merge_site_incidents(cell_incs, tolerance_min=None):
    """Group by site, merge overlapping cell incidents into one site incident."""
    tol = (config.SITE_MERGE_TOLERANCE_MIN if tolerance_min is None else tolerance_min) * 60
    by_site = {}
    for c in cell_incs:
        by_site.setdefault(c["site_id"], []).append(c)
    merged = []
    for site, items in by_site.items():
        items.sort(key=lambda c: c["start_ts"])
        cur = None
        for c in items:
            if cur and c["start_ts"] <= cur["last_down_ts"] + tol:
                cur["cells"].add(c["cell_id"])
                cur["last_down_ts"] = max(cur["last_down_ts"], c["last_down_ts"])
            else:
                if cur:
                    merged.append(cur)
                cur = {"site_id": site, "cells": {c["cell_id"]},
                       "start_ts": c["start_ts"], "last_down_ts": c["last_down_ts"]}
        if cur:
            merged.append(cur)
    for m in merged:
        m["cells"] = sorted(m["cells"])
        m["n_cells"] = len(m["cells"])
        m["end_ts"] = m["last_down_ts"] + config.INTERVAL_SEC
        m["duration_min"] = (m["end_ts"] - m["start_ts"]) // 60
    merged.sort(key=lambda m: (m["start_ts"], m["site_id"]))
    return merged


def severity_for(incident):
    """Rule-based severity for an UNPLANNED incident (thresholds in config)."""
    if incident["n_cells"] >= config.SEVERITY_CRITICAL_CELLS or \
            incident["duration_min"] >= config.SEVERITY_CRITICAL_MINUTES:
        return "critical"
    if incident["duration_min"] >= config.SEVERITY_MAJOR_MINUTES:
        return "major"
    return "minor"


def detect_incidents(ds):
    ci = cell_incidents(ds)
    sites = merge_site_incidents(ci)
    get_logger("incidents").info("Detected %d cell incidents -> %d site incidents",
                                 len(ci), len(sites))
    return ci, sites
