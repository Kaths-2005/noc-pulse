"""R3: traffic from a running downlink byte counter.

Rules (default strategy "restart_uses_current"):
  first reading of a cell        -> 0
  current >= previous            -> current - previous
  current <  previous (restart)  -> current
Readings of a cell must be compared in CHRONOLOGICAL order after deduplication.
Missing intervals are skipped: the next reading is compared with the last one we have.
"""
import numpy as np

import config
from logging_config.logger import get_logger


def restart_uses_current(prev, cur):
    return cur - prev if cur >= prev else cur


def restart_is_zero(prev, cur):
    return cur - prev if cur >= prev else 0.0


def restart_skip_nan(prev, cur):
    return cur - prev if cur >= prev else float("nan")


STRATEGIES = {"restart_uses_current": restart_uses_current,
              "restart_is_zero": restart_is_zero,
              "restart_skip_nan": restart_skip_nan}


def traffic_delta(prev, cur, strategy=None):
    """Traffic for one reading. prev=None means first reading -> 0."""
    if prev is None:
        return 0.0
    return STRATEGIES[strategy or config.TRAFFIC_STRATEGY](prev, cur)


def traffic_series(counters, strategy=None):
    """counters: list of readings in time order (None = missing). Returns list of deltas (nan = missing)."""
    out, prev = [], None
    for c in counters:
        if c is None or c != c:
            out.append(float("nan"))
            continue
        out.append(traffic_delta(prev, c, strategy))
        prev = c
    return out


def compute_traffic_matrix(ds, strategy=None):
    """Traffic per cell per interval (bytes), NaN where there is no reading."""
    out = np.full(ds.dl.shape, np.nan)
    for i in range(ds.n_cells):
        out[i] = traffic_series(ds.dl[i], strategy)
    return out


def total_traffic_gb(traffic_matrix):
    total_bytes = float(np.nansum(traffic_matrix))
    get_logger("traffic").info("Total traffic %.2f GB (strategy=%s)",
                               total_bytes / config.BYTES_PER_GB, config.TRAFFIC_STRATEGY)
    return total_bytes / config.BYTES_PER_GB
