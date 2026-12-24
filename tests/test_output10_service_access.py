"""Fixture/diagnostic contracts only; no claim of Auth or service acceptance."""
import copy
import pytest
from scripts.output10_lab import service_access as a

POLICY={'feature_key':'multi_agent','minimum_plan':'professional','aktivno':True,'status':'ACTIVE','addon':None}
@pytest.mark.parametrize('actor,plan',[('owner','professional'),('foreign','basic'),('reader','basic')])
def test_only_designated_actor_receives_minimum_existing_plan(actor,plan):
    value=a.profile(actor,'synthetic-id','synthetic@example.invalid')
    assert value=={'id':'synthetic-id','email':'synthetic@example.invalid','subscription_type':plan}
    assert 'founder' not in str(value) and 'enterprise' not in str(value)

def test_unknown_actor_never_receives_entitlement():
    with pytest.raises(ValueError,match='ACTOR_REFUSED'):a.profile('unlisted','x','x')

@pytest.mark.parametrize('key,value',[('feature_key','other'),('minimum_plan','enterprise'),('addon','other'),
    ('aktivno',False),('status','INTERNAL'),('feature_type','ROLLOUT')])
def test_policy_drift_requires_review_before_fixture_use(key,value):
    row={**POLICY,key:value}
    with pytest.raises(ValueError):a.policy_evidence(row)

def test_canonical_policy_and_nonsecret_fields_preserved():
    row={**POLICY,'secret_unknown':'never copy'}
    assert a.policy_evidence(row)['minimum_plan']=='professional'
    assert 'secret_unknown' not in a.policy_evidence(row)

@pytest.mark.parametrize('enabled,url',[('0','http://api-gw:8000'),('1','https://production.invalid')])
def test_mutation_requires_exact_lab_before_read_or_request(monkeypatch,tmp_path,enabled,url):
    monkeypatch.setenv('R13_OUTPUT10_ACCEPTANCE',enabled);monkeypatch.setenv('SUPABASE_URL',url)
    with pytest.raises(ValueError,match='LAB_REQUIRED'):a.mutate('access-restore',tmp_path)

def test_unknown_action_rejected_before_private_config(monkeypatch,tmp_path):
    monkeypatch.setenv('R13_OUTPUT10_ACCEPTANCE','1');monkeypatch.setenv('SUPABASE_URL','http://api-gw:8000')
    with pytest.raises(ValueError,match='ACTION_REFUSED'):a.mutate('anything',tmp_path)

class Response:
    status=403
    headers={'x-output10-cause':'AUTH_FEATURE_DISABLED','x-output10-diagnostic':'a'*32}
    async def json(self):return {'detail':'Ova funkcija zahteva Professional tarifu.'}

@pytest.mark.asyncio
async def test_denial_controls_restore_and_never_accept_200(tmp_path):
    from types import SimpleNamespace
    actions=[];state={'invoices':0,'linked_entries':0,'approvals':0,'a_drafts':[],'intake_jobs':[],'intake_documents':[]}
    async def control(action):actions.append(action);return {'state':copy.deepcopy(state),'entitlement':{'synthetic':'fixed'}}
    async def login(actor):return {'access_token':'synthetic'}
    async def post(*args,**kwargs):
        response=Response();response.status=200;return response
    page=SimpleNamespace(request=SimpleNamespace(post=post))
    cfg={'actors':[{}, {}, {}],'expected':{'matter_a':'A','matter_y':'Y'}}
    with pytest.raises(ValueError,match='AGENT_DENIAL'):
        await a.negative_browser(page,login,control,cfg,'http://local.invalid',tmp_path)
    assert actions[-3:]==['access-enable','access-restore','access-state']
    assert (tmp_path/'agent-denial.json').is_file()

@pytest.mark.asyncio
@pytest.mark.parametrize('business_change',[False,True])
async def test_all_denials_run_without_business_effect_and_restore(tmp_path,business_change):
    from types import SimpleNamespace
    actions=[];calls=[];statuses=iter([403,403,404,403,403,503]);snapshots=0
    async def control(action):
        nonlocal snapshots
        actions.append(action)
        state={'invoices':0,'linked_entries':0,'approvals':0,'a_drafts':[],'intake_jobs':[],'intake_documents':[]}
        if action=='snapshot':
            snapshots+=1
            if snapshots==2 and business_change:state['a_drafts']=['unexpected']
        return {'state':state,'entitlement':{'synthetic':'fixed'}}
    async def login(actor):return {'access_token':'synthetic'}
    async def post(url,**kwargs):
        calls.append(url);r=Response();r.status=next(statuses);return r
    page=SimpleNamespace(request=SimpleNamespace(post=post))
    cfg={'actors':[{}, {}, {}],'expected':{'matter_a':'A','matter_y':'Y'}}
    if business_change:
        with pytest.raises(ValueError,match='BUSINESS_EFFECT'):
            await a.negative_browser(page,login,control,cfg,'http://local.invalid',tmp_path)
    else:assert (await a.negative_browser(page,login,control,cfg,'http://local.invalid',tmp_path))['access_token']=='synthetic'
    assert len(calls)==(1 if business_change else 6)
    assert [x for x in actions if x.startswith('access-')][-3:]==['access-enable','access-restore','access-state']
