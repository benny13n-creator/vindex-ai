"""One CI-only B4 cycle using existing r13 owned resources, never production."""
import argparse,base64,hashlib,json,os,re,signal,sys,threading
from pathlib import Path
from scripts.night01_b4 import contract as c

OBSERVE="""BEGIN READ ONLY;
SET LOCAL statement_timeout='10s';
SELECT json_build_object(
 'field_decisions',(SELECT count(*) FROM public.intake_field_applications),
 'linked_results',(SELECT count(*) FROM public.predmet_dokumenti),
 'job_count',(SELECT count(*) FROM public.intake_jobs),
 'unconfirmed_calendar_dates',(SELECT count(*) FROM public.predmet_hronologija WHERE vrsta='rok' AND datum_iso IS NOT NULL),
 'fields',coalesce((SELECT json_build_object('broj_predmeta',p.broj_predmeta,'tuzilac',p.tuzilac,'tuzeni',p.tuzeni,'sud_naziv',p.sud_naziv,'vrednost_spora',p.vrednost_spora::text) FROM public.predmeti p WHERE p.naziv='SYNTHETIC B4 A'),'{}'::json),
 'manual_note_preserved',EXISTS(SELECT FROM public.predmeti WHERE naziv='SYNTHETIC B4 A' AND opis='MANUAL NOTE MUST REMAIN'),
 'foreign_unchanged',EXISTS(SELECT FROM public.predmeti WHERE naziv='SYNTHETIC B4 B' AND opis='FOREIGN MATTER UNCHANGED' AND broj_predmeta IS NULL),
 'jobs',(SELECT coalesce(json_agg(json_build_object('id',id,'owner',uploaded_by,'hash',content_sha256,'language',ocr_language,'state',status,'linked',assimilation_complete)),'[]'::json) FROM public.intake_jobs),
 'documents',(SELECT coalesce(json_agg(json_build_object('id',id,'job',source_intake_job_id,'matter',predmet_id,'owner',user_id,'status',status)),'[]'::json) FROM public.predmet_dokumenti),
 'decisions',(SELECT coalesce(json_agg(json_build_object('id',id,'job',job_id,'matter',predmet_id,'actor',actor_id)),'[]'::json) FROM public.intake_field_applications),
 'RLS',(SELECT json_agg(json_build_object('table',relname,'enabled',relrowsecurity)) FROM pg_class WHERE oid IN ('public.predmeti'::regclass,'public.intake_field_applications'::regclass,'public.intake_drafts'::regclass))
)::text;
COMMIT;"""

def source():
    env=os.environ
    name=env.get('GITHUB_EVENT_PATH')
    c.require(isinstance(name,str) and Path(name).is_file(),'B4_EVENT_FILE_REQUIRED')
    event=json.loads(Path(name).read_text(encoding='utf-8'))
    c.require(isinstance(event,dict),'B4_EVENT_OBJECT_REQUIRED')
    return c.preflight(c.ROOT,env,event,platform=sys.platform,version=sys.version_info,euid=os.geteuid() if hasattr(os,'geteuid') else -1,
        os_release=Path('/etc/os-release').read_text(encoding='utf-8') if Path('/etc/os-release').is_file() else '')

def base():
    return Path(os.environ['RUNNER_TEMP'])/('vindex-night01-b4-'+os.environ['GITHUB_RUN_ID']+'-'+os.environ['GITHUB_RUN_ATTEMPT'])

def load_lab(folder):
    # Original module creates its default result directory only within our own
    # already admitted namespace, never an arbitrary existing workspace.
    old=os.environ['RUNNER_TEMP'];os.environ['RUNNER_TEMP']=str(folder)
    sys.path.insert(0,str(c.ROOT/'scripts/r13_ci_lab'))
    try:from scripts.r13_ci_lab import runner as r
    finally:os.environ['RUNNER_TEMP']=old
    r.BASE=folder;r.RESULTS=folder/'results';r.RESULTS.mkdir(exist_ok=True)
    return r

def configure(r,s):
    p=Path(s['compose']);d=json.loads(p.read_text());a=d['services']['app']
    a['environment'].update(R13_NIGHT01_B4='1',VINDEX_V2_NG_PRIMARY_ENABLED='1',VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED='1',
       VINDEX_BENI_ENABLED='0',VINDEX_BENI_OFFICE_ENABLED='0',VINDEX_MAILBOX_ENABLED='0',VINDEX_MAILBOX_POLL_ENABLED='0',HOME='/tmp')
    a['command']=['python','-m','scripts.night01_b4.app']
    d['services']['auth']['environment']['GOTRUE_JWT_EXP']='3600'
    for v in d['services'].values():v.pop('ports',None)
    p.write_text(json.dumps(d));p.chmod(0o600)

def observe(r,s):
    r.verify(s)
    p=r.compose(s,'exec','-T','db','psql','-U','postgres','-d','postgres','-qAt','-v','ON_ERROR_STOP=1',data=OBSERVE,timeout=25)
    return json.loads(p.stdout.strip())

def controller(r,s,stop):
    control=Path(s['folder'])/'control'
    while not stop.wait(.05):
        p=control/'b4-request.json'
        if not p.exists():continue
        try:
            q=json.loads(p.read_text());p.unlink()
            c.require(set(q)=={'action','nonce'} and re.fullmatch('[a-f0-9]{32}',q['nonce']) is not None,'B4_CONTROL_INVALID')
            if q['action']=='snapshot':out={'ok':True,'nonce':q['nonce'],'state':observe(r,s)}
            elif q['action']=='restart-app':
                before={k:r.service_identity(s,k) for k in ['app','db','auth','rest','storage']}
                r.verify(s);r.compose(s,'restart','app');c.require(r.service_ready(s,'app'),'B4_RESTART_NOT_READY')
                after={k:r.service_identity(s,k) for k in before}
                c.require(before['app']!=after['app'] and all(before[k]==after[k] for k in before if k!='app'),'B4_RESTART_SCOPE_MISMATCH')
                out={'ok':True,'nonce':q['nonce'],'before':before,'after':after,'state':observe(r,s)}
            else:raise ValueError('B4_CONTROL_ACTION_REFUSED')
        except Exception as e:out={'ok':False,'type':type(e).__name__}
        tmp=control/'b4-response.pending';tmp.write_text(json.dumps(out));tmp.replace(control/'b4-response.json')

def cleanup(r):
    active=r.BASE/'active.json';ok=True
    if active.exists():
        s=json.loads(active.read_text());expected='s13accept-'+os.environ['GITHUB_RUN_ID']+'-'+os.environ['GITHUB_RUN_ATTEMPT']+'-lab-c1'
        c.require(s['project']==expected and Path(s['folder']).resolve()==(r.BASE/expected).resolve()
          and Path(s['compose']).resolve()==(r.BASE/expected/'compose.json').resolve(),'B4_CLEANUP_OWNERSHIP_MISMATCH')
        ok=r.cleanup(s)
        if ok:active.unlink()
    image=r.run(['docker','image','inspect',r.app_tag()],check=False)
    if image.returncode==0:
        c.require(json.loads(image.stdout)[0]['Config']['Labels'].get('vindex.r13.run')==os.environ['GITHUB_RUN_ID']+'-'+os.environ['GITHUB_RUN_ATTEMPT'],'B4_IMAGE_OWNER_MISMATCH')
        ok=r.run(['docker','image','rm',r.app_tag()],check=False).returncode==0 and ok
    r.save('b4-cleanup.json',{'ok':ok,'scope':'exact original r13 labels/project/volumes/image; never prune or existing DB'})
    return ok

def fixture_diagnostic(control,exit_code):
    # Only the fixed schema below is exported. Never copy child stderr, bodies,
    # private session files or arbitrary JSON fields into public CI evidence.
    from scripts.night01_b4.fixture_contract import STAGES,CODES
    fallback={'ok':False,'stage':'BOOTSTRAP','status':None,'code':'PROCESS_EXIT','completed':[]}
    path=Path(control)/'b4-fixture-result.json'
    if not path.exists():return {**fallback,'exit':exit_code}
    if path.is_symlink() or not path.is_file() or path.stat().st_size>16384:
        return {**fallback,'code':'DIAGNOSTIC_INVALID','exit':exit_code}
    try:
        d=json.loads(path.read_text(encoding='utf-8'))
        c.require(set(d)=={'ok','stage','status','code','completed'},'B4_DIAGNOSTIC_SHAPE')
        c.require(type(d['ok']) is bool and d['stage'] in (*STAGES,'BOOTSTRAP','COMPLETE') and d['code'] in CODES,'B4_DIAGNOSTIC_ENUM')
        c.require(d['status'] is None or type(d['status']) is int and 100<=d['status']<=599,'B4_DIAGNOSTIC_STATUS')
        c.require(isinstance(d['completed'],list) and d['completed']==list(STAGES[:len(d['completed'])]),'B4_DIAGNOSTIC_ORDER')
        if d['ok']:c.require(d['stage']=='COMPLETE' and d['code']=='OK' and d['status'] in (200,201) and d['completed']==list(STAGES) and exit_code==0,'B4_DIAGNOSTIC_FALSE_SUCCESS')
    except (ValueError,TypeError,KeyError):return {**fallback,'code':'DIAGNOSTIC_INVALID','exit':exit_code}
    return {**d,'exit':exit_code}


def execute(r,checked):
    from scripts.r13_ci_lab.s13_acceptance import build
    rows=list(c.schema());r.save('source.json',{**checked,'schema':[x for x,_ in rows],
       'upstream_lock':r.LOCK,'scope':'B4_ONLY','runner':'ubuntu-24.04 standard','new_paid_resources':0,'public_standard_runner_only':True})
    upstream=r.download();build(r)
    s=r.prepare(1,upstream,namespace='s13accept');configure(r,s)
    (Path(s['folder'])/'control'/'b4-source.json').write_text(json.dumps(checked))
    stop=threading.Event();thread=None;r.b4_threads_stopped=True
    try:
        r.compose(s,'pull','--quiet','db','auth','rest','storage','api-gw',timeout=600)
        path=Path(s['compose']);conf=json.loads(path.read_text());versions=[]
        for name,v in conf['services'].items():
            image=json.loads(r.run(['docker','image','inspect',v['image']]).stdout)[0]
            versions.append({'service':name,'declared':v['image'],'id':image['Id'],'digests':image.get('RepoDigests',[])});v['image']=image['Id']
        path.write_text(json.dumps(conf));r.save('b4-services.json',{'images':versions,'upstream_commit':r.LOCK['upstream_commit']})
        r.compose(s,'up','-d','--pull','never','db','auth','rest','storage','api-gw');r.verify(s);r.ready(s)
        for m,text in rows:r.sql(s,text)
        r.sql(s,"NOTIFY pgrst, 'reload schema';")
        c.require(r.service_ready(s,'rest-baseline'),'B4_POSTGREST_NOT_READY')
        user=f'{os.getuid()}:{os.getgid()}'
        fixture=r.compose(s,'run','--rm','--no-deps','--user',user,'app','python','-m','scripts.night01_b4.fixture',check=False,timeout=90)
        fixture_result=fixture_diagnostic(Path(s['folder'])/'control',fixture.returncode)
        r.save('b4-fixture-result.json',fixture_result)
        c.require(fixture.returncode==0 and fixture_result['ok'] is True,'B4_REAL_FIXTURE_FAILED')
        r.save('b4-before.json',observe(r,s))
        r.compose(s,'up','-d','--pull','never','app');c.require(r.service_ready(s,'app'),'B4_APP_NOT_READY')
        r.save('b4-local-ocr.json',{'version':r.compose(s,'exec','-T','app','tesseract','--version').stdout.splitlines()[:1],
           'languages':r.compose(s,'exec','-T','app','tesseract','--list-langs').stdout.splitlines()})
        thread=threading.Thread(target=controller,args=(r,s,stop),daemon=True);r.b4_threads_stopped=False;thread.start()
        result=r.compose(s,'run','--rm','--no-deps','--user',user,'-e','PLAYWRIGHT_BROWSERS_PATH=/opt/s13-browser-binaries',
           'app','/opt/s13-browser/bin/python','-m','scripts.night01_b4.browser',check=False,timeout=420)
        c.require(result.returncode==0,'B4_REAL_BROWSER_FAILED')
        proof=json.loads((Path(s['folder'])/'control/b4-evidence/browser.json').read_text());observed=observe(r,s)
        c.require(observed['manual_note_preserved'] and observed['foreign_unchanged'] and all(x['enabled'] for x in observed['RLS']),'B4_CANONICAL_STATE_OR_RLS_CHANGED')
        c.require(c.identity(c.ROOT,os.environ,json.loads(Path(os.environ['GITHUB_EVENT_PATH']).read_text()))==checked,'B4_SOURCE_DRIFT')
        r.save('b4-acceptance.json',c.accept(proof,observed,checked))
    finally:
        stop.set()
        if thread:
            thread.join(55);r.b4_threads_stopped=not thread.is_alive();c.require(r.b4_threads_stopped,'B4_CONTROLLER_NOT_STOPPED')
        output=Path(s['folder'])/'control/b4-evidence'
        for name in ['browser.json','network.json','s13-egress.jsonl.json','b4-adapters.jsonl.json','fields.png','source-page.png','poor-scan.png','summons.png','reopened.png','failure.png']:
            p=output/name
            if p.is_file():
                c.require(not p.is_symlink() and p.stat().st_size<10000000,'B4_UNSAFE_EXPORT')
                (r.RESULTS/('b4-'+name)).write_bytes(p.read_bytes())

EXPORT=('b4-fixture-result.json','source.json','s13-build.json','b4-services.json','b4-before.json','b4-local-ocr.json','b4-acceptance.json','b4-browser.json','b4-network.json','b4-result.json','b4-failure.json','b4-cleanup.json','b4-s13-egress.jsonl.json','b4-b4-adapters.jsonl.json','cleanup-c1.json','b4-fields.png','b4-source-page.png','b4-poor-scan.png','b4-summons.png','b4-reopened.png','b4-failure.png')
def export(folder):
    for name in EXPORT:
        p=folder/name
        if p.is_file():
            data=p.read_bytes();c.require(not p.is_symlink() and len(data)<10000000,'B4_UNSAFE_EXPORT')
            print('B4_EVIDENCE '+json.dumps({'file':name,'sha256':hashlib.sha256(data).hexdigest(),'data':json.loads(data) if name.endswith('.json') else base64.b64encode(data).decode()}),flush=True)

def verdict(folder,source):
    r=json.loads((folder/'b4-result.json').read_text());clean=json.loads((folder/'b4-cleanup.json').read_text());proof=json.loads((folder/'b4-acceptance.json').read_text())
    c.require(r.get('source')==source and proof.get('source')==source,'B4_VERDICT_SOURCE_MISMATCH')
    c.require(r.get('exit')==0 and r.get('executed') is True and clean.get('ok') is True and proof.get('status')=='PASS','B4_EXECUTED_ACCEPTANCE_AND_CLEANUP_REQUIRED')

def main():
    ap=argparse.ArgumentParser();ap.add_argument('action',choices=['preflight','run','cleanup','verdict']);action=ap.parse_args().action
    checked=source()
    if action=='preflight':print('B4_SOURCE_ADMITTED '+json.dumps(checked));return 0
    folder=base();c.require(not folder.is_symlink(),'B4_NAMESPACE_SYMLINK_REFUSED')
    if action=='verdict':verdict(folder/'results',checked);print('B4_EXECUTED_AND_CLEANED_PASS');return 0
    if action=='cleanup' and not folder.exists():raise ValueError('B4_NO_EXECUTION_TO_CLEAN')
    if action=='run':c.require(not folder.exists(),'B4_EXISTING_EXECUTION_REFUSED');folder.mkdir()
    r=load_lab(folder);code=2;old=signal.getsignal(signal.SIGTERM);signal.signal(signal.SIGTERM,lambda *_:(_ for _ in ()).throw(SystemExit(143)))
    try:
        if action=='cleanup':code=0 if cleanup(r) else 4
        else:execute(r,checked);code=0
    except Exception as e:
        text=str(e);r.save('b4-failure.json',{'type':type(e).__name__,'code':text if re.fullmatch('B4_[A-Z0-9_]+',text) else 'B4_EXECUTION_FAILED'})
    finally:
        if action=='run':
            try:
                c.require(getattr(r,'b4_threads_stopped',True),'B4_CONTROLLER_STILL_RUNNING_NO_DELETE');clean=cleanup(r)
            except Exception:clean=False;r.save('b4-cleanup.json',{'ok':False,'reason':'B4_CLEANUP_UNCONFIRMED'})
            if not clean and code==0:code=4
            r.save('b4-result.json',{'exit':code,'executed':True,'cleanup_ok':clean,'acceptance':'PASS' if code==0 else 'NOT_PASSED','source':checked})
        signal.signal(signal.SIGTERM,old);export(r.RESULTS)
    return code
if __name__=='__main__':raise SystemExit(main())
