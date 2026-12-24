"""No native startup failure may masquerade as SKIP in a qualified LAB."""
import inspect
import subprocess
import pytest
from tests import test_wave10_test_db_bootstrap as target

def test_available_cluster_start_failure_is_failure_with_diagnostic(monkeypatch,tmp_path_factory):
    monkeypatch.setattr(target,'pokreni',lambda *a,**k:subprocess.CompletedProcess(a,1,'SYNTHETIC START FAILED','SYNTHETIC detail'))
    monkeypatch.setattr(target.tdb,'port_slusa',lambda *a,**k:False)
    fn=target.test_klaster.__wrapped__
    generator=fn(tmp_path_factory) if inspect.signature(fn).parameters else fn()
    try:next(generator)
    except BaseException as exc:
        assert isinstance(exc,pytest.fail.Exception),type(exc).__name__
        assert 'SYNTHETIC START FAILED' in str(exc) and 'SYNTHETIC detail' in str(exc)
    else:pytest.fail('Startup failure was accepted')

