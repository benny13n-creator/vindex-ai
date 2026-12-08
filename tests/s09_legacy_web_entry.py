"""Existing normal web routes, actual GoTrue/DB/Storage; loopback transports only."""
import os
from tests.s09_rate_clock import install as rate_clock
clock=rate_clock(os.environ['S09_LAB_RATE_CLOCK'])
from tests.s06_reply_web_entry import app
import api
api._time=clock
from tests.s09_legacy_transports import install
install()
