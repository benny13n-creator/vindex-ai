"""Real Auth/API/PG-backed Beni UI; private runtime session never exported."""
import argparse,asyncio,json,os,tempfile,hashlib
import io,zipfile,gzip
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlsplit


def docx_entity_body(raw,content_encoding):
    """Compare the downloaded entity, retaining any observed wire coding.

    A browser may already expose decoded ZIP bytes. An encoded capture is
    accepted only with both its gzip header and magic, then an exact ZIP
    entity is required. Different ZIP bytes or unknown formats never pass.
    """
    if raw.startswith(b'PK\x03\x04'):
        return raw,'ZIP_ENTITY'
    assert content_encoding.strip().lower()=='gzip' and raw.startswith(b'\x1f\x8b')
    entity=gzip.decompress(raw)
    assert entity.startswith(b'PK\x03\x04')
    return entity,'GZIP_CONTENT_CODING'


async def connected_flow(page,cfg,base,output,proof,opened):
    """One real confirmed ingress -> question -> saved r3 -> UI DOCX journey."""
    linked=cfg['connected_ingress']
    assert {'task_id','item_id','source_document_id','source_original_sha256','rule_id','rule_version','job_id'}<=set(linked)
    assert linked['task_id']!=cfg['question_task_id']
    task_id=linked['task_id'];question_id=linked['item_id'];matter=cfg['matter_id']
    headers={'Authorization':'Bearer '+cfg['session']['access_token']}
    trace=proof['connected_flow']={'task_id':task_id,'question_item_id':question_id,
        'source_document_id':linked['source_document_id'],'rule_id':linked['rule_id'],
        'rule_version':linked['rule_version'],'job_id':linked['job_id'],
        'source_linkage':linked.get('source_linkage'),'readbacks':[]}

    async def read(path):
        response=await page.request.get(base+path,headers=headers)
        trace['readbacks'].append({'method':'GET','path':path.split('?')[0],'status':response.status})
        assert response.status==200
        return await response.json()

    def matches(response,method,path):
        return response.request.method==method and urlsplit(response.url).path==path

    parent=await read('/api/staging/'+task_id)
    assert parent['id']==task_id and parent['predmet_id']==matter and parent['preparation']['state']=='WAITING_INPUT'
    reference=parent['preparation']['preparation_rule']
    assert reference['id']==linked['rule_id'] and reference['version']==linked['rule_version']
    assert linked['job_id'] in reference['job_ids'] and linked['source_document_id'] in reference['source_ids']
    await opened()
    card=page.locator('[data-beni-item="'+question_id+'"]')
    await card.wait_for()
    async with page.expect_response(lambda r:matches(r,'GET','/api/beni/items/'+question_id+'/action')) as source_action:
        await card.locator('[data-beni-action="source"]').click()
    action_response=await source_action.value
    assert action_response.status==200
    action=await action_response.json()
    assert action['document_id']==linked['source_document_id'] and action['predmet_id']==matter
    assert action['route']=='#/predmeti/'+matter+'/dokumenti'
    await page.wait_for_function("route=>location.hash===route",arg=action['route'])
    await page.locator('#dok-lista [data-dok="'+linked['source_document_id']+'"][aria-current="true"]').wait_for()
    await page.locator('#dok-tekst').wait_for(state='visible')
    source_text=await page.locator('#dok-tekst').inner_text()
    assert source_text.strip() and 'SYNTHETIC BENI SOURCE.' in source_text
    original=await page.request.get(base+'/api/predmeti/'+matter+'/dokumenti/'+linked['source_document_id']+'/download',headers=headers)
    trace['source_download']={'status':original.status,'sha256':hashlib.sha256(await original.body()).hexdigest()}
    assert original.status==200 and trace['source_download']['sha256']==linked['source_original_sha256']
    trace['source_text_sha256']=hashlib.sha256(source_text.encode()).hexdigest()
    trace['source_text_characters']=len(source_text)

    await opened()
    async with page.expect_response(lambda r:matches(r,'GET','/api/beni/items/'+question_id+'/action')) as question_action:
        await page.locator('[data-beni-item="'+question_id+'"] [data-beni-action="primary"]').click()
    question_response=await question_action.value
    assert question_response.status==200
    selected=await question_response.json()
    assert selected['kind']=='question' and selected['target_id']==task_id and selected['predmet_id']==matter
    assert selected['route']=='#/predmeti/'+matter+'/nacrt'
    await page.locator('#nc-dopuna-poruka_klijenta').wait_for(state='visible')
    answer='SYNTHETIC R7: molim neutralan odgovor na primljenu dokumentaciju i pitanja; bez slanja.'
    await page.locator('#nc-dopuna-poruka_klijenta').fill(answer)
    await page.screenshot(path=output/'application-connected-question.png',full_page=True)
    async with page.expect_response(lambda r:matches(r,'POST','/api/agents/run')) as continued:
        await page.locator('#nc-nastavi').click()
    continued_response=await continued.value
    request=continued_response.request.post_data_json
    trace['continuation']={'status':continued_response.status,'task_id':request.get('nastavak_id'),
        'request_revision':request.get('nastavak_rev'),'answer_fields':sorted((request.get('dopuna') or {}).keys()),
        'answer_sha256':hashlib.sha256(answer.encode()).hexdigest()}
    if continued_response.status!=200:
        # Preserve the first actual response before the unchanged acceptance
        # assertion. No raw response, credentials or input values are exported.
        try:
            error=await continued_response.json();detail=error.get('detail') if isinstance(error,dict) else None
            known={
                'Dopuna je zastarela; otvorite sačuvano stanje.':'STALE_SUPPLEMENT',
                'Priprema ne čeka ovu dopunu.':'NOT_WAITING_INPUT',
                'Dopuna može rešiti samo prikazani nedostatak.':'UNEXPECTED_SUPPLEMENT_FIELDS',
                'Dopuna nema potrebnu strukturu.':'INVALID_SUPPLEMENT_STRUCTURE',
                'Dopuna je prazna.':'EMPTY_SUPPLEMENT',
                'Priprema je već promenjena. Otvorite sačuvano stanje.':'PARENT_CAS_CONFLICT',
                'Uputstvo je promenjeno ili pauzirano; potreban je pregled sačuvanog posla.':'RULE_CHANGED',
                'Obrada je zaustavljena: procesorska granica ili opseg nisu potvrđeni.':'PROCESSING_BOUNDARY_UNCONFIRMED'}
            trace['continuation']['error']={'detail_type':type(detail).__name__,
                'reason':known.get(detail,'UNCLASSIFIED') if isinstance(detail,str) else 'STRUCTURED',
                'detail_sha256':hashlib.sha256(json.dumps(detail,sort_keys=True,ensure_ascii=False).encode()).hexdigest()}
            if isinstance(detail,list):
                trace['continuation']['error']['validation']=[{'loc':x.get('loc'),'type':x.get('type')}
                    for x in detail if isinstance(x,dict)]
            if isinstance(detail,dict):
                trace['continuation']['error']['code']=detail.get('code') if isinstance(detail.get('code'),str) else None
        except ValueError:
            trace['continuation']['error']={'detail_type':'NON_JSON'}
        current=await page.request.get(base+'/api/staging/'+task_id,headers=headers)
        trace['continuation']['post_error_readback']={'status':current.status}
        if current.status==200:
            current_parent=await current.json();state_after=current_parent.get('preparation') or {}
            trace['continuation']['post_error_readback'].update(
                task_id=current_parent.get('id'),state=state_after.get('state'),revision=state_after.get('rev'),
                result_id=state_after.get('result_id'),reason=state_after.get('reason'))
    assert continued_response.status==200
    assert request['nastavak_id']==task_id and request['dopuna']=={'poruka_klijenta':answer}
    continuation=await continued_response.json()
    assert continuation['staging_id']==task_id
    trace['continuation']['task_id']=continuation['staging_id']
    # Observe the authoritative background lifecycle. Never replay the command.
    for attempt in range(40):
        parent=await read('/api/staging/'+task_id)
        state=parent['preparation']['state']
        if state!='PROCESSING':break
        await asyncio.sleep(.5)
    assert state=='READY_FOR_REVIEW'
    result_id=parent['preparation']['result_id']
    assert result_id and result_id!=cfg['ready_draft_id']
    trace['result_id']=result_id
    # Parent persistence precedes its awaited derived projection. Observe only
    # its explicit transitional coverage, without replay/reconcile/business work.
    trace['projection_coverage']=[]
    for attempt in range(20):
        history=await read('/api/beni?matter_id='+matter+'&history=true&limit=100')
        trace['projection_coverage'].append(history['coverage'])
        if history['coverage']!='REFRESH_REQUIRED':break
        await asyncio.sleep(.25)
    assert history['coverage']=='COMPLETE_SUPPORTED_SCOPE' and len(history['items'])==history['total_count']
    closed_question=next(row for row in history['items'] if row['id']==question_id)
    assert closed_question['task_id']==task_id and closed_question['state']=='RESOLVED' and not closed_question['active']
    reviews=[row for row in history['items'] if row['task_id']==task_id and row['kind']=='review' and row['active']]
    assert len(reviews)==1
    review=reviews[0]
    assert review['state']=='READY_FOR_REVIEW' and review['source']['result_id']==result_id and review['source']['result_revision']==1
    trace['review_item_id']=review['id'];trace['question_resolved']=True
    trace['task_revision']=parent['preparation']['rev']
    await opened()
    async with page.expect_response(lambda r:matches(r,'GET','/api/beni/items/'+review['id']+'/action')) as ready_source:
        await page.locator('[data-beni-item="'+review['id']+'"] [data-beni-action="source"]').click()
    ready_source_response=await ready_source.value
    assert ready_source_response.status==200
    ready_source_action=await ready_source_response.json()
    assert ready_source_action['document_id']==linked['source_document_id'] and ready_source_action['predmet_id']==matter
    assert ready_source_action['route']=='#/predmeti/'+matter+'/dokumenti'
    await page.wait_for_function("route=>location.hash===route",arg=ready_source_action['route'])
    await page.locator('#dok-lista [data-dok="'+linked['source_document_id']+'"][aria-current="true"]').wait_for()
    await page.locator('#dok-tekst').wait_for(state='visible')
    assert await page.locator('#dok-tekst').inner_text()==source_text
    trace['review_source_action']={'item_id':review['id'],'task_id':task_id,'result_id':result_id,
        'result_revision':1,'document_id':ready_source_action['document_id'],
        'route':ready_source_action['route'],'http_status':ready_source_response.status}
    await opened()
    async with page.expect_response(lambda r:matches(r,'GET','/api/beni/items/'+review['id']+'/action')) as review_action:
        await page.locator('[data-beni-item="'+review['id']+'"] [data-beni-action="primary"]').click()
    review_response=await review_action.value
    assert review_response.status==200
    target=await review_response.json()
    assert target['kind']=='draft' and target['target_id']==result_id and target['revision']==1 and target['predmet_id']==matter
    await page.locator('#nc-tekst').wait_for(state='visible')
    detail=await read('/api/staging/'+result_id)
    assert detail['id']==result_id and detail['predmet_id']==matter and detail['rev']==1 and detail['status']=='pending'
    assert detail['preparation_rule']==reference
    assert detail['client_reply']['approval_available'] is False
    assert await page.locator('#nc-tekst').input_value()==detail['tekst']
    suffixes=('\nS17 ADVOKAT: prva izmena; tačno.','\nS17 ADVOKAT: druga izmena — pitanje?')
    assert all(suffix not in detail['tekst'] for suffix in suffixes)
    texts=[detail['tekst']];trace['save_responses']=[]
    for expected_revision,suffix in zip((2,3),suffixes):
        text=detail['tekst']+suffix
        await page.locator('#nc-tekst').fill(text)
        async with page.expect_response(lambda r:matches(r,'PATCH','/api/staging/'+result_id+'/tekst')) as save:
            await page.locator('#nc-sacuvaj').click()
        saved_response=await save.value
        assert saved_response.status==200
        sent=saved_response.request.post_data_json
        assert sent=={'tekst':text,'rev':detail['rev'],'sha256':detail['sha256']}
        saved=await saved_response.json()
        assert saved['sacuvano'] is True and saved['rev']==expected_revision
        detail=await read('/api/staging/'+result_id)
        texts.append(text)
        assert detail['rev']==expected_revision and detail['tekst']==text
        assert detail['sha256']==hashlib.sha256(text.encode()).hexdigest()==saved['sha256']
        assert [row['tekst'] for row in detail['revisions']]==texts
        await page.locator('#nc-sacuvaj:not([disabled])').wait_for()
        assert await page.locator('#nc-odobri').is_disabled()
        trace['save_responses'].append({'status':saved_response.status,'revision':detail['rev'],'sha256':detail['sha256']})

    await page.reload()
    await page.locator('#beni-button:not([hidden])[data-beni-working="false"]').wait_for()
    await opened()
    await page.locator('[data-beni-item="'+review['id']+'"] [data-beni-action="primary"]').click()
    await page.locator('#nc-tekst').wait_for(state='visible')
    assert await page.locator('#nc-tekst').input_value()==texts[-1]
    reloaded=await read('/api/staging/'+result_id)
    assert reloaded['rev']==3 and reloaded['tekst']==texts[-1]
    assert reloaded['preparation_rule']==reference and reloaded['status']=='pending'
    assert [row['tekst'] for row in reloaded['revisions']]==texts
    await page.locator('#nc-n06-poredjenje > summary').click()
    await page.locator('#nc-revision-choice').select_option('1')
    assert await page.locator('#nc-n06-poredjenje > pre').text_content()==texts[0]
    await page.locator('#nc-revision-choice').select_option('3')
    assert await page.locator('#nc-n06-poredjenje > pre').text_content()==texts[-1]
    assert await page.locator('#nc-odobri').is_disabled()
    await page.screenshot(path=output/'application-connected-r3.png',full_page=True)
    async with page.expect_download() as downloaded:
        async with page.expect_response(lambda r:matches(r,'POST','/api/staging/'+result_id+'/docx')) as exported:
            await page.locator('#nc-docx').click()
    export_response=await exported.value;download=await downloaded.value
    assert export_response.status==200 and await download.failure() is None
    docx_path=output/'ui-client-reply-r3.docx'
    await download.save_as(str(docx_path))
    raw=docx_path.read_bytes()
    response_body=await export_response.body()
    response_path=output/'ui-http-body-r3.bin'
    response_path.write_bytes(response_body)
    trace['download_transport']={'download_sha256':hashlib.sha256(raw).hexdigest(),
        'download_bytes':len(raw),'download_prefix_hex':raw[:8].hex(),
        'HTTP_body_file':response_path.name,'HTTP_body_sha256':hashlib.sha256(response_body).hexdigest(),
        'HTTP_body_bytes':len(response_body),'HTTP_body_prefix_hex':response_body[:8].hex(),
        'content_encoding':export_response.headers.get('content-encoding',''),
        'content_type':export_response.headers.get('content-type','')}
    if response_body:
        entity,coding=docx_entity_body(response_body,trace['download_transport']['content_encoding'])
        trace['download_transport'].update(coding=coding,entity_sha256=hashlib.sha256(entity).hexdigest())
        assert hashlib.sha256(raw).hexdigest()==hashlib.sha256(entity).hexdigest()
    else:
        # Chromium can download the attachment while its CDP response-body
        # capture is empty. That is unavailable capture, not an empty server
        # entity. Require the independent actual route-byte oracle below.
        trace['download_transport']['coding']='CDP_ATTACHMENT_BODY_UNAVAILABLE'
    for observation_attempt in range(20):
        observations=[json.loads(line) for line in
            (output.parent/'boundary.jsonl').read_text().split('\n')[:-1] if line]
        server_entities=[row for row in observations if row.get('kind')=='DOCX_RESPONSE_ENTITY'
                         and row.get('staging_id')==result_id]
        if server_entities:break
        await asyncio.sleep(.05)  # Observe only; never repeat the export.
    trace['download_transport']['server_observation_reads']=observation_attempt+1
    assert len(server_entities)==1
    server_entity=server_entities[0]
    trace['download_transport']['actual_server_entity']=server_entity
    assert server_entity['status']==200 and server_entity['bytes']==len(raw)>0
    assert server_entity['content_type'].split(';')[0]=='application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    assert server_entity['sha256']==hashlib.sha256(raw).hexdigest()
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        assert archive.testzip() is None
        xml=archive.read('word/document.xml')
    ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
    paragraphs=[''.join(node.text or '' for node in paragraph.findall('.//w:t',ns))
                for paragraph in ET.fromstring(xml).findall('./w:body/w:p',ns)]
    expected_lines=texts[-1].split('\n')
    assert paragraphs[-len(expected_lines):]==expected_lines
    assert all(suffix.strip() in '\n'.join(paragraphs) for suffix in suffixes)
    trace.update(final_revision=3,saved_text_sha256=hashlib.sha256(texts[-1].encode()).hexdigest(),
        reload_preserved=True,compare_r1_r3=True,exact_both_ui_edits=True,
        docx={'file':docx_path.name,'sha256':hashlib.sha256(raw).hexdigest(),
            'xml_sha256':hashlib.sha256(xml).hexdigest(),'expected_text_sha256':hashlib.sha256(texts[-1].encode()).hexdigest(),
            'exact_full_text_and_both_edits':True,'body_paragraph_count':len(paragraphs),
            'expected_text_paragraph_count':len(expected_lines)})
    return review['id']


async def verify(control,base,output):
    from playwright.async_api import async_playwright
    # Same approved client runtime, executed beside the API inside the owned
    # isolated lab container. No host-forwarding or alternative network path.
    assert os.environ.get('R13_CI_LAB')=='1' and control.resolve()==Path('/lab/control')
    assert urlsplit(base).hostname=='127.0.0.1' and urlsplit(base).port==8000
    output.mkdir(parents=True,exist_ok=True)
    cfg=json.loads((control/'browser-session.json').read_text())
    key='sb-czsxymueizfqrbbgqqob-auth-token'
    assert cfg['session']['user']['id']==cfg['actor_id']
    assert cfg['other_session']['user']['id']==cfg['other_actor_id']
    forbidden=[];errors=[];requests=[];proof={'class':'REAL_AUTH_TARGET_BACKEND_BROWSER',
        'voice_ui':'REFERENCE_ONLY_SERVER_CONTROLLER_PRESENT_NO_AUTOPLAY','eleven_voice_quality':'NOT_VERIFIED',
        'client_runtime':'separate existing Playwright venv inside owned lab app container',
        'transport':'same-container loopback; isolated network unchanged',
        'client_uid':os.getuid(),'client_gid':os.getgid()}
    with tempfile.TemporaryDirectory(prefix='beni-browser-',dir=control) as temp:
        runtime_env={'TEMP':temp,'TMP':temp,'TMPDIR':temp,
            'XDG_CONFIG_HOME':str(Path(temp)/'config'),'XDG_CACHE_HOME':str(Path(temp)/'cache')}
        # This CLI client is its own process. Bind the driver/Node temp before
        # it starts as well as Chromium's environment; HOME and the API process
        # remain unchanged. No files are redirected to a shared host cache.
        os.environ.update(runtime_env)
        env=dict(os.environ)
        async with async_playwright() as pw:
            browser=await pw.chromium.launch(headless=True,env=env,downloads_path=temp,args=['--disable-background-networking','--disable-component-update','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
            context=await browser.new_context(viewport={'width':1440,'height':1000},reduced_motion='reduce')
            entered=asyncio.Event();release=asyncio.Event();drained=asyncio.Event();drained.set();hold={'matter':None}
            async def fence(route):
                u=urlsplit(route.request.url)
                if u.scheme not in ('http','https'):
                    await route.continue_();return
                if (u.scheme,u.netloc)!=(urlsplit(base).scheme,urlsplit(base).netloc):
                    forbidden.append(u.hostname);await route.abort();return
                requests.append({'method':route.request.method,'path':u.path})
                if hold['matter'] is not None and u.path=='/api/beni' and ('matter_id='+hold['matter']) in u.query:
                    hold['matter']=None;drained.clear()
                    try:
                        response=await route.fetch()
                        # Retain the actual response bytes before the barrier;
                        # APIResponse lifetime ends with its request context.
                        status,headers,body=response.status,response.headers,await response.body()
                        entered.set();await release.wait()
                        await route.fulfill(status=status,headers=headers,body=body)
                    finally:drained.set()
                else:await route.continue_()
            await context.route('**/*',fence)
            await context.add_init_script('localStorage.setItem('+json.dumps(key)+','+json.dumps(json.dumps(cfg['session']))+');')
            page=await context.new_page();page.on('pageerror',lambda e:errors.append(type(e).__name__))
            page.set_default_timeout(20000)
            async def opened():
                await page.locator('#beni-button').click();await page.locator('#beni-panel[open]').wait_for();await page.locator('#beni-title[data-beni-working="false"]').wait_for()
            async def closed():
                await page.keyboard.press('Escape');await page.locator('#beni-panel').wait_for(state='hidden');await page.wait_for_function("document.activeElement===document.querySelector('#beni-button')")
            try:
                await page.goto(base+'/app#/predmeti/'+cfg['matter_id']+'/nacrt')
                await page.locator('#predmet-odeljci').wait_for(state='visible')
                await page.locator('#beni-button:not([hidden])[data-beni-working="false"]').wait_for()
                assert await page.locator('#beni-button').count()==1
                await opened();await page.locator('[data-beni-item="'+cfg['question_item_id']+'"]').wait_for()
                response=await page.request.get(base+'/api/beni?matter_id='+cfg['matter_id'],headers={'Authorization':'Bearer '+cfg['session']['access_token']})
                assert response.status==200;data=await response.json();assert data['coverage']=='COMPLETE_SUPPORTED_SCOPE'
                assert len(data['items'])==data['total_count']
                ready=next(x for x in data['items'] if x['source']['result_id']==cfg['ready_draft_id'] and x['state']=='READY_FOR_REVIEW')
                proof.update(matter_id=cfg['matter_id'],question_item_id=cfg['question_item_id'],ready_item_id=ready['id'],source=ready['source'])
                assert await page.locator('#beni-button svg[data-beni-asset="living-sheet"]').count()==1
                assert await page.locator('#beni-title ellipse').count()==2
                assert await page.locator('#beni-title .beni-sheet-fold').count()==1
                assert await page.locator('#beni-voice[data-phase="idle"]').count()==1
                assert await page.evaluate("typeof VxBeniAudio==='object'&&typeof VxBeniAudio.create==='function'")
                assert await page.locator('#beni-voice-preview').is_hidden()
                assert await page.locator('#beni-voice-preview').text_content()==''
                assert await page.locator('#beni-voice-pause').is_disabled()
                assert await page.locator('#beni-voice-resume').is_disabled()
                assert await page.locator('#beni-voice-stop').is_disabled()
                assert await page.evaluate("typeof VxBeniVoice==='undefined'")
                assert not any(row['path'].startswith('/api/beni/speech/') for row in requests)
                await page.screenshot(path=output/'application-desktop.png',full_page=True)
                await page.locator('[data-beni-item="'+ready['id']+'"] [data-beni-action="primary"]').click()
                await page.locator('#nc-tekst').wait_for();original=await page.locator('#nc-tekst').input_value()
                assert 'S17 ADVOKAT: prva izmena; tačno.' in original and 'S17 ADVOKAT: druga izmena — pitanje?' in original
                assert await page.locator('#nc-odobri').is_disabled()
                assert 'Odobravanje nije dostupno u ovom izdanju' in await page.locator('#nc-otvoren-stanje').inner_text()
                await page.screenshot(path=output/'application-review-no-approval.png',full_page=True)
                unsaved=original+'\nS17 UNSAVED — ostaje u editoru.'
                await page.locator('#nc-tekst').fill(unsaved);await opened();await closed()
                assert await page.locator('#nc-tekst').input_value()==unsaved
                saved=await page.request.get(base+'/api/staging/'+cfg['ready_draft_id'],headers={'Authorization':'Bearer '+cfg['session']['access_token']})
                saved_data=await saved.json()
                assert saved.status==200 and saved_data['tekst']==original
                assert saved_data['client_reply']['approval_available'] is False
                await page.locator('#nc-tekst').fill(original);await opened()
                # Retain an actual A response while the route moves to the other
                # permitted matter. Content is never fabricated by this barrier.
                hold['matter']=cfg['matter_id'];entered.clear();release.clear()
                await page.locator('#beni-matter').click();await asyncio.wait_for(entered.wait(),20)
                await page.locator('#beni-title[data-beni-working="true"]').wait_for()
                assert await page.locator('#beni-title .beni-sheet-eyes').evaluate("n=>getComputedStyle(n).display")=='none'
                assert 'Beni radi…' in await page.locator('#beni-header-status').inner_text()
                assert await page.locator('#beni-title svg *').evaluate_all("nodes=>nodes.flatMap(n=>n.getAnimations()).length")==0
                await page.screenshot(path=output/'application-working-back.png',full_page=True)
                await page.evaluate("id=>{location.hash='#/predmeti/'+id+'/nacrt'}",cfg['other_matter_id'])
                await page.locator('#beni-title[data-beni-working="false"]').wait_for()
                await page.wait_for_function("document.querySelectorAll('[data-beni-item]').length===0")
                release.set();await page.wait_for_function("document.querySelector('#beni-matter').getAttribute('aria-pressed')==='true'")
                assert await page.locator('[data-beni-item]').count()==0
                await closed();await page.evaluate("id=>{location.hash='#/predmeti/'+id+'/nacrt'}",cfg['matter_id']);await opened()
                await page.set_viewport_size({'width':390,'height':844})
                await page.locator('[data-beni-item="'+ready['id']+'"]').wait_for()
                assert await page.evaluate('document.documentElement.scrollWidth<=innerWidth')
                await page.screenshot(path=output/'application-390.png',full_page=True)
                await closed()
                await page.set_viewport_size({'width':1440,'height':1000})
                connected_review=await connected_flow(page,cfg,base,output,proof,opened)
                connected_commands=[r for r in requests if r['method']=='POST' and r['path']=='/api/agents/run']
                assert len(connected_commands)==1
                proof['connected_flow']['actual_ui_continuation_post_count']=len(connected_commands)
                # Normal session observation with two fresh real GoTrue logins.
                await page.evaluate("key=>{localStorage.removeItem(key);dispatchEvent(new StorageEvent('storage',{key,newValue:null}))}",key)
                await page.locator('#beni-button').wait_for(state='hidden')
                assert await page.locator('#beni-list').text_content()==''
                await page.evaluate("x=>{location.hash='#/predmeti';const value=JSON.stringify(x.session);localStorage.setItem(x.key,value);dispatchEvent(new StorageEvent('storage',{key:x.key,newValue:value}))}",{'key':key,'session':cfg['other_session']})
                await page.locator('#beni-button:not([hidden])[data-beni-working="false"]').wait_for();await opened()
                assert await page.locator('[data-beni-item="'+ready['id']+'"]').count()==0
                assert await page.locator('[data-beni-item="'+cfg['question_item_id']+'"]').count()==0
                assert await page.locator('[data-beni-item="'+connected_review+'"]').count()==0
                await closed()
                assert not forbidden and not errors
                assert not any(row['path'].startswith('/api/beni/speech/') for row in requests)
                proof.update(browser_version=browser.version,real_session_isolation=True,actual_A_response_discarded=True,unsaved_preserved=True,saved_revision_unchanged=True,n07_new_approval_unavailable=True,reduced_motion=True,mobile_width=390,focus_return=True,external_attempts=forbidden,javascript_errors=errors,requests=requests)
                proof['status']='PASS'
            except Exception as exc:
                proof.update(status='FAIL',error_type=type(exc).__name__,external_attempts=forbidden,
                    javascript_errors=errors,requests=requests)
                try:await page.screenshot(path=output/'application-failure.png',full_page=True)
                except Exception:pass  # Preserve the original application failure.
                raise
            finally:
                release.set();await asyncio.wait_for(drained.wait(),20);await context.close();await browser.close()
                proof['browser_closed']=True
                proof['screenshots']=[{'file':p.name,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in sorted(output.glob('*.png'))]
                (output/'browser-proof.json').write_text(json.dumps(proof,ensure_ascii=False,indent=2))
    proof['browser_closed']=True;proof['owned_browser_runtime_removed']=True
    proof['screenshots']=[{'file':p.name,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in sorted(output.glob('*.png'))]
    (output/'browser-proof.json').write_text(json.dumps(proof,ensure_ascii=False,indent=2))
    print('PASS native target-backed Beni panel, source/revision, editor, A/B, real session,390px and reduced-motion')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--control',type=Path,required=True);p.add_argument('--base',required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    asyncio.run(verify(a.control,a.base,a.output))
