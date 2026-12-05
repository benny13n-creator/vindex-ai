"""Request-free scope for one existing intake worker invocation."""
from contextlib import contextmanager
from contextvars import ContextVar

_source=ContextVar('office_intake_source',default=None)


def current_source():return _source.get()


@contextmanager
def execution(source):
    token=_source.set(source)
    try:yield
    finally:_source.reset(token)
