"""Synthetic Git objects/events, never GitHub dispatch or a fake scan PASS."""
import copy,subprocess
import pytest
from scripts.output10_lab import full_secret_scan as s

@pytest.fixture
def repo(tmp_path):
    root=tmp_path/'repo';root.mkdir()
    def git(*a):
        return subprocess.check_output(['git','-C',str(root),'-c','safe.directory='+str(root),'-c','user.name=LAB','-c','user.email=lab@example.invalid',*a],text=True,stderr=subprocess.DEVNULL).strip()
    git('init','-b','main');(root/'file').write_text('base');git('add','.');git('commit','-m','base');base=git('rev-parse','HEAD')
    git('switch','-c','topic');(root/'topic').write_text('head');git('add','.');git('commit','-m','head');head=git('rev-parse','HEAD')
    git('switch','main');git('merge','--no-ff','topic','-m','synthetic merge');merge=git('rev-parse','HEAD')
    git('update-ref','refs/remotes/pull/135/merge',merge)
    env={'GITHUB_REPOSITORY':s.REPO,'GITHUB_SHA':merge,'GITHUB_REF':'refs/pull/135/merge','GITHUB_EVENT_NAME':'pull_request'}
    event={'number':135,'repository':{'full_name':s.REPO},'pull_request':{'merge_commit_sha':None,
      'head':{'sha':head,'ref':'codex/night01-output10-local-20261221','repo':{'full_name':s.REPO}},
      'base':{'sha':base,'ref':'main','repo':{'full_name':s.REPO}}}}
    return root,env,event,base,head,merge

def test_real_merge_parents_and_full_range_with_null_hint(repo):
    root,env,event,base,head,merge=repo;r=s.admission(root,env,event)
    assert r['base']==base and r['head']==head and r['execution_sha']==merge
    assert r['parents']==[base,head] and r['commits']==[head]

@pytest.mark.parametrize('fault',['destination','source','branch','checkout','ref','parents','missing_object'])
def test_inconsistent_or_missing_git_identity_never_scans(repo,fault):
    root,env,event,base,head,merge=repo;env=copy.deepcopy(env);event=copy.deepcopy(event)
    if fault=='destination':event['repository']['full_name']='foreign/repo'
    elif fault=='source':event['pull_request']['head']['repo']['full_name']='foreign/repo'
    elif fault=='branch':event['pull_request']['head']['ref']='other'
    elif fault=='checkout':env['GITHUB_SHA']=head
    elif fault=='ref':env['GITHUB_REF']='refs/heads/topic'
    elif fault=='parents':event['pull_request']['base']['sha']=head
    elif fault=='missing_object':event['pull_request']['head']['sha']='a'*40
    with pytest.raises((ValueError,subprocess.CalledProcessError)):s.admission(root,env,event)

def test_rejects_non_sha_and_empty_range(repo):
    root,env,event,base,head,merge=repo
    with pytest.raises(ValueError):s.source(root,'--all',head)
    with pytest.raises(ValueError):s.source(root,head,head)

def test_dispatch_preserves_manual_full_history_without_pr_claim(repo):
    root,env,event,base,head,merge=repo;env['GITHUB_EVENT_NAME']='workflow_dispatch'
    r=s.admission(root,env,event)
    assert r['base'] is None and r['head']==merge
    assert set(r['commits'])=={base,head,merge} and 'NOT_PR_ACCEPTANCE' in r['scope']

