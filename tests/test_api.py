import pytest

import config
from api import routes
from api.routes import ROUTES, envelope

needs_data = pytest.mark.skipif(not config.DB_PATH.exists(), reason="run `python main.py ingest` first")


def test_envelope_always_carries_handover_ref():
    out = envelope("x", {"a": 1})
    assert out["handover_ref"] == "NOC-2930" and out["data"] == {"a": 1}


def test_envelope_cleans_nan_and_numpy():
    import numpy as np
    assert envelope("x", {"v": float("nan"), "n": np.int64(3)})["data"] == {"v": None, "n": 3}


@needs_data
@pytest.mark.parametrize("path", sorted(ROUTES))
def test_every_endpoint_has_handover_ref_and_same_shape(path):
    body = ROUTES[path]()
    assert body["handover_ref"] == "NOC-2930"
    assert set(body) == {"handover_ref", "endpoint", "generated_utc", "data"}


@needs_data
def test_summary_numbers_match_incident_list():
    s, i = routes.network_summary()["data"], routes.incident_list()["data"]
    assert s["unplanned_incidents"] == i["unplanned"]
