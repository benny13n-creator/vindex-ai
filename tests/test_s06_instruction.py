"""S06 actual routes/writers; explicit inherited Auth/DB/model doubles."""
import copy,json
from uuid import uuid4
import pytest
from tests.test_osb002_solo_tok import solo,A,B,_novi_predmet
from tests.test_draft_revision_diff import revision
from shared.draft_instruction import apply_edits

def fixture(solo,monkeypatch):
    client,db=solo
    _,matter=_novi_predmet(client,db)
    base=revision(1,'Iznos je 18.000 dinara.\nAdvokatska napomena ostaje.')
    row={'id':'s06-instruction','user_id':'uid-A','predmet_id':matter,'tip':'odgovor_klijentu','status':'pending','tekst':base['tekst'],
         'quality_detail':{'n06_rev':1,'n06_text_sha256':base['sha256'],'n06_client_reply':{'rev':1,'tekst_sha256':base['sha256'],'odobrenje':None},'izmenio_advokat':True}}
    db.tabele.setdefault('staging_memory',[]).append(row)
    import routers.drafting as drafting
    import shared.draft_instruction as instruction
    import shared.beni as beni
    import services.quality_gate as quality
    calls=[]
    async def fresh(*a):return True
    async def generate(text,command,sources):
        calls.append(command)
        return json.dumps({'edits':[{'old':'18.000','new':'20.000'}]})
    async def evaluate(*a):return {'confidence_score':0.2,'detail':{'synthetic':True}}
    async def refresh(*a):return None
    monkeypatch.setattr(drafting,'_n06_izvori_svezi',fresh)
    monkeypatch.setattr(instruction,'generate',generate)
    monkeypatch.setattr(quality,'evaluate_draft_quality',evaluate)
    monkeypatch.setattr(beni,'refresh_matter',refresh)
    monkeypatch.setenv('VINDEX_BENI_DRAFT_INSTRUCTION_LAB_ENDPOINT','http://127.0.0.1:1/v1')
    monkeypatch.setenv('VINDEX_BENI_DRAFT_INSTRUCTIONS_ENABLED','1')
    monkeypatch.setenv('VINDEX_BENI_DRAFT_REVISIONS_ENABLED','1')
    monkeypatch.setenv('VINDEX_BENI_DRAFT_REVISIONS_MATTERS',json.dumps([matter]))
    monkeypatch.setenv('VINDEX_BENI_DRAFT_INSTRUCTION_SYNTHETIC_IDS','["s06-instruction"]')
    body={'request_id':str(uuid4()),'base_rev':1,'base_sha256':base['sha256'],'instruction':'Promeni iznos na 20.000 dinara uz očuvanje napomene.'}
    return client,db,row,calls,body

def test_instruction_same_record_history_diff_replay_and_owner(solo,monkeypatch):
    c,db,row,calls,body=fixture(solo,monkeypatch);url='/api/staging/s06-instruction/instruction'
    before_charges=copy.deepcopy(getattr(db,'naplate',[]))
    assert c.post(url,json=body,headers=B).status_code==404
    response=c.post(url,json=body,headers=A)
    assert response.status_code==200,response.text
    assert response.json()['state']=='DONE' and response.json()['rev']==2
    assert len(calls)==1 and len(db.tabele['staging_memory'])==1
    assert row['tekst']=='Iznos je 20.000 dinara.\nAdvokatska napomena ostaje.'
    assert row['quality_detail']['revision_history'][0]['tekst'].startswith('Iznos je 18.000')
    assert row['quality_detail']['izmenio_advokat'] is True
    again=c.post(url,json=body,headers=A)
    assert again.status_code==200 and again.json()==response.json() and len(calls)==1
    conflict=c.post(url,json={**body,'instruction':'Druga instrukcija istog identiteta'},headers=A)
    assert conflict.status_code==409 and len(calls)==1
    stale=c.post(url,json={**body,'request_id':str(uuid4())},headers=A)
    assert stale.status_code==409 and len(calls)==1
    diff=c.get('/api/staging/s06-instruction/revisions/diff?base_rev=1&target_rev=2',headers=A)
    assert diff.status_code==200 and '-Iznos je 18.000' in diff.json()['diff']
    assert getattr(db,'naplate',[])==before_charges
    assert row['status']=='pending' and response.json()['approved'] is False and response.json()['sent'] is False

def test_unknown_acceptance_is_not_resent(solo,monkeypatch):
    c,db,row,calls,body=fixture(solo,monkeypatch)
    async def unknown(*a):calls.append('accepted');raise TimeoutError()
    monkeypatch.setattr('shared.draft_instruction.generate',unknown)
    url='/api/staging/s06-instruction/instruction'
    assert c.post(url,json=body,headers=A).status_code==503
    assert row['quality_detail']['draft_instruction']['state']=='UNKNOWN'
    assert row['tekst'].startswith('Iznos je 18.000')
    assert c.post(url,json=body,headers=A).json()['state']=='UNKNOWN'
    assert c.post(url,json={**body,'request_id':str(uuid4())},headers=A).status_code==409
    assert calls==['accepted']

def test_commit_reply_lost_reads_same_result_without_regeneration(solo,monkeypatch):
    c,db,row,calls,body=fixture(solo,monkeypatch)
    import routers.drafting as drafting
    writer=drafting.staging_sacuvaj_tekst
    async def lost(*a,**kw):await writer(*a,**kw);raise ConnectionError('synthetic response lost after save')
    monkeypatch.setattr(drafting,'staging_sacuvaj_tekst',lost)
    result=c.post('/api/staging/s06-instruction/instruction',json=body,headers=A)
    assert result.status_code==200 and result.json()['rev']==2
    assert len(calls)==1 and len(row['quality_detail']['revision_history'])==1

@pytest.mark.parametrize('mode',['source_change','manual_change'])
def test_changes_during_model_preserve_original_or_lawyer_text(solo,monkeypatch,mode):
    c,db,row,calls,body=fixture(solo,monkeypatch)
    import routers.drafting as drafting
    async def generate(*a):
        calls.append('one')
        if mode=='source_change':
            async def stale(*a):return False
            monkeypatch.setattr(drafting,'_n06_izvori_svezi',stale)
        else:
            row['tekst']='Nova sačuvana advokatska izmena.'
            row['quality_detail']['n06_rev']=2
        return json.dumps({'edits':[{'old':'18.000','new':'20.000'}]})
    monkeypatch.setattr('shared.draft_instruction.generate',generate)
    result=c.post('/api/staging/s06-instruction/instruction',json=body,headers=A)
    assert result.status_code==503 and len(calls)==1
    assert row['tekst']==('Nova sačuvana advokatska izmena.' if mode=='manual_change' else 'Iznos je 18.000 dinara.\nAdvokatska napomena ostaje.')

@pytest.mark.parametrize('raw',['{}','{"edits":[]}','{"edits":[{"old":"ne postoji","new":"x"}]}','{"edits":[{"old":"a","new":"x"},{"old":"ab","new":"y"}]}'])
def test_invalid_or_overlapping_patches_never_change_text(raw):
    with pytest.raises(ValueError):apply_edits('abc',raw)


@pytest.mark.parametrize('endpoint',['https://api.openai.com/v1','http://127.0.0.1.evil.invalid:80/v1','http://user@127.0.0.1:80/v1','http://127.0.0.1:80/v1?x=1','http://127.0.0.1:80/v1/','http://localhost:80/v1',''])
def test_unqualified_endpoint_stops_before_reserving(solo,monkeypatch,endpoint):
    c,db,row,calls,body=fixture(solo,monkeypatch)
    monkeypatch.setenv('VINDEX_BENI_DRAFT_INSTRUCTION_LAB_ENDPOINT',endpoint)
    before=copy.deepcopy(row)
    response=c.post('/api/staging/s06-instruction/instruction',json=body,headers=A)
    assert response.status_code==503 and calls==[] and row==before

@pytest.mark.parametrize('status',[200,500,302])
@pytest.mark.asyncio
async def test_real_sdk_loopback_one_physical_request_no_fallback(solo,monkeypatch,status):
    import asyncio,threading
    from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
    from shared.draft_instruction import generate
    from shared.ai_provenance import ProcessingPolicy,processing_context,scoped_request_context,bind_processing_scope
    observed=[]
    class Receiver(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_POST(self):
            body=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            observed.append(body)
            self.send_response(status)
            if status==302:self.send_header('Location','https://forbidden.example.invalid/')
            self.send_header('Content-Type','application/json');self.end_headers()
            if status==200:
                self.wfile.write(json.dumps({'id':'synthetic','object':'chat.completion','created':1,'model':'gpt-4o','choices':[{'index':0,'message':{'role':'assistant','content':'{"edits":[{"old":"18.000","new":"20.000"}]}'},'finish_reason':'stop'}],'usage':{'prompt_tokens':1,'completion_tokens':1,'total_tokens':2}}).encode())
            else:self.wfile.write(b'{"error":{"message":"synthetic failure","type":"server_error"}}')
    server=ThreadingHTTPServer(('127.0.0.1',0),Receiver);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    endpoint='http://127.0.0.1:'+str(server.server_port)+'/v1';monkeypatch.setenv('VINDEX_BENI_DRAFT_INSTRUCTION_LAB_ENDPOINT',endpoint)
    monkeypatch.setenv('HTTP_PROXY','http://127.0.0.1:1')
    scope='matter:synthetic-s06'
    try:
        with scoped_request_context(user_id='synthetic-user',tenant_id='synthetic-office'),processing_context(ProcessingPolicy('synthetic-user','synthetic-office',scope,frozenset({('model',endpoint)}),lambda:True)):
            bind_processing_scope('synthetic-user','synthetic-office',scope)
            if status==200:
                output=await generate('Iznos 18.000','Promeni samo iznos na 20.000',[])
                assert apply_edits('Iznos 18.000',output)=='Iznos 20.000'
            else:
                with pytest.raises(Exception):await generate('Iznos 18.000','Promeni samo iznos na 20.000',[])
        assert len(observed)==1
        assert observed[0]['store'] is False and observed[0]['model']=='gpt-4o'
        assert observed[0]['messages'][1]['content'].startswith('{')
    finally:
        await asyncio.to_thread(server.shutdown);server.server_close();thread.join(5)


def test_corrupt_done_receipt_is_not_success(solo,monkeypatch):
    c,db,row,calls,body=fixture(solo,monkeypatch)
    url='/api/staging/s06-instruction/instruction'
    assert c.post(url,json=body,headers=A).status_code==200
    row['quality_detail']['draft_instruction']['target_sha256']='0'*64
    assert c.post(url,json=body,headers=A).status_code==409 and len(calls)==1


def test_prior_instruction_receipt_survives_next_revision(solo,monkeypatch):
    c,db,row,calls,body=fixture(solo,monkeypatch);url='/api/staging/s06-instruction/instruction'
    first=c.post(url,json=body,headers=A);assert first.status_code==200
    async def next_patch(*a):calls.append('next');return json.dumps({'edits':[{'old':'20.000','new':'22.000'}]})
    monkeypatch.setattr('shared.draft_instruction.generate',next_patch)
    second={**body,'request_id':str(uuid4()),'base_rev':2,'base_sha256':row['quality_detail']['n06_text_sha256'],'instruction':'Promeni iznos na 22.000.'}
    assert c.post(url,json=second,headers=A).json()['rev']==3
    replay=c.post(url,json=body,headers=A)
    assert replay.status_code==200 and replay.json()==first.json() and len(calls)==2
    receipts=row['quality_detail']['draft_instruction_history']
    assert len(receipts)==2 and receipts[0]['instruction']==body['instruction']
    assert row['tekst'].startswith('Iznos je 22.000')
