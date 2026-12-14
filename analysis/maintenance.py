"""R6: planned vs unplanned.

Maintenance windows are written in IST; KPI timestamps are UTC (IST = UTC + 5:30).
An incident is planned ONLY if it lies entirely inside an approved window of ITS OWN site.
A window by itself proves nothing - we only look at what the KPIs actually show.
"""
from datetime import datetime, timedelta, timezone

import pandas as pd

import config



def load_windows(path=None):
    """List of dicts with window start/end already converted to UTC epoch seconds."""
    df = pd.read_csv(path or config.MAINTENANCE_CSV)
    out = []
    for r in df.itertuples():
        def to_utc(text):
            dt = datetime.strptime(text, "%Y-%m-%d %H:%M").replace(
                tzinfo=timezone(timedelta(minutes=config.IST_OFFSET_MIN)))
            return int(dt.astimezone(timezone.utc).timestamp())
        out.append({"ticket": r.ticket, "site_id": r.site_id, "activity": r.activity,
                    "start_ts": to_utc(r.start_ist), "end_ts": to_utc(r.end_ist)})
    return out


def entirely_inside(inc, w):
    return w["start_ts"] <= inc["start_ts"] and inc["end_ts"] <= w["end_ts"]


def any_overlap(inc, w):
    return inc["start_ts"] < w["end_ts"] and w["start_ts"] < inc["end_ts"]


STRATEGIES = {"entirely_inside": entirely_inside, "any_overlap": any_overlap}


def classify(inc, windows, strategy=None):
    """Return ('planned', ticket) or ('unplanned', None)."""
    rule = STRATEGIES[strategy or config.MAINTENANCE_STRATEGY]
    for w in windows:
        if w["site_id"] == inc["site_id"] and rule(inc, w):
            return "planned", w["ticket"]
    return "unplanned", None


def windows_without_incident(windows, site_incidents):
    """Approved windows during which the KPIs show NO outage at that site."""
    return [w for w in windows
            if not any(i["site_id"] == w["site_id"] and any_overlap(i, w) for i in site_incidents)]
