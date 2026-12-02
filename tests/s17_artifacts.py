"""Scoped synthetic-test outputs; ordinary pytest needs no private launcher.

Imported only by the sprint modules which write evidence. An explicitly owned
launcher directory/identity remains authoritative; otherwise outputs belong to
that test's tmp_path. No repository artifact directory or global pytest plugin.
"""
import os
from pathlib import Path
import uuid

import pytest


@pytest.fixture(autouse=True)
def sprint_artifacts(tmp_path, monkeypatch):
    supplied = os.environ.get('VX_TEST_ARTIFACTS')
    root = Path(supplied) if supplied else tmp_path / 'artifacts'
    assert root.is_absolute(), 'Explicit test artifact directory must be absolute'
    root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv('VX_TEST_ARTIFACTS', str(root))
    if not os.environ.get('VX_S08_RUN_ID'):
        monkeypatch.setenv('VX_S08_RUN_ID', uuid.uuid4().hex)
    if not os.environ.get('VX_S08_CODE_SHA'):
        monkeypatch.setenv('VX_S08_CODE_SHA', os.environ.get('GITHUB_SHA') or 'UNIDENTIFIED_LOCAL_TEST')
    return root
