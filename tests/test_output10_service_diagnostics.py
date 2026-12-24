"""LAB instrumentation contracts; these doubles are not service acceptance."""
import copy
from types import SimpleNamespace

import pytest

from scripts.output10_lab import service_access as access
from scripts.output10_lab import service_diagnostics as d


@pytest.mark.asyncio
async def test_unrelated_503_cannot_pass_disabled_control(tmp_path):
    state = {'invoices': 0, 'linked_entries': 0, 'approvals': 0,
             'a_drafts': [], 'intake_jobs': [], 'intake_documents': []}
    statuses = iter([403, 403, 404, 403, 403, 503])

    async def control(action):
        return {'state': copy.deepcopy(state), 'entitlement': {'verified': True}}

    async def login(actor):
        return {'access_token': 'SYNTHETIC_NOT_A_CREDENTIAL'}

    async def post(*args, **kwargs):
        status = next(statuses)

        async def payload():
            return {'detail': 'Interna greska servera.'}

        return SimpleNamespace(status=status, json=payload, headers={
            'x-output10-cause': 'MODEL_CALL_FAILED',
            'x-output10-diagnostic': 'a' * 32})

    page = SimpleNamespace(request=SimpleNamespace(post=post))
    cfg = {'actors': [{}, {}, {}], 'expected': {'matter_a': 'A', 'matter_y': 'Y'}}
    with pytest.raises(ValueError, match='DISABLED_REASON_NOT_PROVEN'):
        await access.negative_browser(page, login, control, cfg, 'http://local.invalid', tmp_path)


@pytest.fixture
def lab(tmp_path, monkeypatch):
    import json
    monkeypatch.setenv('R13_OUTPUT10_ACCEPTANCE', '1')
    monkeypatch.setenv('SUPABASE_URL', 'http://api-gw:8000')
    # A config double for instrumentation unit tests, NOT a GoTrue login proof.
    (tmp_path/'output10-private.json').write_text(json.dumps({'auth':'REAL_GOTRUE'}))
    return tmp_path


@pytest.mark.parametrize('code', sorted(set(c for p in d.SITES.values() for c in p.values())))
@pytest.mark.asyncio
async def test_actual_raise_site_identifies_cause_behind_unchanged_redaction(lab, code):
    import ast,json
    import httpx
    from fastapi import FastAPI, HTTPException
    from starlette.exceptions import HTTPException as StarletteHTTPException
    from starlette.responses import JSONResponse
    mapping=d.sites()
    file,first,_=next(k for k,v in mapping.items() if v==code)
    module=ast.parse(__import__('pathlib').Path(file).read_text(encoding='utf-8'))
    node=next(n for n in ast.walk(module) if isinstance(n,ast.Raise) and n.lineno==first)
    # The real source Raise AST/line is the classifier oracle. The rest of this
    # ASGI endpoint is a unit double, never a real agents/DB/model acceptance.
    function=ast.FunctionDef(name='raise_original',args=ast.arguments(posonlyargs=[],args=[],kwonlyargs=[],kw_defaults=[],defaults=[]),
        body=[node],decorator_list=[],lineno=first,end_lineno=node.end_lineno,col_offset=0,end_col_offset=node.end_col_offset)
    compiled=compile(ast.fix_missing_locations(ast.Module(body=[function],type_ignores=[])),file,'exec')
    namespace={'HTTPException':HTTPException,'http_status':SimpleNamespace(HTTP_503_SERVICE_UNAVAILABLE=503),
        'dep_policy':{'naziv':'DO_NOT_LOG_CONTENT'},'dep_key':'DO_NOT_LOG_CONTENT','exc':ValueError('DO_NOT_LOG_CONTENT'),
        'stage_exc':ValueError('DO_NOT_LOG_CONTENT')}
    exec(compiled,namespace)
    app=FastAPI();handler_calls=[]
    async def original_handler(request,exc):
        handler_calls.append(exc)
        return JSONResponse({'detail':'UNCHANGED_PRODUCT_REDACTION'},status_code=exc.status_code)
    app.add_exception_handler(StarletteHTTPException,original_handler)
    @app.post('/api/agents/run')
    async def endpoint():namespace['raise_original']()
    undo=d.install(app,lab,[])
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://local.invalid') as client:
            response=await client.post('/api/agents/run')
        assert response.status_code==503
        assert response.json()=={'detail':'UNCHANGED_PRODUCT_REDACTION'}
        assert len(handler_calls)==1 and isinstance(handler_calls[0],HTTPException)
        assert response.headers[d.CAUSE_HEADER]==code
        receipt=json.loads((lab/'output10-agent-diagnostics.jsonl').read_text())
        assert receipt['cause']==code and receipt['request_id']==response.headers[d.ID_HEADER]
        assert 'DO_NOT_LOG_CONTENT' not in json.dumps(receipt)
        assert set(receipt)=={'request_id','http','cause','events'}
    finally:undo()
    assert app.exception_handlers[StarletteHTTPException] is original_handler
    assert not app.dependency_overrides and not app.user_middleware


@pytest.mark.asyncio
async def test_real_permission_disabled_raise_uses_original_dependency(lab, monkeypatch):
    from shared import permissions
    from fastapi import HTTPException
    async def disabled(feature):return {'aktivno':False}
    monkeypatch.setattr(permissions,'get_policy',disabled)
    dependency=permissions.PermissionService.require('multi_agent')
    with pytest.raises(HTTPException) as failure:
        await dependency({'user_id':'synthetic','email':'synthetic@example.invalid'})
    assert failure.value.status_code==503
    assert d.cause(failure.value,d.sites(),[])=='AUTH_FEATURE_DISABLED'


@pytest.mark.asyncio
async def test_stage_witness_propagates_to_thread_and_isolates_concurrent_requests():
    import asyncio
    async def one(fail):
        state={'events':[],'source_reads':0}
        token=d.CURRENT.set(state)
        def model():
            if fail:raise AssertionError('OUTPUT10_MODEL_SOURCE_CONTEXT_MISSING')
            return object()
        wrapped=d.wrap(model,'MODEL')
        try:
            if fail:
                with pytest.raises(AssertionError,match='MODEL_SOURCE_CONTEXT_MISSING'):
                    await asyncio.to_thread(wrapped)
            else:assert await asyncio.to_thread(wrapped) is not None
            return state['events']
        finally:d.CURRENT.reset(token)
    failed,passed=await asyncio.gather(one(True),one(False))
    assert failed==[{'stage':'MODEL','result':x} for x in ('ENTER','ERROR','CONTEXT_MISSING')]
    assert passed==[{'stage':'MODEL','result':x} for x in ('ENTER','OK')]
    assert d.CURRENT.get() is None


@pytest.mark.asyncio
async def test_context_recheck_stage_and_exact_exception_identity():
    failure=RuntimeError('NEVER_LOG_THIS')
    calls=[]
    async def context(value):
        calls.append(value)
        if value==2:raise failure
        return value
    state={'events':[],'source_reads':0};token=d.CURRENT.set(state)
    try:
        wrapped=d.wrap(context,'SOURCE')
        assert await wrapped(1)==1
        with pytest.raises(RuntimeError) as got:await wrapped(2)
        assert got.value is failure and calls==[1,2]
        assert state['events']==[{'stage':stage,'result':result} for stage,result in
            [('SOURCE_INITIAL','ENTER'),('SOURCE_INITIAL','OK'),('SOURCE_RECHECK','ENTER'),('SOURCE_RECHECK','ERROR')]]
        assert 'NEVER_LOG_THIS' not in str(state)
    finally:d.CURRENT.reset(token)


def test_unknown_503_cannot_acquire_known_cause():
    from fastapi import HTTPException
    try:raise HTTPException(503,'Ova funkcija je privremeno onemogućena. Pokušajte kasnije.')
    except HTTPException as exc:assert d.cause(exc,d.sites(),[])=='UNKNOWN'


@pytest.mark.parametrize('fault',['cause','stage','result','id','size'])
def test_nonallowlisted_receipt_is_refused(tmp_path,fault):
    row={'request_id':'a'*32,'cause':'MODEL_CALL_FAILED','events':[{'stage':'MODEL','result':'ERROR'}]}
    if fault=='cause':row['cause']='PRIVATE_TEXT'
    elif fault=='stage':row['events'][0]['stage']='PRIVATE_TEXT'
    elif fault=='result':row['events'][0]['result']='PRIVATE_TEXT'
    elif fault=='id':row['request_id']='PRIVATE_TEXT'
    else:row['events']*=81
    with pytest.raises(ValueError,match='RECEIPT_REFUSED'):d.write_receipt(tmp_path/'receipt',row,503)
    assert not (tmp_path/'receipt').exists()


@pytest.mark.parametrize('fault',['disabled','origin','auth','override','already_serving'])
def test_install_refuses_unqualified_lab_before_patching(lab,monkeypatch,fault):
    import json
    from fastapi import FastAPI
    app=FastAPI();target=SimpleNamespace(call=lambda:None);original=target.call
    if fault=='disabled':monkeypatch.setenv('R13_OUTPUT10_ACCEPTANCE','0')
    elif fault=='origin':monkeypatch.setenv('SUPABASE_URL','https://production.invalid')
    elif fault=='auth':(lab/'output10-private.json').write_text(json.dumps({'auth':'FAKE'}))
    elif fault=='override':app.dependency_overrides[original]=original
    else:app.middleware_stack=object()
    with pytest.raises(ValueError):d.install(app,lab,[(target,'call','MODEL')])
    assert target.call is original and not app.user_middleware


def test_original_model_context_assertion_is_still_required():
    import ast
    tree=ast.parse((d.ROOT/'scripts/output10_lab/service_ingress.py').read_text(encoding='utf-8'))
    reply=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='reply')
    first=reply.body[0].value
    assert first.func.id=='need' and first.args[1].value=='OUTPUT10_MODEL_SOURCE_CONTEXT_MISSING'
    assert ast.unparse(first.args[0])=="'P 123/26' in prompt and 'Osnovni sud u Beogradu' in prompt"


def test_draft_observation_records_identity_and_hashes_not_content():
    row={'id':'00000000-0000-4000-8000-000000000001','revision':1,'text':'PRIVATE_TEXT','source_snapshot':{'text':'PRIVATE_SOURCE'}}
    result=d.draft_observation({'a_drafts':[row],'intake_jobs':[{}]})
    assert result['drafts'][0]['id']==row['id'] and result['drafts'][0]['revision']==1
    assert result['job_count']==1 and 'PRIVATE_' not in str(result)


@pytest.mark.asyncio
async def test_metadata_restore_mismatch_is_not_a_restored_pass(tmp_path):
    import json
    states=iter([{'normal':True},{'normal':False}])
    async def control(action):
        if action=='access-state':return {'entitlement':next(states)}
        return {'state':{}}
    async def login(actor):return {}
    async def post(*a,**k):
        async def payload():return {}
        return SimpleNamespace(status=200,json=payload,headers={})
    page=SimpleNamespace(request=SimpleNamespace(post=post))
    cfg={'actors':[{}, {}, {}],'expected':{'matter_a':'A','matter_y':'Y'}}
    with pytest.raises(ValueError,match='ENTITLEMENT_NOT_RESTORED'):
        await access.negative_browser(page,login,control,cfg,'http://local.invalid',tmp_path)
    assert json.loads((tmp_path/'agent-denial.json').read_text())['restored'] is False


def witness_files(folder):
    import json
    out=folder/'output10-evidence';out.mkdir()
    draft={'id':'00000000-0000-4000-8000-000000000001','revision':1}
    request={'request_id':'f'*32,'cause':'COMPLETE','http':200,'attempts':1,
        'before':{'drafts':[]},'after':{'drafts':[draft]}}
    events=[{'stage':s,'result':'OK'} for s in ('POLICY','DEPENDENCIES','PROCESSOR','SOURCE_INITIAL',
        'COMPOSITION','MODEL','SOURCE_RECHECK','STAGING')]
    records=[{**{k:request[k] for k in ('request_id','cause','http')},'events':events}]
    denial={'restored':True,'entitlement_before':{'synthetic':'verified'},'entitlement_after':{'synthetic':'verified'},'cases':[]}
    for index,label in enumerate(('basic_member','foreign_actor','foreign_matter','revoked','expired','disabled')):
        identity={'request_id':str(index)*32,'cause':'AUTH_FEATURE_DISABLED' if label=='disabled' else 'HTTP_REJECTED'}
        status=503 if label=='disabled' else 404 if label=='foreign_matter' else 403
        denial['cases'].append({'case':label,'http':status,'diagnostic':identity,'business_unchanged':True,
            'before_sha256':'a'*64,'after_sha256':'a'*64})
        records.append({**identity,'http':status,'events':[]})
    return request,denial,records


def save_witnesses(folder,request,denial,records):
    import json
    (folder/'output10-evidence/agent-request.json').write_text(json.dumps(request))
    (folder/'output10-evidence/agent-denial.json').write_text(json.dumps(denial))
    (folder/'output10-agent-diagnostics.jsonl').write_text('\n'.join(json.dumps(r) for r in records))


def test_gate_requires_matched_server_browser_and_sql_witnesses(tmp_path):
    request,denial,records=witness_files(tmp_path)
    save_witnesses(tmp_path,request,denial,records)
    result=d.validate_agent_evidence(tmp_path)
    assert result=={'status':'PASS_MATCHED_SERVER_BROWSER_SQL_WITNESSES','requests':7,
        'draft_id':request['after']['drafts'][0]['id'],'revision':1}


@pytest.mark.parametrize('fault',['missing_receipt','duplicate_id','different_status','different_cause','model_not_executed',
    'unknown_db_state','draft_missing','wrong_revision','precreated_draft','retry','not_restored','changed_metadata',
    'missing_denial','business_effect','state_hash','unrelated_503'])
def test_gate_rejects_incomplete_or_disagreeing_evidence(tmp_path,fault):
    request,denial,records=witness_files(tmp_path)
    if fault=='missing_receipt':records.pop()
    elif fault=='duplicate_id':records.append(records[0])
    elif fault=='different_status':records[0]['http']=503
    elif fault=='different_cause':records[0]['cause']='UNKNOWN'
    elif fault=='model_not_executed':records[0]['events']=[e for e in records[0]['events'] if e['stage']!='MODEL']
    elif fault=='unknown_db_state':request['after']='UNKNOWN'
    elif fault=='draft_missing':request['after']['drafts']=[]
    elif fault=='wrong_revision':request['after']['drafts'][0]['revision']=2
    elif fault=='precreated_draft':request['before']['drafts']=[{}]
    elif fault=='retry':request['attempts']=2
    elif fault=='not_restored':denial['restored']=False
    elif fault=='changed_metadata':denial['entitlement_after']={}
    elif fault=='missing_denial':denial['cases'].pop(0)
    elif fault=='business_effect':denial['cases'][0]['business_unchanged']=False
    elif fault=='state_hash':denial['cases'][0]['after_sha256']='b'*64
    else:
        denial['cases'][-1]['diagnostic']['cause']='MODEL_CALL_FAILED'
        records[-1]['cause']='MODEL_CALL_FAILED'
    save_witnesses(tmp_path,request,denial,records)
    with pytest.raises(ValueError):d.validate_agent_evidence(tmp_path)


@pytest.mark.asyncio
async def test_install_preserves_callable_return_and_restores_on_partial_failure(lab):
    from fastapi import FastAPI
    original=lambda:object()
    target=SimpleNamespace(call=original)
    with pytest.raises(AttributeError):d.install(FastAPI(),lab,[(target,'call','MODEL'),(target,'missing','MODEL')])
    assert target.call is original


@pytest.mark.asyncio
async def test_receipt_write_failure_keeps_original_503_and_redaction(lab,monkeypatch):
    import httpx
    from fastapi import FastAPI,HTTPException
    from starlette.exceptions import HTTPException as StarletteHTTPException
    from starlette.responses import JSONResponse
    app=FastAPI()
    async def boundary(request,exc):return JSONResponse({'detail':'ORIGINAL_REDACTION'},status_code=exc.status_code)
    app.add_exception_handler(StarletteHTTPException,boundary)
    @app.post('/api/agents/run')
    async def endpoint():raise HTTPException(503,'NEVER_EXPOSE_PRIVATE_DETAIL')
    def refused(*args):raise OSError('NEVER_EXPOSE_PRIVATE_PATH')
    monkeypatch.setattr(d,'write_receipt',refused)
    undo=d.install(app,lab,[])
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://local.invalid') as client:
            response=await client.post('/api/agents/run')
        assert response.status_code==503 and response.json()=={'detail':'ORIGINAL_REDACTION'}
        assert response.headers[d.CAUSE_HEADER]=='DIAGNOSTIC_UNAVAILABLE'
        assert 'PRIVATE' not in response.text and not (lab/'output10-agent-diagnostics.jsonl').exists()
    finally:undo()


def test_application_targets_are_existing_callables_not_auth_replacements():
    targets=d.application_targets()
    assert {stage for _,_,stage in targets}=={'POLICY','DEPENDENCIES','PROCESSOR','SOURCE','CORRECTIONS','COMPOSITION','MODEL','STAGING'}
    assert all(callable(getattr(module,name)) for module,name,_ in targets)
    assert not any(name in ('get_current_user','_get_supa','get_supabase') for _,name,_ in targets)


def test_model_failure_refinement_requires_both_actual_site_and_exact_double_assertion():
    import ast
    from fastapi import HTTPException
    mapping=d.sites()
    file,line,_=next(k for k,v in mapping.items() if v=='MODEL_CALL_FAILED')
    node=next(n for n in ast.walk(ast.parse(__import__('pathlib').Path(file).read_text(encoding='utf-8')))
        if isinstance(n,ast.Raise) and n.lineno==line)
    namespace={'HTTPException':HTTPException}
    try:exec(compile(ast.Module(body=[node],type_ignores=[]),file,'exec'),namespace)
    except HTTPException as exc:
        assert d.cause(exc,mapping,[])=='MODEL_CALL_FAILED'
        assert d.cause(exc,mapping,[{'stage':'MODEL','result':'CONTEXT_MISSING'}])=='MODEL_SOURCE_CONTEXT_MISSING'
