"""Real GoTrue -> Vindex receipt/mandate -> scoped worker -> N06 -> instruction.

Actual PG/PostgREST/Storage/AES/TXT extraction. Only model is an explicit local
HTTP double. This module is callable only inside the approved owned CI LAB.
"""
import base64,hashlib,json,multiprocessing,os,secrets,signal,subprocess,sys,time
from contextlib import ExitStack
from datetime import datetime,timedelta,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
import httpx
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from scripts.beni_office_lab.api_process import api
from scripts.beni_office_lab.resource_service import jwt_key
from shared.preparation_rules import fingerprint
from tests.s06_reply_witness import run as witness_run
from tests.s06_reply_http import scenario

CONTENT='''Poštovani, molim potvrdite prijem ovog izmišljenog dokumenta.
Predmet P 1234/2026
Osnovni sud u Beogradu
Sudija: Ana Ilić
Tužilac: Marko Petrović
Tuženi: Test DOO
Rok za dopunu je 15.12.2026.
Iznos je 18.000 dinara.
Naveden je Zakon o parničnom postupku, član 1.
Ovi navodi nisu potvrda dostave ni pravno odobrenje.'''.encode()

def qualify(c,db,rows,sessions,anon,secret,admin_key):
    assert os.environ.get('R13_CI_LAB')=='1' and os.environ['SUPABASE_URL']=='http://api-gw:8000'
    row=rows['A'];source=str(uuid4());ref=str(uuid4());event=str(uuid4())
    key=secrets.token_bytes(32);nonce=secrets.token_bytes(12);wire=base64.urlsafe_b64encode(nonce+AESGCM(key).encrypt(nonce,CONTENT,None))
    metadata={'source_id':source,'event_id':event,'actor_id':row['actor_id'],'matter_id':row['matter_id'],
        'content_sha256':hashlib.sha256(CONTENT).hexdigest(),'storage_path':'beni-office/'+row['instance_id']+'/'+source,'classification':'SYNTHETIC','mime_type':'text/plain'}
    uploaded=httpx.post('http://api-gw:8000/storage/v1/object/intake-dokumenti/'+metadata['storage_path'],
        headers={'apikey':admin_key,'Authorization':'Bearer '+admin_key,'Content-Type':'application/octet-stream'},content=wire,timeout=15)
    assert uploaded.status_code in (200,201),'S06_SOURCE_SETUP_UPLOAD'
    credits=c.execute('SELECT user_id,credits_remaining FROM user_credits ORDER BY user_id').fetchall()
    children=[];ctx=multiprocessing.get_context('spawn')
    try:
        with TemporaryDirectory(prefix='s06-service-',dir='/tmp') as temp,ExitStack() as stack:
            temp=Path(temp);parent,child=ctx.Pipe();model=ctx.Process(target=witness_run,args=(child,str(temp/'witness.json')));model.start();children.append(model)
            assert parent.poll(15);endpoint='http://127.0.0.1:'+str(parent.recv())+'/v1'
            common={'R13_CI_LAB':'1','VINDEX_BENI_OFFICE_REPLY_ENABLED':'1','VINDEX_BENI_DRAFT_INSTRUCTIONS_ENABLED':'1','VINDEX_BENI_DRAFT_REVISIONS_ENABLED':'1',
                'VINDEX_BENI_DRAFT_REVISIONS_MATTERS':json.dumps([row['matter_id']]),
                'VINDEX_BENI_DRAFT_INSTRUCTION_LAB_ENDPOINT':endpoint,'VINDEX_BENI_DRAFT_INSTRUCTION_OFFICE_SOURCE_IDS':json.dumps([source])}
            web=stack.enter_context(api(temp,row,'http://api-gw:8000',anon,secret,key,{},endpoint,
                extra_env={**common,'VINDEX_BENI_OFFICE_ENABLED':'0','SUPABASE_SERVICE_KEY':admin_key},entry='tests.s06_reply_web_entry:app'))
            headers={'Authorization':'Bearer '+sessions['A']['access_token']};foreign={'Authorization':'Bearer '+sessions['B']['access_token']}
            task='Potvrdi prijem poruke i sačuvaj interni nacrt; ništa ne šalji.'
            instruction={'purpose':'odgovor_klijentu','task':task,'matter_ids':[row['matter_id']],'triggers':['manual'],'expert_action':'pregled','source_scope':'CURRENT_MATTER_REVIEWED','stop':'S14_MISSING_INPUT_OR_CHANGED_CONTEXT'}
            proposed=httpx.post(web+'/api/kancelarija/priprema',headers=headers,json={'expected_revision':0,'instruction':instruction},timeout=20)
            assert proposed.status_code==200,'S06_RULE_PROPOSAL_HTTP_'+str(proposed.status_code)
            bank=proposed.json();rule=bank['items'][-1]
            confirmed=httpx.post(web+'/api/kancelarija/priprema/'+rule['id']+'/potvrdi',headers=headers,json={'expected_revision':bank['revision'],'version':rule['version'],'sha256':rule['sha256']},timeout=20)
            assert confirmed.status_code==200,'S06_RULE_CONFIRM_HTTP_'+str(confirmed.status_code)
            recipe={'source_role':'REGISTERED_SYNTHETIC_CLIENT_MESSAGE','rule_id':rule['id'],'rule_version':rule['version'],'rule_sha256':rule['sha256']}
            controller=stack.enter_context(api(temp,row,'http://api-gw:8000',anon,secret,key,{ref:metadata},endpoint,
                extra_env={**common,'VINDEX_BENI_OFFICE_REPLY_RECIPES':json.dumps({source:recipe})}))
            received=httpx.post(controller+'/api/beni/office/sources/'+ref+'/receive',headers=headers,timeout=20)
            assert received.status_code==200 and received.json()['source_id']==source,'S06_RECEIPT_HTTP_'+str(received.status_code)
            rid=str(uuid4());body={'source_id':source,'matter_id':row['matter_id']}
            mandate=httpx.post(controller+'/api/beni/office/mandates',headers=headers,json={**body,'request_id':rid},timeout=20)
            assert mandate.status_code==200,'S06_MANDATE_HTTP_'+str(mandate.status_code)
            admitted=httpx.post(controller+'/api/beni/office/mandates/'+rid+'/prepare',headers=headers,json={**body,'expected_revision':1},timeout=20)
            assert admitted.status_code==200,'S06_PREPARE_HTTP_'+str(admitted.status_code)
            env={k:os.environ[k] for k in ('PATH','PYTHONPATH','PYTHONUNBUFFERED','TIKTOKEN_CACHE_DIR') if k in os.environ}
            env.update(common,SUPABASE_URL='http://api-gw:8000',SUPABASE_ANON_KEY=anon,FOUNDER_EMAILS='none@example.invalid',FIELD_ENCRYPTION_KEY=base64.urlsafe_b64encode(key).decode(),
                OPENAI_API_KEY='SYNTHETIC_LOCAL_ONLY',OPENAI_BASE_URL=endpoint,VINDEX_BENI_OFFICE_ENABLED='1',VINDEX_BENI_OFFICE_KIND='worker',
                VINDEX_BENI_OFFICE_INSTANCE_ID=row['instance_id'],VINDEX_BENI_OFFICE_ID=row['office_id'],VINDEX_BENI_OFFICE_TOKEN=jwt_key(secret,row['worker']['role']))
            log=(temp/'worker.log').open('w+')
            worker=subprocess.Popen([sys.executable,'-m','workers.office_intake'],env=env,stdout=log,stderr=log);children.append(worker)
            deadline=time.monotonic()+65
            while True:
                state=c.execute('SELECT j.status,r.state,r.staging_id FROM intake_jobs j LEFT JOIN beni_office_replies r ON r.source_id=j.id WHERE j.id=%s',(source,)).fetchone()
                if state and state[0] in ('completed','failed','awaiting_review'):break
                assert worker.poll() is None and time.monotonic()<deadline,'S06_WORKER_COMPLETION_MISSING'
                time.sleep(.2)
            assert state[0:2]==('completed','DONE'),'S06_WORKER_STATE_'+str(state[0])+'_'+str(state[1])
            sid=str(state[2]);worker.send_signal(signal.SIGTERM);worker.wait(timeout=25);assert worker.returncode==0
            log.seek(0);assert CONTENT.decode() not in log.read();log.close()
            status=httpx.get(controller+'/api/beni/office/sources/'+source+'/result',headers=headers,params={'matter_id':row['matter_id']},timeout=20)
            assert status.status_code==200 and status.json()['reply']['staging_id']==sid
            before=json.loads((temp/'witness.json').read_text())['calls']
            web=stack.enter_context(api(temp,row,'http://api-gw:8000',anon,secret,key,{},endpoint,
                extra_env={**common,'VINDEX_BENI_OFFICE_ENABLED':'0','SUPABASE_SERVICE_KEY':admin_key,
                    'VINDEX_V2_NG_PRIMARY_ENABLED':'1','VINDEX_BENI_OFFICE_READ_ORIGIN':controller},entry='tests.s06_reply_web_entry:app'))
            with httpx.Client(base_url=web,timeout=30) as http:proof=scenario(http,sid,{**row,'job_id':source},c,headers,foreign)
            after=json.loads((temp/'witness.json').read_text())['calls'];assert after==before+1
            cfg={'base':web,'session':sessions['A'],'matter_id':row['matter_id'],'source_id':source,'staging_id':sid,'output':'/lab/control/s06-output','temp':str(temp)}
            config=temp/'browser.json';config.write_text(json.dumps(cfg));config.chmod(0o600)
            browser_env={k:os.environ[k] for k in ('PATH','PYTHONPATH','PYTHONUNBUFFERED') if k in os.environ}
            browser_env['PLAYWRIGHT_BROWSERS_PATH']='/opt/vindex-s17-browser-binaries'
            browser=subprocess.Popen(['/opt/vindex-s17-browser/bin/python','-m','tests.s06_reply_browser',str(config)],env=browser_env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True);children.append(browser)
            stdout,stderr=browser.communicate(timeout=90)
            try:browser_proof=json.loads(stdout)
            except ValueError:browser_proof={'outcome':'FAIL','phase':'browser_start','type':'NO_STRUCTURED_PROOF'}
            if browser.returncode:
                print('S06_PHASE_RESULT '+json.dumps({'criterion':'S06_BROWSER_DIAGNOSTIC',**browser_proof}),flush=True)
            assert browser.returncode==0 and browser_proof['outcome']=='PASS','S06_BROWSER_FAILED'
            assert json.loads((temp/'witness.json').read_text())['calls']==after
            assert c.execute('SELECT user_id,credits_remaining FROM user_credits ORDER BY user_id').fetchall()==credits
            result={'criterion':'S06_REAL_AUTH_CHAIN','outcome':'PASS','real_auth':'GoTrue normal login','services':['PostgreSQL','PostgREST','Storage','Vindex HTTP'],
                'actual_worker_entrypoint':'workers.office_intake','first_draft_provider_double_calls':before,'instruction_double_calls':after-before,'real_provider_calls':0,
                'worker_broad_credentials':False,'source_transport':'actual encrypted TXT from scoped Storage','rule_confirmation':'normal API','http':proof,'browser':browser_proof}
            print('S06_PHASE_RESULT '+json.dumps(result),flush=True);return result
    finally:
        for child in reversed(children):
            if isinstance(child,subprocess.Popen):
                if child.poll() is None:child.terminate()
                child.wait(timeout=25)
            else:
                if child.is_alive():child.terminate()
                child.join(10)
