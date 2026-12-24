"""One command, two fresh official-service cycles on the approved Ubuntu LAB.

python -m scripts.output10_lab.services run --head <head> --base <base>
No production configuration, existing DB adoption, paid runner or artifact upload.
"""
import argparse,base64,hashlib,json,os,re,signal,threading,time
from pathlib import Path
from scripts.output10_lab import service_contract as c
from scripts.output10_lab.service_schema import schema

OBSERVE="""BEGIN READ ONLY;
SELECT json_build_object('invoices',(SELECT count(*) FROM fakture WHERE output10_key IS NOT NULL),
 'linked_entries',(SELECT count(*) FROM billing_entries e JOIN fakture f ON f.id=e.faktura_id WHERE f.output10_key IS NOT NULL),
 'id',(SELECT id::text FROM fakture WHERE output10_key IS NOT NULL LIMIT 1),'number',(SELECT broj_fakture FROM fakture WHERE output10_key IS NOT NULL LIMIT 1),
 'gross',(SELECT iznos_sa_pdv::text FROM fakture WHERE output10_key IS NOT NULL LIMIT 1),'status',(SELECT status FROM fakture WHERE output10_key IS NOT NULL LIMIT 1),
 'orphan_entries',(SELECT count(*) FROM billing_entries e WHERE e.faktura_id IS NOT NULL AND NOT EXISTS(SELECT FROM fakture f WHERE f.id=e.faktura_id)),
 'approvals',(SELECT count(*) FROM audit_immutable WHERE action='matter_invoice_approved'),
 'gmail_attempts',(SELECT count(*) FROM audit_immutable WHERE action='matter_gmail_draft_attempt'),
 'gmail_created',(SELECT count(*) FROM audit_immutable WHERE action='matter_gmail_draft_created'),
 'gmail_verified',(SELECT count(*) FROM audit_immutable WHERE action='matter_gmail_draft_result'),
 'drafts',(SELECT json_agg(json_build_object('id',id,'text',tekst,'revision',quality_detail->>'n06_rev') ORDER BY id) FROM staging_memory),
 'ordinary',(SELECT json_build_object('count',count(*),'id',min(id::text),'number',min(broj_fakture),
 'gross',min(iznos_sa_pdv)::text,'status',min(status)) FROM fakture WHERE billing_request_key IS NOT NULL AND recurring_template_id IS NULL),
 'ordinary_links',(SELECT count(*) FROM billing_entries e JOIN fakture f ON f.id=e.faktura_id WHERE f.billing_request_key IS NOT NULL AND f.recurring_template_id IS NULL),
 'ordinary_audits',(SELECT count(*) FROM audit_immutable WHERE action='faktura_create' AND resource_id IN(SELECT id::text FROM fakture WHERE billing_request_key IS NOT NULL AND recurring_template_id IS NULL)),
 'recurring',(SELECT json_build_object('count',count(*),'id',min(id::text),'number',min(broj_fakture),'gross',min(iznos_sa_pdv)::text,'status',min(status)) FROM fakture WHERE recurring_template_id='00000000-0010-4000-8000-000000009401'),
 'recurring_date',(SELECT sledeci_datum::text FROM recurring_templates WHERE id='00000000-0010-4000-8000-000000009401'),
 'recurring_audits',(SELECT count(*) FROM audit_immutable WHERE action='faktura_create' AND resource_id IN(SELECT id::text FROM fakture WHERE recurring_template_id IS NOT NULL)),
 'broken_billing_links',(SELECT count(*) FROM billing_entries WHERE obracunato IS DISTINCT FROM(faktura_id IS NOT NULL)),
 'originals',(SELECT count(*) FROM predmet_dokumenti),
 'vault_originals',(SELECT count(*) FROM klijent_dokumenti),
 'portal_originals',(SELECT count(*) FROM client_portal_uploads),
 'intake_jobs',(SELECT coalesce(json_agg(json_build_object('id',id,'owner',uploaded_by,'matter',predmet_id,'hash',content_sha256,'status',status,'linked',assimilation_complete,'language',ocr_language)),'[]'::json) FROM intake_jobs),
 'intake_documents',(SELECT coalesce(json_agg(json_build_object('id',id,'job',source_intake_job_id,'owner',user_id,'matter',predmet_id)),'[]'::json) FROM predmet_dokumenti),
 'field_decisions',(SELECT coalesce(json_agg(json_build_object('id',id,'job',job_id,'matter',predmet_id,'actor',actor_id)),'[]'::json) FROM intake_field_applications),
 'case_fields',(SELECT json_build_object('broj_predmeta',broj_predmeta,'tuzilac',tuzilac,'tuzeni',tuzeni,'sud_naziv',sud_naziv,'vrednost_spora',vrednost_spora::text) FROM predmeti WHERE id='00000000-0010-4000-8000-000000000101'),
 'a_drafts',(SELECT coalesce(json_agg(json_build_object('id',id,'revision',(quality_detail->>'n06_rev')::int,'text',tekst,'source_snapshot',quality_detail->'n06_client_reply'->'izvori')),'[]'::json) FROM staging_memory WHERE predmet_id='00000000-0010-4000-8000-000000000101'))::text;
COMMIT;"""

def observe(r,s):
    r.verify(s)
    return json.loads(r.compose(s,'exec','-T','db','psql','-U','postgres','-d','postgres','-qAt','-v','ON_ERROR_STOP=1',data=OBSERVE,timeout=25).stdout.strip())

def process_diagnostic(result):
    text=result.stderr or '';classes=re.findall(r'^([A-Za-z_][A-Za-z0-9_]*(?:Error|Exception)):',text,re.M)
    locations=re.findall(r'File "[^"\n]*/(scripts/output10_lab/[A-Za-z0-9_]+\.py)", line ([0-9]+)',text)
    return {'exit':result.returncode,'stderr_bytes':len(text.encode()),'stdout_bytes':len((result.stdout or '').encode()),
        'exception_class':classes[-1] if classes else None,
        'locations':[{'file':file,'line':int(line)} for file,line in locations],
        'permission_denied':'permission denied' in text.lower(),'missing_file':'no such file' in text.lower(),
        'syntax_error':'SyntaxError' in text,'stderr_sha256':hashlib.sha256(text.encode()).hexdigest()}

def api_container(r,s):
    r.verify(s)
    rows=[row for row in r.containers(s) if row['Config']['Labels'].get('com.docker.compose.service')=='app'
        and row['Config']['Labels'].get('com.docker.compose.oneoff','').lower()!='true']
    c.require(len(rows)==1,'OUTPUT10_ONE_API_CONTAINER_REQUIRED');row=rows[0]
    c.require(row['Config']['Labels'].get('vindex.r13.owner')==s['project']
        and set(row['NetworkSettings']['Networks'])=={s['project']+'_default'}
        and re.fullmatch('[a-f0-9]{64}',row['Id']) is not None,'OUTPUT10_API_CONTAINER_OWNERSHIP_REQUIRED')
    return row['Id']

def signal_api(r,s,signal):
    c.require(signal=='SIGKILL','OUTPUT10_API_SIGNAL_REFUSED')
    target=api_container(r,s);r.run(['docker','kill','--signal',signal,target]);return target

def configure(r,s):
    from scripts.r13_ci_lab.s13_acceptance import configure as existing
    existing(r,s)
    path=Path(s['compose']);d=json.loads(path.read_text());a=d['services']['app']
    a['command']=['python','-m','scripts.output10_lab.service_app']
    # Same admitted nonroot identity as the fixture/browser and host witness.
    # MIME/session/control files remain private0600, without root-owned IPC.
    a['user']=f'{os.getuid()}:{os.getgid()}'
    a['environment'].update(R13_OUTPUT10_ACCEPTANCE='1',VINDEX_MATTER_OUTPUTS_ENABLED='1',
      VINDEX_EMAIL_PODSETNICI_PAUZA='1',VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED='1')
    path.write_text(json.dumps(d));path.chmod(0o600)

def provider_once(root,counts):
    for request in sorted(root.glob('*.request')):
        value=json.loads(request.read_text());request.unlink()
        nonce=value['nonce'];c.require(re.fullmatch('[a-f0-9]{32}',nonce) is not None,'OUTPUT10_PROVIDER_NONCE')
        c.require(request.name==nonce+'.request' and set(value)=={'operation','nonce','id'},'OUTPUT10_PROVIDER_REQUEST')
        if value['operation']=='create':
            raw=(root/(nonce+'.eml')).read_bytes()
            c.require(0<len(raw)<25000000,'OUTPUT10_PROVIDER_SIZE')
            identity='synthetic-draft-'+str(counts['creates']+1)
            with os.fdopen(os.open(root/(identity+'.saved'),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'wb') as f:f.write(raw)
            counts['creates']+=1;response={'ok':True,'id':identity}
        elif value['operation']=='read':
            identity=value['id'];c.require(isinstance(identity,str) and re.fullmatch('synthetic-draft-[1-9][0-9]*',identity) is not None,'OUTPUT10_PROVIDER_ID')
            (root/(nonce+'.readback')).write_bytes((root/(identity+'.saved')).read_bytes())
            counts['reads']+=1;response={'ok':True}
        else:raise ValueError('OUTPUT10_SEND_OR_UNKNOWN_PROVIDER_OPERATION')
        pending=root/(nonce+'.pending-response');pending.write_text(json.dumps(response));pending.replace(root/(nonce+'.response'))

def controller(r,s,stop,counts):
    folder=Path(s['folder'])/'control';provider=folder/'output10-provider';provider.mkdir(mode=0o700,exist_ok=True)
    while not stop.wait(.02):
        try:provider_once(provider,counts)
        except Exception as exc:
            (folder/'output10-controller-failure.json').write_text(json.dumps({'phase':'provider','class':type(exc).__name__}))
            return
        path=folder/'output10-request.json'
        if not path.exists():continue
        request={}
        try:
            request=json.loads(path.read_text());path.unlink();nonce=request['nonce']
            c.require(set(request)=={'action','nonce'} and re.fullmatch('[a-f0-9]{32}',nonce) is not None,'OUTPUT10_CONTROL_REQUEST')
            action=request['action'];reply={'ok':True,'nonce':nonce}
            if action=='snapshot':reply['state']=observe(r,s)
            elif action=='access-state':
                r.verify(s)
                result=r.compose(s,'exec','-T','app','python','-m','scripts.output10_lab.service_access',action)
                reply['entitlement']=json.loads(result.stdout)
            elif action in ('access-revoke','access-restore','access-expire','access-disable','access-enable'):
                r.verify(s)
                r.compose(s,'exec','-T','app','python','-m','scripts.output10_lab.service_access',action)
                # Existing process-local policy caches must not mask a revoke.
                r.run(['docker','restart',api_container(r,s)])
                c.require(r.service_ready(s,'app'),'OUTPUT10_ACCESS_RESTART_NOT_READY')
                reply['state']=observe(r,s)
            elif action in ('finance-readonly','finance-restore'):
                cfg=json.loads((folder/'output10-private.json').read_text())
                owner=cfg['actors'][0]['id'];reader=cfg['actors'][2]['id'];office=cfg['expected']['office_x']
                c.require(cfg['auth']=='REAL_GOTRUE' and all(re.fullmatch('[a-f0-9-]{36}',v) for v in (owner,reader,office)),'OUTPUT10_SYNTHETIC_AUTHORITY_REQUIRED')
                old,new=(owner,reader) if action=='finance-readonly' else (reader,owner)
                # Exact owned-LAB authority transition, not a product bypass.
                r.verify(s)
                changed=r.compose(s,'exec','-T','db','psql','-U','postgres','-d','postgres','-qAt','-v','ON_ERROR_STOP=1',
                    data="BEGIN; SET LOCAL statement_timeout='5s'; WITH changed AS (UPDATE public.kancelarije SET admin_uid='"+new+"' WHERE id='"+office+"' AND admin_uid='"+old+"' RETURNING id) SELECT count(*) FROM changed; COMMIT;",timeout=15).stdout
                c.require(changed.strip()=='1','OUTPUT10_LAB_AUTHORITY_CAS_FAILED');reply['state']=observe(r,s)
            elif action=='arm-commit-loss':
                c.require(not (folder/'output10-held-first.json').exists(),'OUTPUT10_SECOND_LOSS_REFUSED')
                (folder/'output10-hold-armed.json').write_text('{}')
            elif action in ('restart-app','resolve-held','OFF'):
                before={name:r.service_identity(s,name) for name in ('app','db','auth','rest','storage')}
                if action=='resolve-held':
                    deadline=time.monotonic()+15
                    while not (folder/'output10-held-first.json').is_file():
                        if stop.wait(.02) or time.monotonic()>deadline:raise TimeoutError('OUTPUT10_COMMIT_BARRIER_NOT_REACHED')
                    held=json.loads((folder/'output10-held-first.json').read_text());saved=observe(r,s)
                    c.require(saved['invoices']==1 and saved['id']==held['invoice_id'],'OUTPUT10_INDEPENDENT_COMMIT_NOT_VISIBLE')
                    reply['committed_before_kill']=saved
                    target=api_container(r,s)
                    r.save('commit-barrier-c'+str(s['cycle'])+'.json',{'confirmed_before_kill':True,
                        'invoice':{k:saved[k] for k in ('id','number','invoices','linked_entries','gross','status')},
                        'api_container':target,'oneoff_browser_excluded':True})
                    signal_api(r,s,'SIGKILL')
                    r.compose(s,'up','-d','--no-deps','--pull','never','app')
                elif action=='OFF':
                    path_cfg=Path(s['compose']);cfg=json.loads(path_cfg.read_text())
                    cfg['services']['app']['environment']['VINDEX_MATTER_OUTPUTS_ENABLED']='0'
                    path_cfg.write_text(json.dumps(cfg));r.compose(s,'up','-d','--no-deps','--pull','never','app')
                else:r.run(['docker','restart',api_container(r,s)])
                c.require(r.service_ready(s,'app'),'OUTPUT10_RESTART_NOT_READY')
                after={name:r.service_identity(s,name) for name in before}
                c.require(before['app']!=after['app'] and all(before[n]==after[n] for n in before if n!='app'),'OUTPUT10_RESTART_SCOPE')
                reply.update(before=before,after=after,state=observe(r,s))
            elif action=='provider':reply['counts']=dict(counts)
            else:raise ValueError('OUTPUT10_CONTROL_ACTION_REFUSED')
        except Exception as exc:reply={'ok':False,'nonce':request.get('nonce'),'error_type':type(exc).__name__}
        tmp=folder/'output10-response.pending';tmp.write_text(json.dumps(reply));tmp.replace(folder/'output10-response.json')

def copy_evidence(r,s):
    root=Path(s['folder'])/'control';dest=r.RESULTS/('cycle-'+str(s['cycle']));dest.mkdir(exist_ok=True)
    # Explicit synthetic files only. Private session/config/MIME IPC never logs.
    for name in ('browser.json','network.json','file-inspection.json','ingress-progress.json','agent-denial.json','agent-request.json','word.png','draft.png','invoice.png','archive.png','ingress.png','failure.png'):
        source=root/'output10-evidence'/name
        if source.is_file():
            c.require(not source.is_symlink() and source.stat().st_size<5000000,'OUTPUT10_EVIDENCE_REFUSED')
            (dest/name).write_bytes(source.read_bytes())
    # Only finite, content-free records, even on the first failing request.
    diagnostics=root/'output10-agent-diagnostics.jsonl'
    if diagnostics.is_file():
        from scripts.output10_lab.service_diagnostics import write_receipt
        c.require(not diagnostics.is_symlink() and diagnostics.stat().st_size<1000000,'OUTPUT10_DIAGNOSTIC_FILE_REFUSED')
        target=dest/'agent-diagnostics.jsonl'
        for line in diagnostics.read_text(encoding='utf-8').splitlines():
            row=json.loads(line)
            c.require(set(row)=={'request_id','http','cause','events'},'OUTPUT10_DIAGNOSTIC_FIELDS_REFUSED')
            write_receipt(target,row,row['http'])
    p=root/'output10-fixture-proof.json'
    ent=root/'output10-entitlement.json'
    if ent.is_file() and not ent.is_symlink() and ent.stat().st_size<50000:
        (dest/'entitlement.json').write_bytes(ent.read_bytes())
    if p.is_file():(dest/'fixture.json').write_bytes(p.read_bytes())
    p=root/'output10-fixture-failure.json'
    if p.is_file():
        value=json.loads(p.read_text())
        c.require(set(value)=={'phase','http_status','code'},'OUTPUT10_FIXTURE_DIAGNOSTIC_FIELDS')
        (dest/'fixture-failure.json').write_text(json.dumps(value))

def cycle(r,upstream,identity,index):
    if index==2:
        prior=r.RESULTS/'cleanup-c1.json';value=json.loads(prior.read_text())
        c.require(value.get('ok') is True and not any(value.get('remaining',{}).values())
          and not (r.BASE/value['project']).exists() and not (r.BASE/'active.json').exists(),
          'OUTPUT10_C1_CLEANUP_BEFORE_C2_REQUIRED')
        r.save('cycle-order.json',{'c1_cleanup_before_c2_prepare':True,'cleanup_sha256':hashlib.sha256(prior.read_bytes()).hexdigest()})
    s=r.prepare(index,upstream,namespace='s13accept');configure(r,s)
    folder=Path(s['folder'])/'control';(folder/'output10-source.json').write_text(json.dumps(identity))
    stop=threading.Event();thread=None;counts={'creates':0,'reads':0,'sends':0}
    try:
        r.compose(s,'pull','--quiet','db','auth','rest','storage','api-gw',timeout=600)
        path=Path(s['compose']);cfg=json.loads(path.read_text());images=[]
        for name,service in cfg['services'].items():
            image=json.loads(r.run(['docker','image','inspect',service['image']]).stdout)[0]
            images.append({'service':name,'id':image['Id'],'digests':image.get('RepoDigests',[])})
            service['image']=image['Id']
        path.write_text(json.dumps(cfg));r.save('services-c'+str(index)+'.json',{'images':images,'upstream':r.LOCK})
        r.compose(s,'up','-d','--pull','never','db','auth','rest','storage','api-gw');r.verify(s);r.ready(s)
        pg=json.loads(r.compose(s,'exec','-T','db','psql','-U','postgres','-d','postgres','-qAt',
          data="SELECT json_build_object('version',current_setting('server_version'),'system_identifier',(SELECT system_identifier::text FROM pg_control_system()))::text;").stdout.strip())
        c.require(pg['version'].split('.')[0]=='17' and re.fullmatch('[0-9]+',pg['system_identifier']),'OUTPUT10_ACTUAL_PG17_REQUIRED')
        r.save('postgres-c'+str(index)+'.json',{**pg,'cluster':'new own cycle '+str(index)})
        rows=list(schema());r.save('schema-c'+str(index)+'.json',[m for m,_ in rows])
        for meta,text in rows:r.sql(s,text)
        r.sql(s,"NOTIFY pgrst, 'reload schema';")
        c.require(r.service_ready(s,'rest-baseline') and r.service_ready(s,'s13-rest') and r.service_ready(s,'rest'),'OUTPUT10_REST_SCHEMA_PREFLIGHT')
        user=f'{os.getuid()}:{os.getgid()}'
        fixture=r.compose(s,'run','--rm','--no-deps','--user',user,'app','python','-m','scripts.output10_lab.service_fixture',check=False,timeout=120)
        c.require(fixture.returncode==0,'OUTPUT10_REAL_SERVICE_FIXTURE_FAILED')
        ingress_before=observe(r,s);r.save('ingress-before-c'+str(index)+'.json',ingress_before)
        c.require(ingress_before['intake_jobs']==ingress_before['intake_documents']==ingress_before['a_drafts']==[],
                  'OUTPUT10_PRECREATED_A_RESULT')
        r.compose(s,'up','-d','--pull','never','app');c.require(r.service_ready(s,'app'),'OUTPUT10_APP_NOT_READY')
        ocr={'version':r.compose(s,'exec','-T','app','tesseract','--version').stdout.splitlines()[:1],
             'languages':r.compose(s,'exec','-T','app','tesseract','--list-langs').stdout.splitlines()}
        c.require(any(x.strip()=='eng' for x in ocr['languages']),'OUTPUT10_ACTUAL_OCR_LANGUAGE_MISSING')
        r.save('ocr-c'+str(index)+'.json',ocr)
        thread=threading.Thread(target=controller,args=(r,s,stop,counts),daemon=True)
        r.output10_threads_stopped=False;thread.start()
        result=r.compose(s,'run','--rm','--no-deps','--user',user,'-e','PLAYWRIGHT_BROWSERS_PATH=/opt/s13-browser-binaries',
            'app','/opt/s13-browser/bin/python','-m','scripts.output10_lab.service_browser',check=False,timeout=600)
        r.save('browser-process-c'+str(index)+'.json',process_diagnostic(result))
        c.require(result.returncode==0,'OUTPUT10_BROWSER_ACCEPTANCE_FAILED')
        from scripts.output10_lab.service_diagnostics import validate_agent_evidence
        r.save('agent-witness-c'+str(index)+'.json',validate_agent_evidence(folder))
        inspected=r.compose(s,'run','--rm','--no-deps','app','python','-m','scripts.output10_lab.service_files',check=False,timeout=40)
        c.require(inspected.returncode==0,'OUTPUT10_INDEPENDENT_FILE_INSPECTION_FAILED')
        c.require(json.loads((folder/'output10-evidence/file-inspection.json').read_text())['status']=='PASS','OUTPUT10_FILE_INSPECTION_NOT_EXECUTED')
        proof=json.loads((folder/'output10-evidence/browser.json').read_text())
        final=observe(r,s);final['ingress_before']=ingress_before
        witness=folder/'output10-ingress-witness.jsonl'
        c.require(witness.is_file(),'OUTPUT10_INTAKE_WITNESS_MISSING')
        final['ingress_witness']=[json.loads(x) for x in witness.read_text().splitlines()]
        r.save('ingress-after-c'+str(index)+'.json',final)
        c.require(final['orphan_entries']==0 and final['approvals']==1,'OUTPUT10_APPROVAL_ORPHAN_OR_AUDIT')
        c.require(counts=={'creates':1,'reads':1,'sends':0},'OUTPUT10_PROVIDER_COUNTS')
        accepted=c.verdict(proof,final,identity);r.save('acceptance-c'+str(index)+'.json',accepted)
        return accepted
    finally:
        stop.set()
        if thread:
            thread.join(60);r.output10_threads_stopped=not thread.is_alive()
            c.require(r.output10_threads_stopped,'OUTPUT10_CONTROLLER_NOT_STOPPED')
        try:copy_evidence(r,s)
        finally:
            clean=r.cleanup(s)
            c.require(clean and not Path(s['folder']).exists(),'OUTPUT10_OWNED_CLEANUP_FAILED')
            (r.BASE/'active.json').unlink(missing_ok=True)

def cleanup(r):
    c.require(getattr(r,'output10_threads_stopped',True),'OUTPUT10_CONTROLLER_STILL_RUNNING')
    active=r.BASE/'active.json'
    if active.exists():
        s=json.loads(active.read_text());cycle_id=s.get('cycle')
        c.require(cycle_id in (1,2),'OUTPUT10_CLEANUP_CYCLE')
        expected=f"s13accept-{os.environ['GITHUB_RUN_ID']}-{os.environ['GITHUB_RUN_ATTEMPT']}-lab-c{cycle_id}"
        c.require(s['project']==expected and Path(s['folder']).resolve()==r.BASE/expected
            and Path(s['compose']).resolve()==r.BASE/expected/'compose.json','OUTPUT10_CLEANUP_OWNERSHIP')
        c.require(r.cleanup(s) and not Path(s['folder']).exists(),'OUTPUT10_CLEANUP_FAILED');active.unlink()
    image=r.run(['docker','image','inspect',r.app_tag()],check=False)
    if image.returncode==0:
        c.require(json.loads(image.stdout)[0]['Config']['Labels'].get('vindex.r13.run')==os.environ['GITHUB_RUN_ID']+'-'+os.environ['GITHUB_RUN_ATTEMPT'],'OUTPUT10_IMAGE_OWNERSHIP')
        r.run(['docker','image','rm',r.app_tag()])
    private_gone=all(not (r.BASE/f"s13accept-{os.environ['GITHUB_RUN_ID']}-{os.environ['GITHUB_RUN_ATTEMPT']}-lab-c{index}").exists() for index in (1,2))
    c.require(private_gone,'OUTPUT10_PRIVATE_DIRECTORY_REMAINS')
    r.save('output10-cleanup.json',{'ok':True,'private_cycle_directories_removed':True,'scope':'only exact owned c1/c2 containers, networks, volumes, private control and build image'})

def main():
    p=argparse.ArgumentParser();p.add_argument('action',choices=('preflight','run','cleanup','verdict'));p.add_argument('--head',required=True);p.add_argument('--base',required=True);a=p.parse_args()
    identity=c.preflight(a.head,a.base)
    if a.action=='preflight':print('OUTPUT10_SOURCE '+json.dumps(identity));return 0
    base=Path(os.environ['RUNNER_TEMP'])/('vindex-output10-'+os.environ['GITHUB_RUN_ID']+'-'+os.environ['GITHUB_RUN_ATTEMPT'])
    if a.action=='verdict':
        data=json.loads((base/'results/output10-result.json').read_text());clean=json.loads((base/'results/output10-cleanup.json').read_text())
        c.require(data['source']==identity and data['status']=='PASS' and data['cycles']==[1,2] and clean['ok']
            and clean.get('private_cycle_directories_removed') is True,'OUTPUT10_TWO_EXECUTED_CYCLES_REQUIRED')
        from scripts.output10_lab.service_ingress_contract import pair
        pair(base/'results',identity)
        print('OUTPUT10_TWO_REAL_SERVICE_CYCLES_AND_CLEANUP_PASS');return 0
    if a.action=='run':c.require(not base.exists(),'OUTPUT10_REUSE_REFUSED');base.mkdir()
    else:c.require(base.is_dir(),'OUTPUT10_NO_OWNED_RUN')
    from scripts.night01_b4.runner import load_lab
    r=load_lab(base)
    if a.action=='cleanup':cleanup(r);return 0
    code=2;cycles=[];phase='TOOLING';old=signal.getsignal(signal.SIGTERM)
    signal.signal(signal.SIGTERM,lambda *_:(_ for _ in ()).throw(SystemExit(143)))
    try:
        r.save('source.json',identity);r.run(['docker','version']);r.run(['docker','compose','version'])
        from scripts.r13_ci_lab.s13_acceptance import build
        phase='UPSTREAM_DOWNLOAD';upstream=r.download()
        phase='APP_BUILD';build(r)
        for index in (1,2):
            phase=f'SERVICE_CYCLE_{index}';cycle(r,upstream,identity,index);cycles.append(index)
        phase='FINAL_SOURCE_CHECK'
        from scripts.output10_lab.service_ingress_contract import pair
        pair(r.RESULTS,identity)
        c.require(c.preflight(a.head,a.base)==identity,'OUTPUT10_SOURCE_DRIFT');code=0
    except Exception as exc:
        from scripts.output10_lab.service_preparation import failure
        r.save('output10-failure.json',failure(exc,phase,r.LOCK))
    finally:
        try:cleanup(r)
        except Exception as exc:code=4;r.save('output10-cleanup.json',{'ok':False,'class':type(exc).__name__})
        signal.signal(signal.SIGTERM,old)
        r.save('output10-result.json',{'status':'PASS' if code==0 and cycles==[1,2] else 'NOT_PASSED','source':identity,'cycles':cycles,'exit':code})
        names=['source.json','output10-result.json','output10-cleanup.json','output10-failure.json','cycle-order.json']
        for index in (1,2):
            names.extend(f'{stem}-c{index}.json' for stem in ('schema','services','postgres','acceptance','cleanup','target','readiness','browser-process','commit-barrier','ingress-before','ingress-after','ocr','agent-witness'))
            names.extend(f'cycle-{index}/{name}' for name in ('browser.json','file-inspection.json','ingress-progress.json','agent-denial.json','agent-request.json','agent-diagnostics.jsonl','fixture.json','fixture-failure.json','entitlement.json','word.png','draft.png','invoice.png','archive.png','ingress.png','failure.png'))
        for name in names:
            path=r.RESULTS/name
            if path.is_file() and not path.is_symlink() and path.stat().st_size<5000000:
                # Never include private config/session, command stderr or a
                # discovered evidence filename merely because it ends in JSON.
                print('OUTPUT10_EVIDENCE '+path.relative_to(r.RESULTS).as_posix()+' '+base64.b64encode(path.read_bytes()).decode())
    return code

if __name__=='__main__':raise SystemExit(main())
