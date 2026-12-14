import pytest

import config


@pytest.fixture(autouse=True)
def _original_incident_rule():
    """Unit tests of the original R5 rule (2 down intervals) pin it explicitly,
    so the live config value (changed by the change request) does not affect them."""
    old = config.MIN_CONSECUTIVE_DOWN
    config.MIN_CONSECUTIVE_DOWN = 2
    yield
    config.MIN_CONSECUTIVE_DOWN = old
