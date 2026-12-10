"""Actual runner admission with synthetic PR metadata; no LAB or external calls."""
import copy
import importlib
import json
import pytest

REPO='benny13n-creator/vindex-ai'
BRANCH='codex/beni-s09-s10-review-local-20261210'
OLD='codex/beni-s09-archive-closure-20261207'


class LabReached(Exception):
    pass


@pytest.fixture
def admission(monkeypatch,tmp_path):
    monkeypatch.setenv('RUNNER_TEMP',str(tmp_path/'owned'))
    runner=importlib.import_module('scripts.beni_office_lab.service_runner')
    # This file tests source admission independently of the separately tested Git gate.
    from scripts.beni_office_lab import ci_identity
    monkeypatch.setattr(ci_identity,'s09_checkout',lambda *a,**kw:None)
    calls=[]
    def reached():
        calls.append('preflight')
        raise LabReached('CONTROLLED_LAB_BOUNDARY_NOT_EXECUTED')
    def forbidden(*a,**kw):
        raise AssertionError('EXTERNAL_OR_LAB_OPERATION_NOT_ALLOWED')
    monkeypatch.setattr(runner.lab,'preflight',reached)
    for method in ('download','run','compose','prepare','sql'):
        monkeypatch.setattr(runner.lab,method,forbidden)
    event={'repository':{'full_name':REPO},'pull_request':{
        'head':{'repo':{'full_name':REPO},'ref':BRANCH},
        'base':{'repo':{'full_name':REPO},'ref':'main'}}}
    env={'GITHUB_ACTIONS':'true','GITHUB_EVENT_NAME':'pull_request','GITHUB_REPOSITORY':REPO,
         'GITHUB_HEAD_REF':BRANCH,'GITHUB_BASE_REF':'main','R13_S09_ARCHIVE':'A'}
    for key,value in env.items():monkeypatch.setenv(key,value)
    for key in ('R13_S03','R13_S04','R13_S05','R13_S06','R13_S08','R13_S09'):
        monkeypatch.delenv(key,raising=False)
    path=tmp_path/'synthetic-event.json'
    path.write_text(json.dumps(event),encoding='utf-8')
    monkeypatch.setenv('GITHUB_EVENT_PATH',str(path))
    return runner,event,path,calls


@pytest.mark.parametrize('branch',[BRANCH,OLD])
def test_allowed_pr_reaches_only_stubbed_lab_boundary(admission,monkeypatch,branch):
    runner,event,path,calls=admission
    event['pull_request']['head']['ref']=branch
    path.write_text(json.dumps(event),encoding='utf-8');monkeypatch.setenv('GITHUB_HEAD_REF',branch)
    with pytest.raises(LabReached):runner.run()
    assert calls==['preflight']


@pytest.mark.parametrize('damage',[
    'destination','payload_destination','base_repo','fork','missing_head_repo','branch','env_branch',
    'base_branch','env_base','event_kind','missing_event','invalid_json','missing_pr','not_actions',
    'missing_env_repo','head_repo_null','payload_not_object',
])
def test_bad_or_missing_source_is_rejected_before_lab(admission,monkeypatch,damage):
    runner,event,path,calls=admission;event=copy.deepcopy(event)
    if damage=='destination':monkeypatch.setenv('GITHUB_REPOSITORY','foreign/repository')
    if damage=='payload_destination':event['repository']['full_name']='foreign/repository'
    if damage=='base_repo':event['pull_request']['base']['repo']['full_name']='foreign/repository'
    if damage=='fork':event['pull_request']['head']['repo']['full_name']='fork/vindex-ai'
    if damage=='missing_head_repo':event['pull_request']['head'].pop('repo')
    if damage=='branch':event['pull_request']['head']['ref']='codex/unapproved'
    if damage=='env_branch':monkeypatch.setenv('GITHUB_HEAD_REF','codex/unapproved')
    if damage=='base_branch':event['pull_request']['base']['ref']='other-base'
    if damage=='env_base':monkeypatch.setenv('GITHUB_BASE_REF','other-base')
    if damage=='event_kind':monkeypatch.setenv('GITHUB_EVENT_NAME','pull_request_target')
    if damage=='missing_event':monkeypatch.delenv('GITHUB_EVENT_PATH')
    if damage=='missing_pr':event.pop('pull_request')
    if damage=='not_actions':monkeypatch.setenv('GITHUB_ACTIONS','false')
    if damage=='missing_env_repo':monkeypatch.delenv('GITHUB_REPOSITORY')
    if damage=='head_repo_null':event['pull_request']['head']['repo']=None
    if damage=='payload_not_object':event=[]
    path.write_text('{' if damage=='invalid_json' else json.dumps(event),encoding='utf-8')
    with pytest.raises(ValueError,match='S09_CI_SOURCE_'):runner.run()
    assert calls==[]
