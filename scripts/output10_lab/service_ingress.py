"""LAB-only real upload/worker/finalizer -> normal N06 writer -> saved rev2.

No Auth/DB/Storage substitute and no prepared A result. Only the three named
model/vector boundaries below are local doubles; OCR runs the actual extractor.
"""
import asyncio,hashlib,json,os,time
from email import policy
from email.parser import BytesParser
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

ROOT=Path(__file__).resolve().parents[2]

def need(ok,code):
    if not ok:raise AssertionError(code)

# Deliberately positive markers: "nije potvrđeno" is not confirmation.
CONFIRMED_FIELD = """([key,value]) => {
    const row=document.querySelector('.intake__value[data-polje="'+key+'"]');
    return !!row && row.querySelector('input')?.value===value
      && Array.from(row.querySelectorAll('.intake__flag')).some(flag =>
        ['· potvrđeno','· ispravljeno / potvrđeno'].includes(flag.textContent.trim()));
}"""

async def confirm_field(page,key,value):
    field=page.locator('.intake__value[data-polje='+key+']')
    await field.locator('input').wait_for()
    await field.locator('input').fill(value)
    async with page.expect_response(lambda r:r.request.method=='POST'
      and urlsplit(r.url).path.startswith('/api/smart-intake/entities/')
      and urlsplit(r.url).path.endswith('/correct')) as pending:
        await field.get_by_role('button',name='Ispravi / potvrdi polje',exact=True).click()
    response=await pending.value
    need(response.status==200,'OUTPUT10_FIELD_CONFIRMATION_HTTP')
    saved=await response.json()
    need(saved.get('corrected_value')==value,'OUTPUT10_FIELD_CONFIRMATION_VALUE')
    await page.wait_for_function(CONFIRMED_FIELD,arg=[key,value])
    return saved

async def review_then_attach(page,status):
    need(status in ('awaiting_review','completed'),'OUTPUT10_INTAKE_NOT_REVIEWABLE')
    if status=='awaiting_review':
        # The authoritative terminal state can precede the UI's polling read.
        # Wait for the actual control, never decide from one instantaneous count.
        review=page.get_by_role('button',name='Potvrđujem pregled',exact=True)
        await review.wait_for()
        async with page.expect_response(lambda r:r.request.method=='POST'
          and urlsplit(r.url).path.endswith('/review/resolve')) as pending:
            await review.click()
        response=await pending.value
        need(response.status==200 and (await response.json()).get('ok') is True,
             'OUTPUT10_REVIEW_NOT_CONFIRMED')
    await page.get_by_role('button',name='Prikači ovom predmetu',exact=True).click()

def receipt_fields(payload,content_type):
    need(payload and content_type,'OUTPUT10_PHYSICAL_RECEIPT_BODY_REQUIRED')
    message=BytesParser(policy=policy.default).parsebytes(('Content-Type: '+content_type+'\r\nMIME-Version: 1.0\r\n\r\n').encode()+payload)
    fields={}
    for part in message.iter_parts():
        name=part.get_param('name',header='content-disposition')
        if name in ('receipt_ids','ocr_language','check_original_duplicates','confirm_duplicate_originals'):
            need(name not in fields,'OUTPUT10_AMBIGUOUS_RECEIPT_FIELD')
            fields[name]=part.get_payload(decode=True).decode('utf-8')
    from uuid import UUID
    try:valid=str(UUID(fields.get('receipt_ids','')))==fields.get('receipt_ids')
    except ValueError:valid=False
    need(valid and fields.get('ocr_language')=='eng','OUTPUT10_RECEIPT_IDENTITY_REQUIRED')
    return fields

def install(app,control):
    need(os.environ.get('R13_OUTPUT10_ACCEPTANCE')=='1' and os.environ.get('SUPABASE_URL')=='http://api-gw:8000','OUTPUT10_INGRESS_LAB_REQUIRED')
    from shared.intake_worker import IntakeWorker
    import shared.intake_classify as classification
    import shared.intake_extract as extraction
    import uploaded_doc.ingest as vector
    import routers.multi_agent as agents
    expected=json.loads((ROOT/'tests/fixtures/output10/expected.json').read_text())
    def event(kind,**values):
        with (control/'output10-ingress-witness.jsonl').open('a') as f:
            f.write(json.dumps({'kind':kind,'pid':os.getpid(),**values})+'\n')
    async def classify(text):event('LOCAL_CLASSIFY');return 'other',.1
    async def entities(text):
        event('LOCAL_ENTITIES')
        return {k:(v,.9) for k,v in {'court':'Osnovni sud u Beogradu','plaintiff':'Ana Test','defendant':'Bora Test'}.items() if v in text}
    def no_vector(*args,**kwargs):event('LOCAL_VECTOR_NOT_INDEXED');return 0
    def reply(client,system,prompt):
        # Fail rather than manufacture a reply disconnected from the real
        # preceding scan/field finalization. No prompt text is logged.
        need('P 123/26' in prompt and 'Osnovni sud u Beogradu' in prompt,'OUTPUT10_MODEL_SOURCE_CONTEXT_MISSING')
        event('LOCAL_REPLY_MODEL',input_sha256=hashlib.sha256(prompt.encode()).hexdigest(),
              output_sha256=hashlib.sha256(expected['text_revision_1'].encode()).hexdigest())
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=expected['text_revision_1']),finish_reason='stop')],
          usage=SimpleNamespace(prompt_tokens=0,completion_tokens=0,total_tokens=0))
    classification.classify_llm=classify;extraction.extract_free_text_entities=entities
    vector.ingest_session=no_vector;agents._pozovi_agent_api=reply
    original=IntakeWorker._extract_text
    def extract(path):
        digest=hashlib.sha256(Path(path).read_bytes()).hexdigest();value=original(path)
        event('REAL_EXTRACT',source_sha256=digest,ocr_used=value[2],characters=len(value[0] or ''),pages=len(value[3] or []))
        return value
    IntakeWorker._extract_text=staticmethod(extract)
    worker=IntakeWorker(worker_id='output10-owned-real-intake')
    @app.on_event('startup')
    async def start():worker.start();event('WORKER_START')
    @app.on_event('shutdown')
    async def stop():await worker.stop();event('WORKER_STOP')

async def run(page,owner,e,cfg,control,base,api_base,out):
    spec=cfg['ingress_expected'];proof={'before':(await control('snapshot'))['state'],'inputs':[]}
    def progress(state,confirmed=None):
        # Explicit synthetic diagnostic projection, never a session/header dump.
        job=state['job']
        proof['last_job']={k:job.get(k) for k in ('id','status','predmet_id','prikacivanje')}
        proof['last_entities']=[{k:x.get(k) for k in ('entity_id','entity_type','value','corrected','review_state')}
                                for x in state.get('entiteti',[])]
        if confirmed:proof.setdefault('confirmed_fields',[]).append(confirmed)
        (Path(out)/'ingress-progress.json').write_text(json.dumps(proof,indent=2)+'\n')
    need(proof['before']['intake_jobs']==[] and proof['before']['intake_documents']==[] and proof['before']['a_drafts']==[],
         'OUTPUT10_PRECREATED_INGRESS_OR_DRAFT')
    headers={'Authorization':'Bearer '+owner['access_token']}
    async def get(path):
        r=await page.request.get(api_base+path,headers=headers);need(r.status==200,'OUTPUT10_INGRESS_READ');return await r.json()
    async def open_intake():
        await page.goto(base+'/app#/predmeti/'+e['matter_a']+'/prijem');await page.locator('#pd-forma').wait_for()
    submissions={}
    async def upload(item):
        path=ROOT/item['path'];raw=path.read_bytes()
        need(len(raw)==item['bytes'] and hashlib.sha256(raw).hexdigest()==item['sha256'],'OUTPUT10_FROZEN_SCAN_CHANGED')
        await open_intake();await page.locator('#pd-ocr-language').select_option('eng')
        await page.locator('#pd-fajlovi').set_input_files({'name':item['display_name'],'mimeType':'application/pdf','buffer':raw})
        async with page.expect_response(lambda r:r.request.method=='POST' and urlsplit(r.url).path=='/api/smart-intake/documents') as future:
            await page.locator('#pd-otpremi').click()
        r=await future.value;need(r.status==202,'OUTPUT10_SCAN_UPLOAD_HTTP')
        result=(await r.json())['rezultati'];need(len(result)==1 and result[0].get('ok') is True,'OUTPUT10_SCAN_NOT_ACCEPTED')
        job=result[0]['job_id']
        payload=r.request.post_data_buffer;content_type=await r.request.header_value('content-type')
        submissions[job]=receipt_fields(payload,content_type)
        return job
    async def terminal(job):
        end=time.monotonic()+140
        while time.monotonic()<end:
            state=await get('/api/smart-intake/jobs/'+job)
            if state['job']['status'] in ('awaiting_review','completed','failed'):return state
            await asyncio.sleep(.3) # read-only observation, never resubmission
        raise AssertionError('OUTPUT10_REAL_INTAKE_WORKER_TIMEOUT')
    for item in spec['inputs']:
        job=await upload(item);state=await terminal(job)
        progress(state)
        need(state['job']['status']!='failed' and state.get('dokument'),'OUTPUT10_SCAN_WORKER_FAILED')
        if item['key']=='scan':
            document=state['dokument'];need(document['ocr_koriscen'] is True and document['poreklo']['ocr_language']=='eng','OUTPUT10_REAL_SCAN_OCR_REQUIRED')
            values={'case_number':'P 123/26','plaintiff':'Ana Test','defendant':'Bora Test','court':'Osnovni sud u Beogradu','amount':'18.000,50 dinara'}
            for key,value in values.items():
                saved=await confirm_field(page,key,value)
                current=await get('/api/smart-intake/jobs/'+job)
                matches=[x for x in current['entiteti'] if x.get('entity_id')==saved.get('entity_id')]
                need(len(matches)==1 and matches[0].get('value')==value
                  and matches[0].get('corrected') is True
                  and matches[0].get('review_state') in ('CORRECTED','CONFIRMED'),
                  'OUTPUT10_FIELD_CONFIRMATION_NOT_PERSISTED')
                progress(current,{'field':key,'entity_id':saved.get('entity_id'),'value':value})
        await review_then_attach(page,state['job']['status'])
        progress(await get('/api/smart-intake/jobs/'+job))
        if item['key']=='scan':
            await page.get_by_role('button',name='Pregledaj upis potvrđenih polja',exact=True).click()
            for label in ('Broj predmeta','Tužilac','Tuženi','Sud / organ','Vrednost spora'):
                await page.get_by_label('Upiši '+label,exact=True).check()
            await page.get_by_role('button',name='Sačuvaj izabrana polja u predmet',exact=True).click()
            await page.get_by_text('Potvrđena polja su sačuvana.',exact=False).wait_for()
        end=time.monotonic()+35
        while True:
            saved=(await control('snapshot'))['state']
            docs=[d for d in saved['intake_documents'] if d['job']==job]
            if len(docs)==1:break
            need(time.monotonic()<end,'OUTPUT10_FINALIZATION_NOT_SAVED');await asyncio.sleep(.2)
        original=await page.request.get(api_base+'/api/smart-intake/jobs/'+job+'/original',headers=headers)
        need(original.status==200 and hashlib.sha256(await original.body()).hexdigest()==item['sha256'],'OUTPUT10_SCAN_ORIGINAL_CHANGED')
        proof['inputs'].append({**item,'job':job,'document':docs[0]['id']})
    # Replay the exact physical receipt, including its original receipt_ids.
    # A new UI upload with a fresh receipt identity is a different legitimate
    # delivery, even when its bytes happen to be identical.
    first=proof['inputs'][0]['job'];submission=submissions[first]
    original=spec['inputs'][0];raw=(ROOT/original['path']).read_bytes()
    need(hashlib.sha256(raw).hexdigest()==original['sha256'],'OUTPUT10_REPLAY_SOURCE_CHANGED')
    replay=await page.request.post(api_base+'/api/smart-intake/documents',headers=headers,
      multipart={**submission,'files':{'name':original['display_name'],'mimeType':'application/pdf','buffer':raw}})
    need(replay.status==202 and (await replay.json())['rezultati'][0].get('job_id')==first,'OUTPUT10_DUPLICATE_INPUT_NEW_JOB')
    proof['duplicate_same_job']=True
    before=(await control('snapshot'))['state']
    rejected=await page.request.post(api_base+'/api/smart-intake/documents',headers=headers,
      multipart={'ocr_language':'eng','files':{'name':'synthetic.exe','mimeType':'application/octet-stream','buffer':b'SYNTHETIC INVALID INPUT'}})
    need(rejected.status in (202,400,415,422),'OUTPUT10_INVALID_INPUT_HTTP')
    if rejected.status==202:
        data=await rejected.json();need(data['rezultati'] and all(x.get('ok') is False for x in data['rezultati']),'OUTPUT10_INVALID_INPUT_ACCEPTED')
    need((await control('snapshot'))['state']['intake_jobs']==before['intake_jobs'],'OUTPUT10_INVALID_INPUT_CREATED_JOB')
    proof['invalid_no_job']=True
    await page.goto(base+'/app#/predmeti/'+e['matter_a']+'/pitanje')
    await page.locator('#ag-agent').select_option('drafting');await page.locator('#ag-odgovor-klijentu').check()
    await page.locator('#ag-n10-profile-choice').select_option('basic')
    await page.locator('#ag-poruka-klijenta').fill('SYNTHETIC: Molim pripremu odgovora iz dostavljenog skena.')
    await page.locator('#ag-zadatak').fill('SYNTHETIC: Pripremi interni odgovor na osnovu prilozenog dokumenta; nista ne salji.')
    agent_before=(await control('snapshot'))['state']
    async with page.expect_response(lambda r:r.request.method=='POST' and urlsplit(r.url).path=='/api/agents/run') as future:
        await page.locator('#ag-posalji').click()
    r=await future.value
    from scripts.output10_lab.service_diagnostics import response_identity, draft_observation
    # Capture the existing independent SQL observer BEFORE the status assertion.
    # A lost response is not proof of rollback. Never retry the agent here.
    request_proof={'http':r.status,**response_identity(r.headers),
        'before':draft_observation(agent_before),
        'after':'UNKNOWN','attempts':1}
    try:
        agent_after=(await control('snapshot'))['state']
        request_proof['after']=draft_observation(agent_after)
    finally:
        (out/'agent-request.json').write_text(json.dumps(request_proof,indent=2))
        (out/'ingress-progress.json').write_text(json.dumps(proof,indent=2))
    need(r.status==200,'OUTPUT10_CANONICAL_DRAFT_HTTP')
    need(request_proof['cause']=='COMPLETE' and request_proof['request_id'] is not None,'OUTPUT10_AGENT_WITNESS_MISSING')
    response=await r.json();sid=response['staging_id'];need(response['client_reply']['status']=='pending','OUTPUT10_DRAFT_NOT_PENDING')
    await page.goto(base+'/app#/predmeti/'+e['matter_a']+'/nacrt/'+sid);await page.locator('#nc-tekst').wait_for()
    need(await page.locator('#nc-tekst').input_value()==e['text_revision_1'],'OUTPUT10_MODEL_DOUBLE_FIRST_REVISION')
    await page.locator('#nc-tekst').fill(e['text_revision_2'])
    async with page.expect_response(lambda r:r.request.method=='PATCH' and urlsplit(r.url).path=='/api/staging/'+sid+'/tekst') as future:
        await page.locator('#nc-sacuvaj').click()
    need((await future.value).status==200,'OUTPUT10_CANONICAL_REVISION_WRITE')
    await page.reload();await page.locator('#nc-tekst').wait_for()
    need(await page.locator('#nc-tekst').input_value()==e['text_revision_2'],'OUTPUT10_REVISION_NOT_DURABLE')
    final=(await control('snapshot'))['state'];drafts=final['a_drafts']
    need(len(drafts)==1 and drafts[0]['id']==sid and drafts[0]['revision']==2,'OUTPUT10_SAVED_DRAFT_IDENTITY')
    proof.update(draft_id=sid,revision=2,model='LOCAL_DETERMINISTIC_REPLY_DOUBLE_NOT_MODEL_OR_LEGAL_VALIDATION')
    e['draft_a']=sid
    e['originals']=[{'id':x['document'],'file':str(Path(x['path']).relative_to('tests')),
                      'source_file':x['path'],'display_name':x['display_name'],'sha256':x['sha256']} for x in proof['inputs']]
    await page.screenshot(path=out/'ingress.png',full_page=True)
    return proof
