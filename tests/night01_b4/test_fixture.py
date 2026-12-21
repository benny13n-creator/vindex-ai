"""Synthetic transport contracts for content-free fixture failure evidence."""
import json
from pathlib import Path
from uuid import uuid4
import httpx,pytest
from scripts.night01_b4 import fixture
from scripts.night01_b4.runner import fixture_diagnostic,EXPORT
SECRET='SYNTHETIC_BODY_AND_CREDENTIAL_CANARY_NEVER_EXPORT'


def mock_client(callback):return httpx.Client(base_url='http://api-gw:8000',transport=httpx.MockTransport(callback),headers={'Authorization':'Bearer '+SECRET},trust_env=False)


def success(request):
    return httpx.Response(201,json={'id':str(uuid4())} if request.url.path=='/auth/v1/admin/users' else [{'id':str(uuid4())}])


@pytest.mark.parametrize('failed_stage',range(8))
def test_every_http_failure_has_exact_stage_status_and_no_sensitive_body(tmp_path,failed_stage):
    calls=[]
    def send(request):
        index=len(calls);calls.append(request.url.path)
        if index==failed_stage:return httpx.Response(404,json={'code':'PGRST205','message':SECRET,'token':SECRET})
        return success(request)
    with mock_client(send) as client:
        with pytest.raises(fixture.FixtureFailure,match='^B4_FIXTURE_FAILED$'):fixture.seed(tmp_path,client)
    d=json.loads((tmp_path/'b4-fixture-result.json').read_text())
    assert d=={'ok':False,'stage':fixture.STAGES[failed_stage],'status':404,'code':'PGRST205','completed':list(fixture.STAGES[:failed_stage])}
    assert len(calls)==failed_stage+1 and not (tmp_path/'b4-private.json').exists()
    assert SECRET not in json.dumps(d)
    assert fixture_diagnostic(tmp_path,1)=={**d,'exit':1}


@pytest.mark.parametrize('kind,expected',[('timeout','TIMEOUT'),('connect','CONNECT_ERROR'),('http','TRANSPORT_ERROR'),('bad_json','INVALID_JSON'),('bad_id','INVALID_REPLY'),('unknown_code','HTTP_FAILURE')])
def test_transport_and_unparseable_reply_remain_safe(tmp_path,kind,expected):
    def send(request):
        if kind=='timeout':raise httpx.ReadTimeout(SECRET,request=request)
        if kind=='connect':raise httpx.ConnectError(SECRET,request=request)
        if kind=='http':raise httpx.RemoteProtocolError(SECRET,request=request)
        if kind=='bad_json':return httpx.Response(201,content=SECRET)
        if kind=='bad_id':return httpx.Response(201,json={'id':SECRET})
        return httpx.Response(503,json={'code':SECRET,'message':SECRET})
    with mock_client(send) as client:
        with pytest.raises(fixture.FixtureFailure) as e:fixture.seed(tmp_path,client)
    d=json.loads((tmp_path/'b4-fixture-result.json').read_text())
    assert d['ok'] is False and d['stage']=='AUTH_OWNER' and d['code']==expected and d['completed']==[]
    assert SECRET not in json.dumps(d) and SECRET not in str(e.value)


def test_positive_fixture_is_not_a_prebuilt_business_result(tmp_path):
    calls=[]
    def send(r):calls.append(r.url.path);return success(r)
    with mock_client(send) as client:fixture.seed(tmp_path,client)
    d=fixture_diagnostic(tmp_path,0)
    assert d['ok'] is True and d['completed']==list(fixture.STAGES) and len(calls)==8
    private=json.loads((tmp_path/'b4-private.json').read_text())
    assert len(private['actors'])==2 and private['actors'][0]['id']!=private['actors'][1]['id']
    assert all(p in ['/auth/v1/admin/users','/rest/v1/profiles','/rest/v1/user_roles','/rest/v1/predmeti'] for p in calls)
    assert 'b4-fixture-result.json' in EXPORT and SECRET not in json.dumps(d)


@pytest.mark.parametrize('change',['extra_key','wrong_stage','wrong_code','wrong_status','wrong_order','missing_key','false_success','contradictory_status','oversized'])
def test_collector_rejects_untrusted_or_false_green_diagnostic(tmp_path,change):
    d={'ok':False,'stage':'ROLE_OWNER','status':404,'code':'PGRST205','completed':list(fixture.STAGES[:2])}
    if change=='extra_key':d['private']=SECRET
    elif change=='wrong_stage':d['stage']=SECRET
    elif change=='wrong_code':d['code']=SECRET
    elif change=='wrong_status':d['status']=True
    elif change=='wrong_order':d['completed']=['ROLE_OWNER']
    elif change=='missing_key':del d['code']
    elif change in ['false_success','contradictory_status']:
        d={'ok':True,'stage':'COMPLETE','status':500 if change=='contradictory_status' else 201,'code':'OK','completed':list(fixture.STAGES)}
    p=tmp_path/'b4-fixture-result.json';p.write_text(SECRET*1000 if change=='oversized' else json.dumps(d))
    result=fixture_diagnostic(tmp_path,1 if change=='false_success' else 0)
    assert result['ok'] is False and result['code']=='DIAGNOSTIC_INVALID' and SECRET not in json.dumps(result)


def test_no_child_diagnostic_does_not_invent_an_endpoint(tmp_path):
    assert fixture_diagnostic(tmp_path,7)=={'ok':False,'stage':'BOOTSTRAP','status':None,'code':'PROCESS_EXIT','completed':[],'exit':7}


def test_host_diagnostic_needs_only_stdlib(tmp_path):
    import subprocess,sys
    result=subprocess.run([sys.executable,'-S','-c',
        "from scripts.night01_b4.runner import fixture_diagnostic; from pathlib import Path; "
        "import sys; d=fixture_diagnostic(Path(sys.argv[1]),7); "
        "assert d['code']=='PROCESS_EXIT' and d['exit']==7; "
        "assert 'httpx' not in sys.modules; print('HOST_STDLIB_PASS')",str(tmp_path)],
        capture_output=True,text=True,timeout=15)
    assert result.returncode==0,result.stderr
    assert result.stdout.strip()=='HOST_STDLIB_PASS'
