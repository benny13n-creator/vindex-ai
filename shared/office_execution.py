"""Request-free scope for one existing intake worker invocation."""
from contextlib import contextmanager
from contextvars import ContextVar

_source=ContextVar('office_intake_source',default=None)


def current_source():return _source.get()


def read_guard(job_id):
    from shared.office_instance import runtime_instance,OfficeDenied
    source=current_source()
    if source is None:
        instance=runtime_instance()
        if instance is not None and instance.kind=='worker':raise OfficeDenied('OFFICE_EXECUTION_UNCONFIRMED')
        return
    if source.source_id!=job_id:raise OfficeDenied('OFFICE_SOURCE_UNAVAILABLE')
    source.check('result_read',source.instance.resource_origin)


@contextmanager
def execution(source):
    token=_source.set(source)
    try:yield
    finally:_source.reset(token)
