"""Never let the LAB bootstrap repair target the host interpreter."""
from pathlib import Path
import pytest
from scripts.output10_lab import bootstrap


def test_reject_global_interpreter(monkeypatch, tmp_path):
    monkeypatch.setattr(bootstrap.sys, 'prefix', str(tmp_path))
    monkeypatch.setattr(bootstrap.sys, 'base_prefix', str(tmp_path))
    with pytest.raises(ValueError, match='EXPLICIT_DISPOSABLE'):
        bootstrap.admit(tmp_path)


def test_reject_wrong_venv(monkeypatch, tmp_path):
    monkeypatch.setattr(bootstrap.sys, 'prefix', str(tmp_path))
    monkeypatch.setattr(bootstrap.sys, 'base_prefix', str(tmp_path/'host'))
    with pytest.raises(ValueError, match='EXPLICIT_DISPOSABLE'):
        bootstrap.admit(tmp_path/'other')


def test_explicit_descriptor_required(monkeypatch, tmp_path):
    monkeypatch.setattr(bootstrap.sys, 'prefix', str(tmp_path))
    monkeypatch.setattr(bootstrap.sys, 'base_prefix', str(tmp_path/'host'))
    with pytest.raises(ValueError, match='VENV_DESCRIPTOR'):
        bootstrap.admit(tmp_path)
    (tmp_path/'pyvenv.cfg').write_text('home = SYNTHETIC')
    assert bootstrap.admit(tmp_path) == Path(tmp_path).resolve()
