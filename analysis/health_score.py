"""Network Health Score: every active cell gets 0-100.

score = sum of five components, each worth up to its weight (config.HEALTH_WEIGHTS):
  availability : % of reported time the cell was up (missing readings ignored)
  outages      : fewer repeated outages is better
  sleeping     : lowered by the sleeping-cell suspicion score
  traffic      : share of intervals that SHOULD carry traffic (yesterday did) but were silent
  prb          : lowered only if PRB is congested (>= HEALTH_PRB_CONGESTED) too often
A naturally quiet cell loses nothing: "should carry traffic" is judged from the cell's own
history, never from an absolute traffic level.
"""
import numpy as np

import config


def classify_score(score):
    if score >= config.HEALTH_HEALTHY_MIN:
        return "healthy"
    return "attention" if score >= config.HEALTH_ATTENTION_MIN else "critical"


def score_cell(avail_pct, n_incidents, sleeping_score, expected_active_silent_share, prb_congested_share):
    """Pure function - easy to unit test. Returns (total, components dict)."""
    w = config.HEALTH_WEIGHTS
    comp = {
        "availability": w["availability"] * max(0.0, min(1.0, avail_pct / 100.0)),
        "outages": w["outages"] * max(0.0, 1 - config.HEALTH_OUTAGE_PENALTY_PER_INCIDENT * n_incidents),
        "sleeping": w["sleeping"] * (1 - min(1.0, sleeping_score / 100.0)),
        "traffic": w["traffic"] * (1 - min(1.0, expected_active_silent_share)),
        "prb": w["prb"] * (1 - min(1.0, prb_congested_share / config.HEALTH_PRB_CONGESTED_SHARE_FOR_ZERO)),
    }
    return round(sum(comp.values()), 1), {k: round(v, 1) for k, v in comp.items()}


def compute_health(ds, traffic, prb_pct, cell_incs, sleepers):
    """List of per-cell dicts (decommissioned cells get status 'decommissioned', no score)."""
    day = ds.intervals_per_day
    inc_count, sleep_score = {}, {}
    for c in cell_incs:
        inc_count[c["cell_id"]] = inc_count.get(c["cell_id"], 0) + 1
    for s in sleepers:
        sleep_score[s["cell_id"]] = max(sleep_score.get(s["cell_id"], 0), s["score"])
    rows = []
    for i in range(ds.n_cells):
        cid = ds.cells.cell_id[i]
        base = {"cell_id": cid, "site_id": ds.cells.site_id[i], "vendor": ds.cells.vendor[i]}
        if ds.cells.decommissioned_ts[i] == ds.cells.decommissioned_ts[i]:
            rows.append({**base, "score": None, "status": "decommissioned", "components": {}})
            continue
        pres = ds.present[i]
        avail_pct = 100 * np.nansum(ds.avail[i]) / (config.INTERVAL_SEC * max(1, pres.sum()))
        expected = np.nan_to_num(traffic[i, :day]) >= config.SLEEP_BASELINE_MIN_BYTES
        d2 = traffic[i, day:2 * day]
        n_exp = int(expected.sum())
        silent = float(np.sum(expected & (d2 == 0)) / n_exp) if n_exp else 0.0
        p = prb_pct[i][np.isfinite(prb_pct[i])]
        cong = float(np.mean(p >= config.HEALTH_PRB_CONGESTED)) if len(p) else 0.0
        total, comp = score_cell(avail_pct, inc_count.get(cid, 0), sleep_score.get(cid, 0.0), silent, cong)
        rows.append({**base, "score": total, "status": classify_score(total), "components": comp,
                     "availability_pct": round(avail_pct, 2), "incidents": inc_count.get(cid, 0)})
    return rows
