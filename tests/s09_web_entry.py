"""Same normal LAB web/Auth, with only a deterministic rate-window clock."""
import os
from tests.s09_rate_clock import install
clock=install(os.environ['S09_LAB_RATE_CLOCK'])
from tests.s06_reply_web_entry import app
import api
api._time=clock
