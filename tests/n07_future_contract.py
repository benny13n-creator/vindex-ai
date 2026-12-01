"""Explicit test-only access to the retained future N07 approval contract.

No autouse fixture, environment switch, account role or runtime default is
changed. Profile-example seeding restores the denied capability before any
actual browser scenario starts. These tests are not production N07 approval.
"""
from contextlib import contextmanager
from unittest.mock import patch

import pytest


@contextmanager
def future_n07_approval_contract():
    with patch("routers.drafting._n07_client_reply_approval_available", return_value=True):
        yield


@pytest.fixture
def future_n07_approval_enabled():
    with future_n07_approval_contract():
        yield
