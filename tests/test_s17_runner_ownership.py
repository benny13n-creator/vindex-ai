"""The existing owned launcher remains fail-closed on production Python3.11."""
import importlib.util,json
from pathlib import Path
import pytest

def launcher():
    p=Path(__file__).resolve().parents[1]/'scripts/sprint16/run_checks.py'
    spec=importlib.util.spec_from_file_location('s17_owned_launcher',p)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

def test_owned_directory_and_separate_evidence_work_on_current_python(tmp_path):
    runtime=tmp_path/'runtime';evidence=tmp_path/'evidence';runtime.mkdir();evidence.mkdir()
    (evidence/'OWNERSHIP.json').write_text(json.dumps({'runtime_root':str(runtime.resolve()),'evidence_root':str(evidence.resolve())}))
    assert launcher().owned(runtime,evidence)==(runtime.resolve(),evidence.resolve())

def test_wrong_owner_marker_is_rejected_before_test_resources(tmp_path):
    runtime=tmp_path/'runtime';evidence=tmp_path/'evidence';runtime.mkdir();evidence.mkdir()
    (evidence/'OWNERSHIP.json').write_text(json.dumps({'runtime_root':str(tmp_path/'other'),'evidence_root':str(evidence.resolve())}))
    with pytest.raises(AssertionError):launcher().owned(runtime,evidence)

def test_runtime_cannot_contain_the_evidence(tmp_path):
    runtime=tmp_path/'runtime';evidence=runtime/'evidence';evidence.mkdir(parents=True)
    (evidence/'OWNERSHIP.json').write_text(json.dumps({'runtime_root':str(runtime.resolve()),'evidence_root':str(evidence.resolve())}))
    with pytest.raises(AssertionError):launcher().owned(runtime,evidence)
