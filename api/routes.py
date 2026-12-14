"""Backend interfaces. Each function returns a plain dict that is ready for JSON.

Every response has the same shape:
    {"handover_ref": "NOC-2930", "endpoint": ..., "generated_utc": ..., "data": {...}}
No raw KPI rows are exposed - only derived, aggregated results.
"""
import math
import time

import numpy as np

import config
from analysis.engine import compute_all
from logging_config.logger import get_logger, read_recent_activity

_cache = {"key": None, "results": None}


def get_results(force=False):
    """Compute once, reuse until the database or config values change."""
    mtime = config.DB_PATH.stat().st_mtime if config.DB_PATH.exists() else 0
    cfg = tuple(sorted((k, repr(v)) for k, v in vars(config).items() if k.isupper()))
    key = (mtime, cfg)
    if force or _cache["key"] != key:
        _cache["results"], _cache["key"] = compute_all(), key
    return _cache["results"]


def _clean(o):
    """Make numpy / NaN values JSON friendly."""
    if isinstance(o, dict):
        return {str(k): _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple, set)):
        return [_clean(v) for v in o]
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating, float)):
        return None if (math.isnan(o) or math.isinf(o)) else float(o)
    if isinstance(o, np.bool_):
        return bool(o)
    return o


def envelope(endpoint, data):
    return _clean({"handover_ref": config.HANDOVER_REF, "endpoint": endpoint,
                   "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "data": data})


def _log(name):
    get_logger("api").info("GET %s", name)


def network_summary():
    _log("summary")
    r = get_results()
    return envelope("summary", {**r.summary, "handover": r.handover})


def traffic_statistics():
    _log("traffic")
    r = get_results()
    ds, tm, day = r.ds, r.traffic_matrix, r.ds.intervals_per_day
    by_vendor = {v: float(np.nansum(tm[(ds.cells.vendor == v).to_numpy()])) / config.BYTES_PER_GB
                 for v in sorted(ds.cells.vendor.unique())}
    by_day = [round(float(np.nansum(tm[:, d:d + day])) / config.BYTES_PER_GB, 2)
              for d in range(0, ds.n_int, day)]
    return envelope("traffic", {"total_gb": r.summary["total_traffic_gb"], "strategy": config.TRAFFIC_STRATEGY,
                                "by_day_gb": by_day, "by_vendor_gb": {k: round(v, 2) for k, v in by_vendor.items()},
                                "avg_prb_pct": r.summary["avg_prb_pct"]})


def cell_status():
    _log("cells")
    r = get_results()
    return envelope("cells", {"count": len(r.cell_status), "cells": [
        {"cell_id": c["cell_id"], "site_id": c["site_id"], "vendor": c["vendor"], "status": c["status"],
         "health_score": c["score"]} for c in r.cell_status]})


def incident_list():
    _log("incidents")
    r = get_results()
    keys = ("site_id", "cells", "n_cells", "start_utc", "end_utc", "start_ist", "end_ist", "duration_min",
            "status", "ticket", "severity", "type")
    return envelope("incidents", {"count": len(r.incidents),
                                  "unplanned": r.summary["unplanned_incidents"],
                                  "incidents": [{k: i[k] for k in keys} for i in r.incidents]})


def sleeping_cell_suspects():
    _log("sleeping-cells")
    r = get_results()
    from analysis.timeutil import utc_str
    return envelope("sleeping-cells", {"count": len(r.sleeping), "note": "Suspicion only - not a confirmed failure",
                                       "suspects": [{**{k: s[k] for k in (
                                           "cell_id", "site_id", "score", "confidence", "suspicious_intervals",
                                           "traffic_today_bytes", "traffic_yesterday_bytes", "avail_pct",
                                           "avg_prb_pct", "avg_rrc", "ongoing")},
                                           "start_utc": utc_str(s["start_ts"]), "end_utc": utc_str(s["end_ts"])}
                                           for s in r.sleeping],
                                       "alerts": [a for a in r.alerts if a["category"] == "Possible sleeping cell"]})


def health_scores():
    _log("health")
    r = get_results()
    return envelope("health", {"network_score": r.summary["network_health_score"],
                               "healthy": r.summary["healthy_cells"], "attention": r.summary["attention_cells"],
                               "critical": r.summary["critical_cells"], "cells": r.health})


def processing_statistics():
    _log("processing")
    r = get_results()
    status = {}
    try:
        import json
        status = json.loads(config.STATUS_JSON.read_text())
    except (OSError, ValueError):
        pass
    return envelope("processing", {"last_run": r.pipeline_stats, "live_status": status})


def system_logs(n=50):
    _log("logs")
    return envelope("logs", {"lines": read_recent_activity(n)})


ROUTES = {"/api/summary": network_summary, "/api/traffic": traffic_statistics,
          "/api/cells": cell_status, "/api/incidents": incident_list,
          "/api/sleeping-cells": sleeping_cell_suspects, "/api/health": health_scores,
          "/api/processing": processing_statistics, "/api/logs": system_logs}
