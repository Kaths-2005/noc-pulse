import numpy as np
import pandas as pd

import config
from analysis import health_score, incidents, maintenance, prb, sleeping_cells, traffic
from analysis.loader import Dataset
from tests.helpers import T0, STEP


def make_ds(avail_rows, cells=None, dec=None, n_int=None):
    """Tiny Dataset: avail_rows = list of lists (NaN = missing reading)."""
    a = np.array(avail_rows, dtype=float)
    n_cells, n = a.shape
    cells = cells or [(f"S{i // 3}-{i % 3 + 1}", f"S{i // 3}", "ALPHA") for i in range(n_cells)]
    df = pd.DataFrame(cells, columns=["cell_id", "site_id", "vendor"])
    df["decommissioned_ts"] = np.nan if dec is None else dec
    z = np.zeros_like(a)
    return Dataset(df, T0, n, ~np.isnan(a), a, z, z.copy(), z.copy(), z.copy(), z.copy())


# ---------------------------------------------------------------- traffic (R3)
def test_first_reading_is_zero():
    assert traffic.traffic_delta(None, 5000) == 0


def test_counter_increase():
    assert traffic.traffic_delta(1000, 1600) == 600


def test_counter_reset_uses_current_value():
    assert traffic.traffic_delta(9000, 400) == 400


def test_series_with_reset_and_missing_reading():
    out = traffic.traffic_series([100, 250, None, 400, 50])
    assert out[0] == 0 and out[1] == 150
    assert np.isnan(out[2])                   # missing reading: no traffic invented
    assert out[3] == 150                      # compared with last real reading (250)
    assert out[4] == 50                       # reset


def test_alternative_traffic_strategy_is_selectable():
    assert traffic.traffic_delta(9000, 400, "restart_is_zero") == 0


# ---------------------------------------------------------------- incidents (R4/R5)
def test_two_consecutive_down_is_an_incident_one_is_not():
    ds = make_ds([[300, 0, 0, 300, 0, 300, 300, 300]])
    cis = incidents.cell_incidents(ds)
    assert len(cis) == 1 and cis[0]["start_ts"] == T0 + STEP and cis[0]["last_down_ts"] == T0 + 2 * STEP


def test_missing_reading_is_not_down_and_breaks_a_run():
    ds = make_ds([[300, 0, np.nan, 0, 300, 300]])
    assert incidents.cell_incidents(ds) == []        # 0, missing, 0 -> never 2 consecutive DOWN readings


def test_partial_availability_is_not_down():
    ds = make_ds([[300, 120, 120, 300]])
    assert incidents.cell_incidents(ds) == []


def test_decommissioned_cell_not_faulty_after_decommission():
    # cell stops reporting then (hypothetically) sends zeros after decommission time
    ds = make_ds([[300, 300, 0, 0, 0, 0]], dec=[T0 + 2 * STEP])
    assert incidents.cell_incidents(ds) == []


def test_site_level_merge_of_overlapping_cell_incidents():
    ds = make_ds([[300, 0, 0, 0, 300, 300, 300, 300],      # S0-1
                  [300, 300, 0, 0, 0, 300, 300, 300],      # S0-2 overlaps S0-1 -> merged
                  [300, 300, 300, 300, 300, 300, 0, 0]])   # S0-3 later, separate incident
    cis = incidents.cell_incidents(ds)
    sites = incidents.merge_site_incidents(cis)
    assert len(cis) == 3 and len(sites) == 2
    first = sites[0]
    assert first["cells"] == ["S0-1", "S0-2"] and first["n_cells"] == 2
    assert first["start_ts"] == T0 + STEP and first["end_ts"] == T0 + 5 * STEP and first["duration_min"] == 20


def test_merge_tolerance_is_configurable():
    ds = make_ds([[0, 0, 300, 300, 300], [300, 300, 0, 0, 300], [300] * 5])
    sites = incidents.merge_site_incidents(incidents.cell_incidents(ds), tolerance_min=5)
    assert len(sites) == 1


def test_different_sites_never_merge():
    ds = make_ds([[0, 0, 300], [300] * 3, [300] * 3, [0, 0, 300]])
    assert len(incidents.merge_site_incidents(incidents.cell_incidents(ds))) == 2


# ---------------------------------------------------------------- maintenance (R6)
def _write_maint(tmp_path, start, end, site="S0"):
    p = tmp_path / "m.csv"
    p.write_text(f"ticket,site_id,activity,start_ist,end_ist\nCHG-1,{site},Power audit,{start},{end}\n")
    return p


def test_ist_to_utc_conversion(tmp_path):
    # 2026-12-07 05:30 IST == 2026-12-07 00:00 UTC == T0
    w = maintenance.load_windows(_write_maint(tmp_path, "2026-12-07 05:30", "2026-12-07 07:00"))[0]
    assert w["start_ts"] == T0 and w["end_ts"] == T0 + 90 * 60


def test_planned_only_when_entirely_inside_window_of_same_site(tmp_path):
    ws = maintenance.load_windows(_write_maint(tmp_path, "2026-12-07 05:30", "2026-12-07 07:00"))
    inside = {"site_id": "S0", "start_ts": T0 + 600, "end_ts": T0 + 1800}
    sticks_out = {"site_id": "S0", "start_ts": T0 + 600, "end_ts": T0 + 6000}
    other_site = {"site_id": "S9", "start_ts": T0 + 600, "end_ts": T0 + 1800}
    assert maintenance.classify(inside, ws) == ("planned", "CHG-1")
    assert maintenance.classify(sticks_out, ws)[0] == "unplanned"
    assert maintenance.classify(other_site, ws)[0] == "unplanned"
    assert maintenance.classify(sticks_out, ws, "any_overlap")[0] == "planned"   # alternate strategy


def test_unconverted_ist_would_be_unplanned(tmp_path):
    # incident at 00:10 UTC; window written 00:00-01:00 IST is 18:30-19:30 UTC the day BEFORE
    ws = maintenance.load_windows(_write_maint(tmp_path, "2026-12-07 00:00", "2026-12-07 01:00"))
    inc = {"site_id": "S0", "start_ts": T0 + 600, "end_ts": T0 + 1200}
    assert maintenance.classify(inc, ws)[0] == "unplanned"


def test_window_without_outage_is_reported(tmp_path):
    ws = maintenance.load_windows(_write_maint(tmp_path, "2026-12-07 05:30", "2026-12-07 07:00"))
    assert maintenance.windows_without_incident(ws, []) == ws


# ---------------------------------------------------------------- PRB (R7)
def test_prb_charlie_ratio_becomes_percent_others_unchanged():
    assert prb.normalize_prb("CHARLIE", 0.5) == 50.0
    assert prb.normalize_prb("ALPHA", 50.0) == 50.0
    assert prb.normalize_prb("BRAVO", 12.5) == 12.5
    assert prb.normalize_prb("CHARLIE", None) is None


def test_prb_mean_excludes_empty_values():
    raw = np.array([[0.2, np.nan, 0.4], [10.0, 20.0, np.nan]])
    pct = prb.normalize_matrix(raw, ["CHARLIE", "ALPHA"])
    assert abs(prb.mean_prb(pct) - np.mean([20, 40, 10, 20])) < 1e-9


# ---------------------------------------------------------------- sleeping cells
def _day(n=288, busy=2e8):
    return np.full(n, busy)


def test_sleeping_cell_detected_with_evidence():
    d1, d2 = _day(), _day()
    d2[100:160] = 0                                     # 5 h silent while yesterday was busy
    avail = np.full(288, 300.0)
    wins = sleeping_cells.detect_cell(d1, d2, avail, np.where(d2 == 0, 0, 50), np.where(d2 == 0, 1.5, 60))
    assert len(wins) == 1
    w = wins[0]
    assert (w["start_idx"], w["end_idx"]) == (100, 159) and w["score"] >= config.SLEEP_HIGH_CONFIDENCE
    assert w["traffic_today_bytes"] == 0 and w["traffic_yesterday_bytes"] > 0


def test_naturally_quiet_hours_not_flagged():
    d1, d2 = _day(), _day()
    d1[100:160] = 1e5                                   # yesterday ALSO quiet at that time
    d2[100:160] = 0
    wins = sleeping_cells.detect_cell(d1, d2, np.full(288, 300.0), np.zeros(288), np.full(288, 1.0))
    assert wins == []


def test_low_traffic_but_nonzero_cell_not_flagged():
    d1, d2 = np.full(288, 2e6), np.full(288, 1.5e6)
    assert sleeping_cells.detect_cell(d1, d2, np.full(288, 300.0), np.ones(288), np.full(288, 5.0)) == []


def test_zero_traffic_while_down_is_an_outage_not_sleeping():
    d1, d2 = _day(), _day()
    d2[100:160] = 0
    avail = np.full(288, 300.0)
    avail[100:160] = 0
    assert sleeping_cells.detect_cell(d1, d2, avail, np.zeros(288), np.zeros(288)) == []


def test_missing_readings_inside_window_do_not_split_it():
    d1, d2 = _day(), _day()
    d2[100:160] = 0
    d2[120] = np.nan
    wins = sleeping_cells.detect_cell(d1, d2, np.full(288, 300.0), np.zeros(288), np.full(288, 1.0))
    assert len(wins) == 1 and wins[0]["suspicious_intervals"] == 59


def test_short_silence_not_flagged():
    d1, d2 = _day(), _day()
    d2[100:104] = 0
    assert sleeping_cells.detect_cell(d1, d2, np.full(288, 300.0), np.zeros(288), np.full(288, 1.0)) == []


# ---------------------------------------------------------------- health score
def test_perfect_cell_scores_100():
    total, _ = health_score.score_cell(100, 0, 0, 0, 0)
    assert total == 100


def test_naturally_low_traffic_healthy_cell_stays_healthy():
    # full availability, no incidents, never suspected, no 'expected active' intervals silent
    total, _ = health_score.score_cell(100, 0, 0, 0.0, 0.0)
    assert health_score.classify_score(total) == "healthy"


def test_repeated_outages_and_sleeping_lower_the_score():
    good, _ = health_score.score_cell(99, 0, 0, 0, 0)
    bad, _ = health_score.score_cell(90, 3, 90, 0.4, 0)
    assert bad < 50 < good
    assert health_score.classify_score(bad) == "critical"


def test_health_weights_sum_to_100_and_sleeping_weights_too():
    assert sum(config.HEALTH_WEIGHTS.values()) == 100
    assert sum(config.SLEEP_SCORE_WEIGHTS.values()) == 100
