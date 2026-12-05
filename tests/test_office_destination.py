"""Server configuration is an exact destination, never a general HTTPS grant."""
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from shared.office_destination import model_destination,CONFIG,OPENAI_DESTINATION
from shared.office_execution import execution
from shared.office_model import call
from shared.ai_provenance import ProcessingDenied
from tests.test_office_policy import policy
from shared.office_mandates import policy_metadata


@pytest.mark.parametrize('target',[
    OPENAI_DESTINATION,'https://unapproved.example.invalid/v1','https://api.openai.com.evil.invalid/v1',
    'https://user@api.openai.com/v1','https://api.openai.com:443/v1','https://api.openai.com/v1?x=1',
    'https://api.openai.com/v1#fragment','https://api.openai.com/v1//','http://localhost:8000/v1',
])
def test_no_cloud_or_alias_permission_by_default(target):
    with pytest.raises(ValueError):model_destination(target,{})


def test_exact_server_opt_in_does_not_enable_other_processors(monkeypatch):
    monkeypatch.setenv(CONFIG,OPENAI_DESTINATION)
    monkeypatch.setenv("VINDEX_BENI_OFFICE_ENABLED","1")
    assert model_destination(OPENAI_DESTINATION+'/')==OPENAI_DESTINATION
    assert policy_metadata(policy('model',OPENAI_DESTINATION))
    for operation in ('embedding','vector_read','vector_write','ocr'):
        with pytest.raises(ValueError):policy_metadata(policy(operation,OPENAI_DESTINATION))
    for target in ('http://127.0.0.1:8000/v1','https://api.openai.com/v1/other','https://unapproved.example.invalid/v1'):
        with pytest.raises(ValueError):model_destination(target)


@pytest.mark.parametrize('config',['https://unapproved.example.invalid/v1','https://api.openai.com/v1/','invalid'])
def test_bad_configuration_never_falls_back_to_loopback(config):
    with pytest.raises(ValueError):model_destination('http://127.0.0.1:8000/v1',{CONFIG:config})


@pytest.mark.asyncio
async def test_cloud_opt_in_still_requires_fresh_source_and_known_model(monkeypatch):
    monkeypatch.setenv(CONFIG,OPENAI_DESTINATION)
    monkeypatch.setenv("VINDEX_BENI_OFFICE_ENABLED","1")
    source=SimpleNamespace(check=Mock(side_effect=RuntimeError('PRIVATE_SOURCE_ERROR')))
    client=SimpleNamespace(base_url=OPENAI_DESTINATION+'/',with_options=Mock())
    with execution(source),pytest.raises(ProcessingDenied,match='MODEL_UNCONFIRMED'):
        await call(client,{'model':'not-approved','messages':[]})
    source.check.assert_not_called()
    with execution(source),pytest.raises(ProcessingDenied,match='DESTINATION_UNCONFIRMED'):
        await call(client,{'model':'gpt-4o-mini','messages':[{'role':'system','content':'synthetic system'},{'role':'user','content':'SYNTHETIC'}],'max_tokens':100})
    client.with_options.assert_not_called()


def cloud_source():
    from uuid import uuid4
    from shared.office_source import OfficeSource
    from shared.office_instance import OfficeInstance
    ids=[str(uuid4()) for _ in range(5)]
    def rpc(name,args):
        assert name=='beni_office_operation'
        return SimpleNamespace(execute=lambda:SimpleNamespace(data={'id':ids[0],'instance_id':ids[1],
            'mandate_id':ids[2],'revision':1,'actor_id':ids[3]}))
    instance=OfficeInstance(ids[1],ids[4],'worker',SimpleNamespace(rpc=rpc))
    return OfficeSource(instance,ids[0],ids[2],1,lease_revision=1),ids[3]


def test_p_local_policy_is_not_broadened_by_office_configuration(monkeypatch):
    from shared.ai_provenance import ProcessingPolicy,processing_context,scoped_request_context,bind_processing_scope,require_processor
    monkeypatch.setenv(CONFIG,OPENAI_DESTINATION)
    monkeypatch.setenv("VINDEX_BENI_OFFICE_ENABLED","1")
    source,actor=cloud_source()
    with execution(source),scoped_request_context(user_id=actor),processing_context(ProcessingPolicy(
            actor,source.instance.office_id,'intake:'+source.source_id,frozenset({('model',OPENAI_DESTINATION)}),lambda:True)):
        bind_processing_scope(actor,source.instance.office_id,'intake:'+source.source_id)
        with pytest.raises(ProcessingDenied,match='PROCESSOR_NOT_APPROVED'):require_processor('model',OPENAI_DESTINATION)


def test_office_cloud_policy_is_bound_to_current_real_source_type(monkeypatch):
    from shared.office_cloud_policy import OfficeCloudPolicy
    from shared.ai_provenance import processing_context,scoped_request_context,bind_processing_scope,require_processor
    monkeypatch.setenv(CONFIG,OPENAI_DESTINATION)
    monkeypatch.setenv("VINDEX_BENI_OFFICE_ENABLED","1")
    source,actor=cloud_source();scope='intake:'+source.source_id
    policy=OfficeCloudPolicy(actor,source.instance.office_id,scope,frozenset({('model',OPENAI_DESTINATION)}),lambda:True,revision='1')
    with pytest.raises(ProcessingDenied):
        with processing_context(policy):pass
    with execution(source),scoped_request_context(user_id=actor),processing_context(policy):
        bind_processing_scope(actor,source.instance.office_id,scope)
        require_processor('model',OPENAI_DESTINATION)
        for op in ('embedding','vector','audit','ocr'):
            with pytest.raises(ProcessingDenied):require_processor(op,OPENAI_DESTINATION)
        monkeypatch.delenv(CONFIG)
        with pytest.raises(ProcessingDenied):require_processor('model',OPENAI_DESTINATION)


@pytest.mark.asyncio
@pytest.mark.parametrize('status,outcome',[(200,'KNOWN'),(302,'REJECTED'),(429,'REJECTED'),(503,'UNKNOWN')])
async def test_cloud_endpoint_sdk_transport_with_explicit_policy_db_doubles(monkeypatch,status,outcome):
    # MockTransport never resolves or contacts OpenAI. Real policy/source
    # classes and SDK request/redirect/retry behavior are exercised here.
    import httpx,json
    import shared.ai_client as ai
    from openai import AsyncOpenAI
    from shared.ai_provenance import scoped_request_context
    monkeypatch.setenv(CONFIG,OPENAI_DESTINATION)
    monkeypatch.setenv("VINDEX_BENI_OFFICE_ENABLED","1")
    source,actor=cloud_source();seen=[];settled=[]
    async def receive(request):
        seen.append(request)
        assert str(request.url)==OPENAI_DESTINATION+'/chat/completions'
        assert json.loads(request.content)['model']=='gpt-4o-mini'
        if status!=200:return httpx.Response(status,headers={'Location':'https://unapproved.example.invalid/'},json={'error':{'message':'synthetic failure'}})
        return httpx.Response(200,json={'id':'synthetic','object':'chat.completion','created':1,'model':'gpt-4o-mini',
            'choices':[{'index':0,'message':{'role':'assistant','content':'{}'},'finish_reason':'stop'}]})
    original=httpx.AsyncClient
    class LocalOnlyClient(original):
        def __init__(self,**kwargs):super().__init__(transport=httpx.MockTransport(receive),**kwargs)
    monkeypatch.setattr(httpx,'AsyncClient',LocalOnlyClient)
    # This transport unit is not a second governance/auth/DB proof; those
    # boundaries have separate real service/lifecycle qualification.
    monkeypatch.setattr(ai,'_patch_prompt_guard',lambda:None)
    monkeypatch.setattr(ai,'governance_status',lambda:{'active':True})
    class Attempt:
        def __init__(self,*args):pass
        def reserve(self):settled.append('IN_FLIGHT')
        def settle(self,value):settled.append(value)
    monkeypatch.setattr('shared.office_attempt.OfficeAttempt',Attempt)
    client=AsyncOpenAI(api_key='synthetic-no-provider-credential',base_url=OPENAI_DESTINATION,http_client=LocalOnlyClient())
    try:
        with execution(source),scoped_request_context(user_id=actor):
            if status==200:await call(client,{'model':'gpt-4o-mini','messages':[{'role':'system','content':'synthetic system'},{'role':'user','content':'SYNTHETIC'}],'max_tokens':100})
            else:
                with pytest.raises(ProcessingDenied):await call(client,{'model':'gpt-4o-mini','messages':[{'role':'system','content':'synthetic system'},{'role':'user','content':'SYNTHETIC'}],'max_tokens':100})
    finally:await client.close()
    assert len(seen)==1 and settled==['IN_FLIGHT',outcome]


@pytest.mark.parametrize('change',['size','output','role','image','extra','tools','schema'])
def test_cloud_budget_is_bounded_before_attempt_or_transport(change):
    from shared.office_destination import cloud_request
    args={'model':'gpt-4o-mini','max_tokens':100,'messages':[{'role':'system','content':'synthetic'},{'role':'user','content':'SYNTHETIC'}]}
    assert cloud_request(args)>0
    if change=='size':args['messages'][1]['content']='x'*8192
    if change=='output':args['max_tokens']=401
    if change=='role':args['messages'][1]['role']='tool'
    if change=='image':args['messages'][1]['content']=[{'type':'image_url','image_url':{'url':'https://unapproved.example.invalid/'}}]
    if change=='extra':args['messages'][1]['name']='unapproved'
    if change=='tools':args['tools']=[{'type':'function','function':{'name':'unapproved'}}]
    if change=='schema':args['response_format']={'type':'json_schema','json_schema':{'name':'unapproved'}}
    with pytest.raises(ValueError):cloud_request(args)
