"""Real, private Git objects + synthetic PR event; no Docker/DB/network execution."""
import copy
import importlib
import json
import os
import subprocess
from pathlib import Path
import pytest
from tests.test_s09_ci_source import REPO,BRANCH


class ManifestReached(Exception):
    pass


@pytest.fixture
def checkout(monkeypatch,tmp_path):
    work=tmp_path/'git-fixture';work.mkdir()
    env={k:os.environ[k] for k in ('PATH','SYSTEMROOT','WINDIR','COMSPEC','PATHEXT') if k in os.environ}
    env.update(GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL=os.devnull,
        GIT_AUTHOR_NAME='Synthetic CI',GIT_AUTHOR_EMAIL='ci@example.invalid',
        GIT_COMMITTER_NAME='Synthetic CI',GIT_COMMITTER_EMAIL='ci@example.invalid',
        GIT_AUTHOR_DATE='2026-12-10T00:00:00Z',GIT_COMMITTER_DATE='2026-12-10T00:00:00Z')
    def git(*args,data=None):
        result=subprocess.run(['git','-c','safe.directory='+str(work),'-C',str(work),*args],
            input=data.encode('utf-8') if data is not None else None,
            capture_output=True,env=env,timeout=10,check=True)
        return result.stdout.decode('utf-8').strip()
    git('init','--quiet')
    def tree(text):
        blob=git('hash-object','-w','--stdin',data=text)
        return git('mktree',data='100644 blob '+blob+'\tsynthetic.txt\n')
    base_tree=tree('SYNTHETIC BASE\n');head_tree=tree('SYNTHETIC CANDIDATE\n')
    base=git('commit-tree',base_tree,data='base\n')
    head=git('commit-tree',head_tree,'-p',base,data='candidate\n')
    merge=git('commit-tree',head_tree,'-p',base,'-p',head,data='synthetic PR merge\n')
    git('checkout','--quiet','--detach',merge)
    event={'number':17,'repository':{'full_name':REPO},'pull_request':{'number':17,
        'head':{'repo':{'full_name':REPO},'ref':BRANCH,'sha':head},
        'base':{'repo':{'full_name':REPO},'ref':'main','sha':base}}}
    path=tmp_path/'synthetic-event.json';path.write_text(json.dumps(event),encoding='utf-8')
    for key,value in {'RUNNER_TEMP':str(tmp_path/'owned'),'GITHUB_ACTIONS':'true',
        'GITHUB_EVENT_NAME':'pull_request','GITHUB_REPOSITORY':REPO,'GITHUB_HEAD_REF':BRANCH,
        'GITHUB_BASE_REF':'main','GITHUB_EVENT_PATH':str(path),'GITHUB_REF':'refs/pull/17/merge',
        'GITHUB_SHA':merge,'R13_HEAD_SHA':head,'R13_BASE_SHA':base,'R13_S09_ARCHIVE':'A'}.items():monkeypatch.setenv(key,value)
    for key in ('R13_S03','R13_S04','R13_S05','R13_S06','R13_S08','R13_S09'):
        monkeypatch.delenv(key,raising=False)
    runner=importlib.import_module('scripts.beni_office_lab.service_runner')
    monkeypatch.setattr(runner,'ROOT',work)
    results=tmp_path/'evidence';results.mkdir();monkeypatch.setattr(runner.lab,'RESULTS',results)
    calls=[]
    def preflight():
        calls.append('preflight')
        runner.lab.save('source.json',{'execution_sha':merge,'tree':head_tree,'python':'synthetic-3.11',
            'source_lock':{'kept':True},'dependency_projection':{'kept':True}})
    def stopped():
        calls.append('download');raise ManifestReached('NO_LAB_EXECUTED')
    def forbidden(*a,**kw):raise AssertionError('LAB_OR_PROVIDER_OPERATION_NOT_ALLOWED')
    monkeypatch.setattr(runner.lab,'preflight',preflight);monkeypatch.setattr(runner.lab,'download',stopped)
    monkeypatch.setattr(runner,'baseline_statements',lambda:[])
    for method in ('run','compose','prepare','sql'):monkeypatch.setattr(runner.lab,method,forbidden)
    return {'runner':runner,'event':event,'path':path,'work':work,'git':git,'base':base,
        'head':head,'merge':merge,'tree':head_tree,'calls':calls,'results':results}


@pytest.mark.parametrize('shallow',[False,True],ids=['complete-objects','shallow-merge-header'])
def test_real_merge_checkout_and_final_manifest_preserve_actual_tree(checkout,shallow):
    state=checkout
    if shallow:(state['work']/'.git/shallow').write_text(state['merge']+'\n',encoding='ascii')
    with pytest.raises(ManifestReached):state['runner'].run()
    result=json.loads((state['results']/'source.json').read_text())
    assert result['checkout_sha']==result['execution_sha']==state['merge']
    assert result['tree']==state['tree']
    assert result['head_sha']==state['head'] and result['base_sha']==state['base']
    assert result['merge_parents']==[state['base'],state['head']]
    assert result['checkout_ref']=='refs/pull/17/merge' and result['checkout_verified'] is True
    assert result['head_repository']==REPO and result['head_ref']==BRANCH
    assert result['source_lock']=={'kept':True} and result['dependency_projection']=={'kept':True}
    assert result['suite']=='S09 actual legacy archive' and state['calls']==['preflight','download']


@pytest.mark.parametrize('damage',[
    'env_execution','env_head','env_base','event_head','event_base','head_not_merge','reversed_parents',
    'third_parent','wrong_ref','missing_ref','missing_head_sha','missing_base_sha','missing_execution',
    'missing_r13_head','missing_r13_base','missing_pr_number','different_pr_number','invalid_oid','not_repository','dirty_worktree',
])
def test_wrong_or_unconfirmed_checkout_stops_before_lab(checkout,monkeypatch,damage):
    s=checkout;event=copy.deepcopy(s['event']);git=s['git']
    if damage=='env_execution':monkeypatch.setenv('GITHUB_SHA',s['head'])
    if damage=='env_head':monkeypatch.setenv('R13_HEAD_SHA',s['base'])
    if damage=='env_base':monkeypatch.setenv('R13_BASE_SHA',s['head'])
    if damage=='event_head':event['pull_request']['head']['sha']=s['base']
    if damage=='event_base':event['pull_request']['base']['sha']=s['head']
    if damage=='head_not_merge':
        git('update-ref','--no-deref','HEAD',s['head']);monkeypatch.setenv('GITHUB_SHA',s['head'])
    if damage in ('reversed_parents','third_parent'):
        parents=[s['head'],s['base']] if damage=='reversed_parents' else [s['base'],s['head'],git('commit-tree',s['tree'],data='third\n')]
        args=[x for parent in parents for x in ('-p',parent)]
        other=git('commit-tree',s['tree'],*args,data='wrong merge shape\n')
        git('update-ref','--no-deref','HEAD',other);monkeypatch.setenv('GITHUB_SHA',other)
    if damage=='wrong_ref':monkeypatch.setenv('GITHUB_REF','refs/pull/18/merge')
    if damage=='missing_ref':monkeypatch.delenv('GITHUB_REF')
    if damage=='missing_head_sha':event['pull_request']['head'].pop('sha')
    if damage=='missing_base_sha':event['pull_request']['base'].pop('sha')
    if damage=='missing_execution':monkeypatch.delenv('GITHUB_SHA')
    if damage=='missing_r13_head':monkeypatch.delenv('R13_HEAD_SHA')
    if damage=='missing_r13_base':monkeypatch.delenv('R13_BASE_SHA')
    if damage=='missing_pr_number':event.pop('number')
    if damage=='different_pr_number':event['pull_request']['number']=18
    if damage=='invalid_oid':event['pull_request']['head']['sha']='HEAD; not-an-oid'
    if damage=='not_repository':monkeypatch.setattr(s['runner'],'ROOT',s['results'])
    if damage=='dirty_worktree':(s['work']/'synthetic.txt').write_text('SYNTHETIC UNCOMMITTED CHANGE\n',encoding='utf-8')
    s['path'].write_text(json.dumps(event),encoding='utf-8')
    with pytest.raises(ValueError,match='S09_CI_CHECKOUT_'):s['runner'].run()
    assert s['calls']==[] and not (s['results']/'source.json').exists()


@pytest.mark.parametrize('field',['tree','execution_sha'])
def test_preflight_identity_drift_cannot_be_overwritten_as_success(checkout,monkeypatch,field):
    state=checkout;runner=state['runner']
    def drifted_preflight():
        state['calls'].append('preflight')
        initial={'tree':state['tree'],'execution_sha':state['merge']}
        initial[field]='0'*40
        runner.lab.save('source.json',initial)
    monkeypatch.setattr(runner.lab,'preflight',drifted_preflight)
    with pytest.raises(ValueError,match='S09_CI_CHECKOUT_PREFLIGHT_DRIFT'):runner.run()
    assert state['calls']==['preflight']
    assert json.loads((state['results']/'source.json').read_text())[field]=='0'*40
