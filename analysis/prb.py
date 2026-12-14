"""R7: PRB utilisation normalisation.

The data dictionary says all vendors send percent. The real data shows
CHARLIE sends a 0..1 ratio, so it is multiplied by 100 (config.PRB_VENDOR_SCALE).
Empty values are excluded from every average.
"""
import numpy as np

import config


def normalize_prb(vendor, value, scale=None):
    """Single value -> percent. None/NaN stays None."""
    if value is None or value != value:
        return None
    return value * (scale or config.PRB_VENDOR_SCALE).get(vendor, 1.0)


def normalize_matrix(prb_raw, vendors, scale=None):
    """prb_raw (cells x intervals), vendors list aligned with rows -> percent matrix."""
    factors = np.array([(scale or config.PRB_VENDOR_SCALE).get(v, 1.0) for v in vendors])
    return prb_raw * factors[:, None]


def mean_prb(prb_pct):
    """Mean over all clean (non-empty) readings."""
    return float(np.nanmean(prb_pct))
