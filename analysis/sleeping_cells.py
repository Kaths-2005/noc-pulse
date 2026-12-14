"""Sleeping-cell detection (explainable, rule based, reports SUSPICION only).

A day-2 interval is suspicious for a cell when ALL are true:
  1. the cell reports (near) full availability   (it says it is up)
  2. it carried zero traffic in that interval      (it is silent)
  3. the SAME time of day on day 1 carried clearly more than a small baseline
     (so naturally quiet hours - night time, tiny cells - are never flagged)
Consecutive suspicious intervals form a window. Missing readings inside a window
are tolerated (up to config.SLEEP_ALLOW_MISSING_GAP) but never count as evidence.
A window needs >= SLEEP_MIN_RUN_INTERVALS suspicious intervals to be reported.
Score (0-100) = weighted evidence: duration, strength of yesterday's baseline,
zero RRC connections, near-zero PRB, full availability. Weights live in config.
Decommissioned cells are excluded.
"""
import numpy as np

import config
from logging_config.logger import get_logger


def _windows(suspicious, missing, max_gap):
    """Group suspicious flags into windows, bridging <= max_gap missing readings."""
    wins, j, n = [], 0, len(suspicious)
    while j < n:
        if not suspicious[j]:
            j += 1
            continue
        k, gap = j, 0
        m = j + 1
        while m < n:
            if suspicious[m]:
                k, gap = m, 0
            elif missing[m] and gap < max_gap:
                gap += 1
            else:
                break
            m += 1
        wins.append((j, k))
        j = k + 1
    return wins


def detect_cell(d1_traffic, d2_traffic, d2_avail, d2_rrc, d2_prb_pct):
    """Arrays of one cell, one value per interval of the day. Returns list of window dicts."""
    missing = np.isnan(d2_traffic)
    base_ok = np.nan_to_num(d1_traffic) >= config.SLEEP_BASELINE_MIN_BYTES
    suspicious = (~missing) & (d2_traffic == 0) & (d2_avail >= config.SLEEP_FULL_AVAIL_SEC) & base_ok
    out, w = [], config.SLEEP_SCORE_WEIGHTS
    for s, e in _windows(suspicious, missing, config.SLEEP_ALLOW_MISSING_GAP):
        sel = suspicious[s:e + 1]
        n_sus = int(sel.sum())
        if n_sus < config.SLEEP_MIN_RUN_INTERVALS:
            continue
        idx = np.arange(s, e + 1)[sel]
        base_mean = float(np.mean(d1_traffic[idx]))
        rrc = d2_rrc[idx]
        prb = d2_prb_pct[idx]
        rrc_zero = float(np.mean(rrc == 0))
        prb_zero = float(np.nanmean(prb <= config.SLEEP_PRB_NEAR_ZERO)) if np.isfinite(prb).any() else 0.0
        parts = {
            "duration": w["duration"] * min(1.0, n_sus / config.SLEEP_DURATION_FULL_SCORE_INTERVALS),
            "baseline": w["baseline"] * min(1.0, base_mean / config.SLEEP_BASELINE_FULL_BYTES),
            "rrc_zero": w["rrc_zero"] * rrc_zero,
            "prb_zero": w["prb_zero"] * prb_zero,
            "availability": w["availability"] * float(np.mean(d2_avail[idx] >= config.SLEEP_FULL_AVAIL_SEC)),
        }
        out.append({"start_idx": s, "end_idx": e, "suspicious_intervals": n_sus,
                    "score": round(sum(parts.values()), 1), "score_parts": parts,
                    "traffic_today_bytes": float(np.nansum(d2_traffic[s:e + 1])),
                    "traffic_yesterday_bytes": float(np.nansum(d1_traffic[s:e + 1])),
                    "avail_pct": round(100 * float(np.mean(d2_avail[idx])) / config.INTERVAL_SEC, 1),
                    "avg_prb_pct": round(float(np.nanmean(prb)), 2) if np.isfinite(prb).any() else None,
                    "avg_rrc": round(float(np.mean(rrc)), 1), "rrc_zero_share": rrc_zero,
                    "ongoing": bool(e >= len(d2_traffic) - 2)})
    return [o for o in out if o["score"] >= config.SLEEP_MIN_SCORE]


def confidence_label(score):
    if score >= config.SLEEP_HIGH_CONFIDENCE:
        return "high"
    return "medium" if score >= config.SLEEP_MEDIUM_CONFIDENCE else "low"


def detect_sleeping_cells(ds, traffic, prb_pct):
    """Compare day 2 with day 1 for every active cell. Returns list of suspect dicts."""
    day = ds.intervals_per_day
    if ds.n_int < 2 * day:
        return []
    out = []
    for i in range(ds.n_cells):
        if ds.cells.decommissioned_ts[i] == ds.cells.decommissioned_ts[i]:
            continue                                   # decommissioned: excluded
        for win in detect_cell(traffic[i, :day], traffic[i, day:2 * day], ds.avail[i, day:2 * day],
                               ds.rrc[i, day:2 * day], prb_pct[i, day:2 * day]):
            out.append({"cell_id": ds.cells.cell_id[i], "site_id": ds.cells.site_id[i],
                        "vendor": ds.cells.vendor[i],
                        "start_ts": ds.ts_of(day + win["start_idx"]),
                        "end_ts": ds.ts_of(day + win["end_idx"]) + config.INTERVAL_SEC,
                        "confidence": confidence_label(win["score"]), **win})
    out.sort(key=lambda s: -s["score"])
    get_logger("sleeping").info("Sleeping-cell suspects: %d", len(out))
    return out
