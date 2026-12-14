from pipeline.cleaner import Reading

T0 = 1_796_601_600  # 2026-12-07T00:00:00Z
STEP = 300


def rd(seq, cell, i, dl=0, prb=10.0, rrc=1, avail=300, drops=0, att=1):
    """Reading for interval index i (i * 5 minutes after T0)."""
    return Reading(seq, T0 + i * STEP, cell, dl, prb, rrc, drops, att, avail)
