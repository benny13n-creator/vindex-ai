"""Bounded paired synthetic evaluation through actual app; never N12 or human quality."""
import hashlib,json,os,re,time,threading
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import pytest
from tests.test_sprint08_office_profile import s08,lab,solo,proposed,confirm,new_task,run_task,unformat,A,B,PURPOSES

def assessment(base,styled):
    if unformat(styled)!=base:return 'FAIL_FACTUAL_OR_CONTENT_DELTA'
    if styled==base:return 'ADVERSE_NO_RECOGNIZABLE_STYLE_CHANGE'
    return 'PASS_SYNTHETIC_STRUCTURE_WITH_CONTENT_PARITY'

def source_hashes():
    files=['routers/corrections.py','shared/office_style_profile.py','routers/office_style.py','routers/multi_agent.py','routers/drafting.py','shared/expert_review.py','shared/court_notice.py','tests/test_sprint08_office_profile.py','tests/test_sprint08_paired.py']
    return {f:hashlib.sha256(Path(f).read_bytes()).hexdigest() for f in files}

def save_pair(row,state,body,base,styled):
    root=Path(os.environ.get('VX_TEST_ARTIFACTS','artifacts/sprint08'));run=os.environ['VX_S08_RUN_ID'];folder=root/('paired-'+run);folder.mkdir(exist_ok=True)
    purpose=body['namena'];inputs=[]
    for i,(name,raw) in enumerate(state[1].s08_inputs[body['predmet_id']]):
        path=folder/(purpose+'-synthetic-input-'+str(i)+'.pdf');path.write_bytes(raw);inputs.append({'path':path.as_posix(),'sha256':hashlib.sha256(raw).hexdigest(),'synthetic':True})
    for mode,data in [('base',base),('office',styled)]:
        path=folder/(purpose+'-'+mode+'.txt');path.write_text(data['tekst'],encoding='utf-8');row[mode+'_output']={'path':path.as_posix(),'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
    row['inputs']=inputs
    index=root/'08.7-paired.json'
    report=json.loads(index.read_text(encoding='utf-8')) if index.exists() else {}
    if report.get('run_id')!=run:report={'run_id':run,'code_sha':os.environ['VX_S08_CODE_SHA'],'source_hashes':source_hashes(),'synthetic':True,'human_quality':'UNREVIEWED','model_quality':'UNVERIFIED','pilot_time_saving':'NOT_MEASURED','real_provider_calls':0,'pairs':[]}
    report['pairs'].append(row);index.write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8');(folder/'report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')

@pytest.mark.parametrize('purpose',sorted(PURPOSES))
def test_08_7_paired_actual_three_routes_grounded_sources(s08,monkeypatch,purpose,request):
    k,db,*_=s08;p=confirm(k,proposed(s08,monkeypatch,purpose));body=new_task(s08,purpose,tag='held-out-paired')
    start=time.perf_counter();base=run_task(s08,body);base_seconds=time.perf_counter()-start
    start=time.perf_counter();styled=run_task(s08,{**body,'office_profile_id':p['id']});office_seconds=time.perf_counter()-start
    verdict=assessment(base['tekst'],styled['tekst']);assert verdict=='PASS_SYNTHETIC_STRUCTURE_WITH_CONTENT_PARITY'
    before,after=db.s08_prompts[-2:];normalize=lambda x:re.sub(r'_[0-9a-f]{12}(?=>)','_BOUNDARY_NONCE',x)
    assert normalize(before['message'])==normalize(after['message'])
    assert 'NEPROVERENA_PRESUDA' not in after['message']+after['system']
    sources={r['id']:r['tekst_sadrzaj'] for r in db.tabele['predmet_dokumenti'] if r['predmet_id']==body['predmet_id']}
    if purpose=='pregled_nalaza':
        assert base['expert_review']['structured']==styled['expert_review']['structured']
        for c in styled['expert_review']['structured']['tvrdnje']:assert c['citat'] in sources[c['dokument_id']]
    elif purpose=='pregled_sudskog_poziva':
        assert base['court_notice']['structured']==styled['court_notice']['structured']
        for c in styled['court_notice']['structured']['cinjenice']:assert c['citat'] in sources[c['dokument_id']]
        assert styled['court_notice']['rok']['krajnji_datum'] is None and styled['court_notice']['dostava']['status']=='NEPOZNATO / ZA PROVERU'
    else:assert base['client_reply']['izvori_sha256']==styled['client_reply']['izvori_sha256']
    assert styled['office_profile']['version']==p['version'] and k.get('/api/staging/'+styled['id'],headers=B).status_code==404
    assert not db.tabele['rocista'] and db.s07_effects['smtp_attempts']==0
    row={'purpose':purpose,'test_node':request.node.nodeid,'verdict':verdict,'same_sources_and_task':True,'grounded_claims_checked':True,'full_content_parity':True,'numbered_paragraphs':sum(bool(re.match(r'^\d+\. ',q)) for q in styled['tekst'].split('\n\n')),'office_profile_id':p['id'],'office_profile_version':p['version'],'source_ids':sorted(sources),'draft_model_test_double_calls':2,'real_provider_calls':0,'base_runtime_seconds':base_seconds,'office_runtime_seconds':office_seconds,'required_lawyer_corrections':'NOT_MEASURED'}
    save_pair(row,s08,body,base,styled)

def test_08_7_evaluator_retains_adverse_and_detects_invented_date():
    assert assessment('Dostava nije poznata.','1. Dostava nije poznata.')=='PASS_SYNTHETIC_STRUCTURE_WITH_CONTENT_PARITY'
    assert assessment('Dostava nije poznata.','1. Dostava nije poznata; rok2099.')=='FAIL_FACTUAL_OR_CONTENT_DELTA'
    assert assessment('Dostava nije poznata.','Dostava nije poznata.')=='ADVERSE_NO_RECOGNIZABLE_STYLE_CHANGE'
    (Path(os.environ.get('VX_TEST_ARTIFACTS','artifacts/sprint08'))/'08.7-evaluator-controls.json').write_text(json.dumps({'kind':'CONTROLLED_EVALUATOR_MUTATIONS_NOT_PROVIDER_RESULTS','invented_date':'FAIL_FACTUAL_OR_CONTENT_DELTA','no_style_delta':'ADVERSE_NO_RECOGNIZABLE_STYLE_CHANGE','human_quality':'UNREVIEWED'},indent=2),encoding='utf-8')

@pytest.mark.parametrize('purpose',['pregled_nalaza','pregled_sudskog_poziva'])
def test_08_7_pretty_but_invented_quote_rejected_then_positive(s08,monkeypatch,purpose):
    import routers.multi_agent as ma
    from tests.test_n06_client_reply import _resp
    k,db,*_=s08;p=confirm(k,proposed(s08,monkeypatch,purpose));body=new_task(s08,purpose);count=len(db.tabele['staging_memory']);charged=len(db.naplate);original=ma._pozovi_agent_api
    def corrupt(*args):
        value=json.loads(original(*args).choices[0].message.content)
        (value['tvrdnje'] if purpose=='pregled_nalaza' else value['cinjenice'])[0]['citat']='NEPROVERENA_PRESUDA: konačni rok31.12.2099.'
        return _resp(json.dumps(value))
    monkeypatch.setattr(ma,'_pozovi_agent_api',corrupt)
    r=k.post('/api/agents/run',json={**body,'office_profile_id':p['id']},headers=A);assert r.status_code==503,r.text;s08[-1]()
    assert len(db.tabele['staging_memory'])==count and len(db.naplate)==charged
    monkeypatch.setattr(ma,'_pozovi_agent_api',original);positive=run_task(s08,{**body,'office_profile_id':p['id']});assert positive['office_profile']['state']=='APPLIED'

def test_08_7_overlapping_office_jobs_two_actors_one_timeout(s08,monkeypatch):
    import routers.multi_agent as ma
    k,db,*_=s08;p=confirm(k,proposed(s08,monkeypatch));bodies=[new_task(s08,'pregled_nalaza',headers=h,tag='parallel-'+str(i)) for i,h in enumerate([A,A,B,B])]
    bodies[0]['task']+=' CONTROLLED_TIMEOUT';barrier=threading.Barrier(4,timeout=10);original=ma._pozovi_agent_api;attempts=[]
    def model(client,system,message):
        attempts.append({'office':'S08 POTVRĐENI OFFICE' in system,'message':message});barrier.wait()
        if 'CONTROLLED_TIMEOUT' in message:raise TimeoutError('S08 controlled synthetic timeout')
        return original(client,system,message)
    monkeypatch.setattr(ma,'_pozovi_agent_api',model);count=len(db.tabele['staging_memory']);charged=len(db.naplate)
    with ThreadPoolExecutor(max_workers=4) as pool:
        fs=[pool.submit(k.post,'/api/agents/run',json={**body,**({'office_profile_id':p['id']} if i<2 else {})},headers=A if i<2 else B) for i,body in enumerate(bodies)]
        responses=[f.result(timeout=30) for f in fs]
    assert [r.status_code for r in responses]==[503,200,200,200];s08[-1]()
    assert len(db.tabele['staging_memory'])==count+3 and len(db.naplate)==charged+3 and len(attempts)==4
    for i,body in enumerate(bodies):
        calls=[c for c in attempts if body['nalaz_id'] in c['message']];assert len(calls)==1 and calls[0]['office']==(i<2)
    for i in (1,2,3):
        h=A if i<2 else B;other=B if i<2 else A;row=k.get('/api/staging/'+responses[i].json()['staging_id'],headers=h).json();assert row['predmet_id']==bodies[i]['predmet_id']
        assert k.get('/api/staging/'+row['id'],headers=other).status_code==404
        assert (row['office_profile']['id']==p['id']) if i<2 else row['office_profile'] is None
        for doc in db.tabele['predmet_dokumenti']:
            if doc['predmet_id'] in {b['predmet_id'] for j,b in enumerate(bodies) if j!=i}:assert doc['id'] not in row['tekst']
    monkeypatch.setattr(ma,'_pozovi_agent_api',original);recovered=run_task(s08,{**bodies[0],'office_profile_id':p['id']});assert recovered['predmet_id']==bodies[0]['predmet_id']
    (Path(os.environ.get('VX_TEST_ARTIFACTS','artifacts/sprint08'))/'08.7-overlap.json').write_text(json.dumps({'initial_attempted':4,'actors':2,'matters':4,'barrier_parties':4,'initial_completed':3,'timeout':1,'automatic_retry':0,'explicit_recovery':1,'cross_actor_denied':3,'real_provider_calls':0,'smtp_attempts':db.s07_effects['smtp_attempts'],'calendar_rows':len(db.tabele['rocista']),'real_auth':'UNVERIFIED'},indent=2),encoding='utf-8')


def test_08_7_legacy_background_write_cannot_revive_revoked_office_rule(s08,monkeypatch):
    import asyncio
    from routers import corrections
    from tests.ns006_fake import Upit6
    from tests.test_sprint08_office_profile import ROOT,version
    k,db,*_=s08;p=confirm(k,proposed(s08,monkeypatch));db.tabele['ai_corrections']=[{'id':'s08-correction-'+str(i),'kancelarija_id':'office-A','processed':False,'original_output':'SINTETICKI radni tekst.','edited_output':'SINTETICKI radni tekst.\n- jasniji prikaz','context_type':'drafting','tip_dokumenta':'synthetic'} for i in range(5)]
    model_calls=[]
    async def forbidden_model(*a,**kw):model_calls.append(1);raise AssertionError('No model for5 corrections')
    monkeypatch.setattr(corrections,'_pozovi_correction_api',forbidden_model)
    original=Upit6.execute;interleaved=[]
    def interleave(query):
        if query.t=='firm_style_profile' and query.radnja[0]=='update' and 'korekcija_count' in query.radnja[1] and not interleaved:
            interleaved.append({'filters':repr(query.filt),'before':repr(db.tabele['firm_style_profile'])})
            r=k.post(ROOT+'/profiles/'+p['id']+'/revoke',json=version(p),headers=A);assert r.status_code==200,r.text
            interleaved[0]['after']=repr(db.tabele['firm_style_profile'])
        return original(query)
    monkeypatch.setattr(Upit6,'execute',interleave)
    first=asyncio.run(corrections._update_style_profile('office-A',db))
    assert len(interleaved)==1,first
    profiles=k.get(ROOT+'/profiles',headers=A).json()['profiles'];assert profiles[0]['state']=='REVOKED',('Stale legacy worker revived revoked OFFICE rule',first,interleaved)
    assert first['ok'] is False and first['processed']==0 and not any(r['processed'] for r in db.tabele['ai_corrections'])
    second=asyncio.run(corrections._update_style_profile('office-A',db));assert second['ok'] and second['processed']==5
    assert k.get(ROOT+'/profiles',headers=A).json()['profiles'][0]['state']=='REVOKED' and model_calls==[]
    result=run_task(s08,{**new_task(s08,'pregled_nalaza'),'office_profile_id':p['id']});assert result['office_profile']['state']=='BASE_FALLBACK'
