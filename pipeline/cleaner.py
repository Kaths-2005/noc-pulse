"""Row cleaning: turn raw CSV strings into typed Reading tuples.

This is the CPU work that is spread over multiple worker processes.
Bad rows are counted and skipped, never allowed to crash the pipeline.
PRB is stored RAW here; vendor normalisation happens later in analysis/prb.py
so a rule change does not need a re-ingest.
"""
from collections import namedtuple
from datetime import datetime, timezone

Reading = namedtuple("Reading", "ingest_seq ts cell_id dl_bytes_total prb_raw "
                                "rrc_conn drop_calls call_attempts avail_sec")

_ts_cache = {}   # only ~576 distinct timestamps exist, so parse each string once


def parse_ts(text):
    """'2026-12-07T00:00:00Z' -> epoch seconds (UTC)."""
    v = _ts_cache.get(text)
    if v is None:
        dt = datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        v = int(dt.timestamp())
        _ts_cache[text] = v
    return v


def clean_row(row):
    """Return a Reading, or raise ValueError/IndexError for malformed rows."""
    prb = row[4].strip()
    return Reading(int(row[0]), parse_ts(row[1]), row[2].strip(), int(row[3]),
                   float(prb) if prb != "" else None,
                   int(row[5]), int(row[6]), int(row[7]), int(row[8]))


def clean_chunk(chunk):
    """Clean one chunk. Returns (readings_in_original_order, number_of_bad_rows)."""
    good, bad = [], 0
    for row in chunk:
        try:
            good.append(clean_row(row))
        except (ValueError, IndexError):
            bad += 1
    return good, bad
