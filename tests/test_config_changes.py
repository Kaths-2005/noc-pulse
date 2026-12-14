"""Proves a rule change needs ONE config value, not new code."""
import numpy as np

import config
from analysis import incidents, maintenance, traffic
from tests.test_analysis import make_ds
from tests.helpers import T0


def test_traffic_strategy_switch_changes_total(monkeypatch):
    counters = [100, 500, 50, 150]                       # reset at index 2
    original = sum(traffic.traffic_series(counters))
    monkeypatch.setattr(config, "TRAFFIC_STRATEGY", "restart_is_zero")
    changed = sum(traffic.traffic_series(counters))
    assert original == 400 + 50 + 100 and changed == 400 + 0 + 100


def test_min_consecutive_down_is_configurable(monkeypatch):
    ds = make_ds([[300, 0, 0, 300, 300]])
    assert len(incidents.cell_incidents(ds)) == 1
    monkeypatch.setattr(config, "MIN_CONSECUTIVE_DOWN", 3)
    assert incidents.cell_incidents(ds) == []


def test_down_threshold_is_configurable(monkeypatch):
    ds = make_ds([[300, 100, 100, 300]])
    assert incidents.cell_incidents(ds) == []
    monkeypatch.setattr(config, "DOWN_AVAIL_SEC_MAX", 150)
    assert len(incidents.cell_incidents(ds)) == 1


def test_maintenance_strategy_is_configurable(monkeypatch):
    w = [{"ticket": "T", "site_id": "S0", "start_ts": T0, "end_ts": T0 + 600}]
    inc = {"site_id": "S0", "start_ts": T0 + 300, "end_ts": T0 + 900}
    assert maintenance.classify(inc, w)[0] == "unplanned"
    monkeypatch.setattr(config, "MAINTENANCE_STRATEGY", "any_overlap")
    assert maintenance.classify(inc, w)[0] == "planned"


def test_change_request_three_consecutive_down(monkeypatch):
    monkeypatch.setattr(config, "MIN_CONSECUTIVE_DOWN", 3)
    two = make_ds([[300, 0, 0, 300, 300, 300]])
    three = make_ds([[300, 0, 0, 0, 300, 300]])
    assert incidents.cell_incidents(two) == []
    assert len(incidents.cell_incidents(three)) == 1
