"""Runs every analysis step and returns ONE Results object.

The dashboard and API only read this object - they contain no business logic.
To re-run after a config change:  importlib.reload(config) is not needed because every
module reads config.X at call time; just call compute_all() again.
"""
import json
import sqlite3
import time
from dataclasses import dataclass, field

import numpy as np

import config
from intelligence.alert_explanation import build_alerts
from logging_config.logger import get_logger
from . import health_score, incidents as inc_mod, maintenance, prb, sleeping_cells, traffic
from .loader import load_dataset
from .timeutil import fmt_duration, ist_str, utc_str


@dataclass
class Results:
    ds: object
    traffic_matrix: np.ndarray
    prb_pct: np.ndarray
    pipeline_stats: dict
    summary: dict
    incidents: list
    cell_incidents: list
    sleeping: list
    health: list
    alerts: list
    windows: list
    idle_windows: list
    handover: dict
    cell_status: list = field(default_factory=list)


def _pipeline_stats(db_path):
    conn = sqlite3.connect(db_path or config.DB_PATH)
    row = conn.execute("SELECT stats_json FROM pipeline_runs ORDER BY id DESC LIMIT 1").fetchone()
    conn.close()
    return json.loads(row[0]) if row else {}


def compute_all(db_path=None, cells_path=None, maintenance_path=None):
    t0 = time.perf_counter()
    ds = load_dataset(db_path, cells_path)
    tm = traffic.compute_traffic_matrix(ds)
    total_gb = traffic.total_traffic_gb(tm)
    prb_pct = prb.normalize_matrix(ds.prb_raw, ds.cells.vendor.tolist())
    mean_prb = prb.mean_prb(prb_pct)

    cell_incs, sites = inc_mod.detect_incidents(ds)
    windows = maintenance.load_windows(maintenance_path)
    for s in sites:
        s["status"], s["ticket"] = maintenance.classify(s, windows)
        s["partial_window"] = None
        if s["status"] == "unplanned":
            for w in windows:
                if w["site_id"] == s["site_id"] and maintenance.any_overlap(s, w):
                    s["partial_window"] = w["ticket"]
        s["severity"] = "info" if s["status"] == "planned" else inc_mod.severity_for(s)
        s["start_utc"], s["end_utc"] = utc_str(s["start_ts"]), utc_str(s["end_ts"])
        s["start_ist"], s["end_ist"] = ist_str(s["start_ts"]), ist_str(s["end_ts"])
        s["type"] = "full-site" if s["n_cells"] >= 3 else "partial-site"
    idle = maintenance.windows_without_incident(windows, sites)

    sleepers = sleeping_cells.detect_sleeping_cells(ds, tm, prb_pct)
    health = health_score.compute_health(ds, tm, prb_pct, cell_incs, sleepers)
    alerts = build_alerts(sites, sleepers, health, idle,
                          config.MIN_CONSECUTIVE_DOWN, config.INTERVAL_SEC)

    scored = [h["score"] for h in health if h["score"] is not None]
    n = lambda st: sum(1 for h in health if h["status"] == st)
    last = ds.n_int - 1
    down_now = {ds.cells.cell_id[i] for i in range(ds.n_cells)
                if ds.present[i, last] and ds.avail[i, last] <= config.DOWN_AVAIL_SEC_MAX}
    unplanned = [s for s in sites if s["status"] == "unplanned"]
    summary = {
        "total_cells": ds.n_cells,
        "active_cells": len(scored),
        "decommissioned_cells": n("decommissioned"),
        "healthy_cells": n("healthy"), "attention_cells": n("attention"), "critical_cells": n("critical"),
        "down_cells_now": len(down_now),
        "cells_with_outage": len({c["cell_id"] for c in cell_incs}),
        "sleeping_suspects": len({s["cell_id"] for s in sleepers}),
        "total_incidents": len(sites), "planned_incidents": len(sites) - len(unplanned),
        "unplanned_incidents": len(unplanned),
        "total_traffic_gb": round(total_gb, 2),
        "avg_prb_pct": round(mean_prb, 2),
        "network_health_score": round(float(np.mean(scored)), 1) if scored else None,
        "period_start_utc": utc_str(ds.t0), "period_end_utc": utc_str(ds.ts_of(last)),
        "period_start_ist": ist_str(ds.t0), "period_end_ist": ist_str(ds.ts_of(last)),
        "compute_seconds": round(time.perf_counter() - t0, 2),
    }
    sleepers_ids = {s["cell_id"] for s in sleepers}
    status_rows = []
    for h in health:
        st = h["status"]
        if h["cell_id"] in down_now:
            st = "down"
        elif h["cell_id"] in sleepers_ids and st != "decommissioned":
            st = "sleeping-suspect"
        status_rows.append({**h, "status": st, "health_status": h["status"]})
    results = Results(ds, tm, prb_pct, _pipeline_stats(db_path), summary, sites, cell_incs, sleepers,
                      health, alerts, windows, idle, {}, status_rows)
    results.handover = build_handover(results, last)
    get_logger("performance").info("Analysis finished in %.2fs", summary["compute_seconds"])
    return results


def build_handover(r, last_idx):
    """Shift-handover text generated only from the processed results."""
    s, ds = r.summary, r.ds
    unplanned = [i for i in r.incidents if i["status"] == "unplanned"]
    planned = [i for i in r.incidents if i["status"] == "planned"]
    last_ts = ds.ts_of(last_idx)
    ongoing = [i for i in r.incidents if i["end_ts"] > last_ts]
    still_silent = [x for x in r.sleeping if x["ongoing"]]
    happened = [f"Between {s['period_start_ist']} and {s['period_end_ist']} IST the network carried "
                f"{s['total_traffic_gb']:,.2f} GB with an average PRB utilisation of {s['avg_prb_pct']}%.",
                f"{len(unplanned)} unplanned and {len(planned)} planned site incident(s) were detected; "
                f"{s['sleeping_suspects']} cell(s) are suspected of sleeping."]
    sites = sorted({i["site_id"] for i in unplanned})
    sites_txt = [f"Unplanned: {', '.join(sites)}" if sites else "No site had an unplanned outage."]
    if planned:
        sites_txt.append("Planned (inside approved windows): " + ", ".join(sorted({i['site_id'] for i in planned})))
    unresolved = [f"Incident still active at site {i['site_id']}" for i in ongoing] + \
                 [f"Cell {x['cell_id']} still silent at end of data" for x in still_silent]
    if not unresolved:
        unresolved = ["No outage or sleeping-cell suspicion is still active at the end of the data."]
    invest = [f"{x['cell_id']} (score {x['score']}, {x['confidence']}): zero traffic for "
              f"{fmt_duration(x['suspicious_intervals'] * 5)}" for x in r.sleeping]
    invest += [f"{h['cell_id']}: health {h['score']} (critical)" for h in r.health if h["status"] == "critical"]
    if r.idle_windows:
        invest += [f"Window {w['ticket']} at {w['site_id']} shows no outage - confirm work status" for w in r.idle_windows]
    prio = []
    for i in sorted(unplanned, key=lambda x: (inc_mod.severity_for(x) != "critical", -x["duration_min"]))[:3]:
        prio.append(f"Root-cause the {fmt_duration(i['duration_min'])} unplanned outage at {i['site_id']} "
                    f"({i['n_cells']} cell(s)).")
    if r.sleeping:
        prio.append("Investigate sleeping-cell suspects: " + ", ".join(x["cell_id"] for x in r.sleeping[:5]) + ".")
    if r.idle_windows:
        prio.append("Reconcile approved maintenance windows that show no outage.")
    prio = prio or ["No priority actions - continue routine monitoring."]
    return {"what_happened": happened, "sites_affected": sites_txt, "unresolved": unresolved,
            "cells_to_investigate": invest or ["None"], "next_shift_priorities": prio}


def headline(r):
    """Compact numbers for the CLI / answer sheet."""
    s = r.summary
    return {"handover_ref": config.HANDOVER_REF,
            "traffic_strategy": config.TRAFFIC_STRATEGY, "maintenance_strategy": config.MAINTENANCE_STRATEGY,
            "total_rows_read": r.pipeline_stats.get("total_rows_read"),
            "unique_readings": r.pipeline_stats.get("unique_readings"),
            "duplicate_rows_removed": r.pipeline_stats.get("duplicate_rows_removed"),
            "A6_total_traffic_gb": f"{s['total_traffic_gb']:.2f}",
            "mean_prb_pct": f"{s['avg_prb_pct']:.2f}",
            "total_site_incidents": s["total_incidents"],
            "A7_unplanned_incidents": s["unplanned_incidents"],
            "planned_incidents": s["planned_incidents"],
            "sleeping_suspects": [x["cell_id"] for x in r.sleeping],
            "network_health_score": s["network_health_score"]}
