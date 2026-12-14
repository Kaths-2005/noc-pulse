"""Rule-based alert engine: every detection becomes a human-readable alert.

Alert fields: category, severity, affected, detected (UTC text + epoch), evidence (list),
explanation (sentence(s)), suggested_action. No external AI - only templates filled with
the numbers that triggered the rule, so every statement can be traced back to data.
Wording is deliberately cautious: we report SUSPICION, not confirmed hardware failure.
"""
from analysis.timeutil import fmt_duration, ist_str, iso_utc, utc_str

SEVERITY_ORDER = {"critical": 0, "major": 1, "minor": 2, "info": 3}


def _gb(b):
    return f"{b / 1e9:.2f} GB"


def explain_incident(inc):
    dur = fmt_duration(inc["duration_min"])
    cells = ", ".join(inc["cells"])
    when = f"{ist_str(inc['start_ts'])} to {ist_str(inc['end_ts'])} IST ({dur})"
    evidence = [f"{inc['n_cells']} cell(s) reported avail_sec = 0 for consecutive intervals: {cells}",
                f"Window: {when}"]
    if inc["status"] == "planned":
        return {
            "category": "Planned maintenance outage", "severity": "info",
            "explanation": (f"Site {inc['site_id']} was down for {dur}, entirely inside approved window "
                            f"{inc['ticket']}. The outage is classified as planned."),
            "evidence": evidence + [f"Approved window {inc['ticket']} fully covers the outage"],
            "suggested_action": "Confirm with the change owner that the work was completed and all "
                                "cells are carrying traffic again.",
        }
    why = ("There is no approved maintenance window for this site that fully covers the outage."
           if not inc.get("partial_window") else
           f"It only partly overlaps approved window {inc['partial_window']}, so it is not planned.")
    full = "All cells of the site were affected, which points to a site-level cause (power, transport or baseband). " \
        if inc["n_cells"] >= 3 else ""
    return {
        "category": "Unplanned outage", "severity": inc["severity"],
        "explanation": (f"Site {inc['site_id']} lost availability on {inc['n_cells']} cell(s) for {dur}. "
                        f"{why} {full}This is an unplanned incident.").replace("  ", " ").strip(),
        "evidence": evidence + [why],
        "suggested_action": "Check site alarms, power and backhaul for this site; review the "
                            "ticket history and confirm recovery.",
    }


def explain_sleeping(s):
    return {
        "category": "Possible sleeping cell",
        "severity": "major" if s["confidence"] == "high" else "minor",
        "explanation": (f"Cell {s['cell_id']} reports full availability but recorded zero traffic for "
                        f"{fmt_duration(s['suspicious_intervals'] * 5)}. The same cell carried "
                        f"{_gb(s['traffic_yesterday_bytes'])} during the equivalent period yesterday, and shows "
                        f"{s['avg_rrc']:.0f} average RRC connections and PRB of {s['avg_prb_pct']}%. "
                        f"This behaviour indicates a possible sleeping cell (suspicion, not confirmed)."),
        "evidence": [f"Availability {s['avail_pct']}% while traffic = 0",
                     f"Traffic today {_gb(s['traffic_today_bytes'])} vs yesterday {_gb(s['traffic_yesterday_bytes'])} (same time of day)",
                     f"RRC connections = 0 in {s['rrc_zero_share'] * 100:.0f}% of the silent intervals",
                     f"Suspicion score {s['score']} / 100 ({s['confidence']} confidence)"],
        "suggested_action": ("Check the cell in the RAN/OSS (RF output, S1/X2 links, cell barring), "
                             "and try a cell lock/unlock if confirmed silent." +
                             (" The cell is still silent at the end of the data - treat as urgent." if s["ongoing"] else "")),
    }


def explain_health(h):
    comp = ", ".join(f"{k} {v}" for k, v in h["components"].items())
    return {
        "category": "Low health score",
        "severity": "critical" if h["status"] == "critical" else "minor",
        "explanation": f"Cell {h['cell_id']} has a health score of {h['score']}/100 ({h['status']}).",
        "evidence": [f"Score components: {comp}"],
        "suggested_action": "Review the lowest scoring component first (see evidence).",
    }


def explain_idle_window(w):
    return {
        "category": "Maintenance window without outage", "severity": "info",
        "explanation": (f"Approved window {w['ticket']} ({w['activity']}) for site {w['site_id']} shows no "
                        f"outage in the KPIs. An approved window does not prove the work happened."),
        "evidence": [f"Window {ist_str(w['start_ts'])} to {ist_str(w['end_ts'])} IST, no avail_sec = 0 at the site"],
        "suggested_action": "Ask the change owner whether the work was done, postponed or non-disruptive.",
    }


def _finish(base, affected, detected_ts):
    base.update(affected=affected, detected_ts=detected_ts, detected_utc=utc_str(detected_ts),
                detected_iso=iso_utc(detected_ts))
    return base


def build_alerts(incidents, sleepers, health_rows, idle_windows, min_down_intervals=2, interval_sec=300):
    alerts = []
    for inc in incidents:
        detected = inc["start_ts"] + (min_down_intervals - 1) * interval_sec  # when the 2nd down reading arrived
        alerts.append(_finish(explain_incident(inc), inc["site_id"], detected))
    for s in sleepers:
        alerts.append(_finish(explain_sleeping(s), s["cell_id"], s["start_ts"]))
    for h in health_rows:
        if h["status"] == "critical":
            alerts.append(_finish(explain_health(h), h["cell_id"], 0))
    for w in idle_windows:
        alerts.append(_finish(explain_idle_window(w), w["site_id"], w["start_ts"]))
    alerts.sort(key=lambda a: (SEVERITY_ORDER[a["severity"]], -a["detected_ts"]))
    return alerts
