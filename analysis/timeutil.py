"""Small helpers to show epoch seconds as UTC / IST text."""
from datetime import datetime, timedelta, timezone

import config


def utc_str(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:%M")


def ist_str(ts):
    tz = timezone(timedelta(minutes=config.IST_OFFSET_MIN))
    return datetime.fromtimestamp(ts, tz).strftime("%Y-%m-%d %H:%M")


def iso_utc(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fmt_duration(minutes):
    h, m = divmod(int(minutes), 60)
    return f"{h}h {m:02d}m" if h else f"{m}m"
