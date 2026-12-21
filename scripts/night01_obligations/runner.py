"""#9 acceptance reusing the approved r13/B4 Docker ownership and cleanup."""
import argparse,json,os,re,signal,threading
from pathlib import Path
from scripts.night01_obligations import contract as c
from scripts.night01_b4 import runner as life

OBSERVE="""BEGIN READ ONLY;
SELECT json_build_object(
 'reminder_rows',(SELECT count(*) FROM audit_immutable WHERE action='obaveza_podsetnik_izabran'),
 'first_choice',(SELECT id::text FROM audit_immutable WHERE action='obaveza_podsetnik_izabran' ORDER BY seq LIMIT 1),
 'cancelled_choice',(SELECT id::text FROM audit_immutable WHERE action='obaveza_podsetnik_izabran' ORDER BY seq DESC LIMIT 1),
 'same_matter',NOT EXISTS(SELECT FROM audit_immutable a JOIN rocista h ON a.resource_id='rociste:'||h.id::text JOIN predmeti p ON p.id=h.predmet_id WHERE a.action='obaveza_podsetnik_izabran' AND p.naziv<>'SYNTHETIC B4 A'),
 'foreign_unchanged',EXISTS(SELECT FROM predmeti WHERE naziv='SYNTHETIC B4 B' AND opis='FOREIGN MATTER UNCHANGED') AND NOT EXISTS(SELECT FROM audit_immutable a JOIN predmeti p ON p.user_id=a.user_id WHERE a.action='obaveza_podsetnik_izabran' AND p.naziv='SYNTHETIC B4 B'),
 'old_status',(SELECT status FROM rocista WHERE sud='SYNTHETIC #9 COURT'),
 'new_status',(SELECT status FROM rocista WHERE sud='SYNTHETIC #9 REPLACEMENT'),
 'replacement_id',(SELECT id::text FROM rocista WHERE sud='SYNTHETIC #9 REPLACEMENT')
)::text;
COMMIT;"""

def folder():return Path(os.environ['RUNNER_TEMP'])/('vindex-night01-obligations-'+os.environ['GITHUB_RUN_ID']+'-'+os.environ['GITHUB_RUN_ATTEMPT'])

def schema():
    yield from life.c.schema()
    import hashlib
    # Baseline090 deliberately selects only events declarations. This flow also
    # uses the canonical audit writer over REST, so include whole090 after043.
    for prefix in ('005_','043_','081_','090_','126_','127_','129_'):
        paths=list((c.ROOT/'migrations').glob(prefix+'*.sql'));c.require(len(paths)==1,'OB_SCHEMA_SOURCE_AMBIGUOUS')
        p=paths[0];raw=life.c.git(c.ROOT,'cat-file','blob','HEAD:'+p.relative_to(c.ROOT).as_posix(),raw=True)
        yield {'path':p.relative_to(c.ROOT).as_posix(),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'selection':'existing complete canonical Git blob, disposable LAB only'},raw.decode('utf-8')

def observe(r,s):
    r.verify(s)
    return json.loads(r.compose(s,'exec','-T','db','psql','-U','postgres','-d','postgres','-qAt','-v','ON_ERROR_STOP=1',data=OBSERVE,timeout=25).stdout.strip())

def control(r,s,stop):
    directory=Path(s['folder'])/'control'
    while not stop.wait(.05):
        request=directory/'b4-request.json'
        if not request.exists():continue
        try:
            q=json.loads(request.read_text());request.unlink()
            c.require(set(q)=={'action','nonce'} and re.fullmatch('[a-f0-9]{32}',q['nonce']) is not None,'OB_CONTROL_INVALID')
            if q['action']=='snapshot':reply={'ok':True,'nonce':q['nonce'],'state':observe(r,s)}
            elif q['action'] in ('restart-app','OFF'):
                before={name:r.service_identity(s,name) for name in ('app','db','auth','rest','storage')};r.verify(s)
                if q['action']=='OFF':
                    p=Path(s['compose']);value=json.loads(p.read_text());value['services']['app']['environment']['VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED']='0';p.write_text(json.dumps(value))
                    r.compose(s,'up','-d','--no-deps','--pull','never','app')
                else:r.compose(s,'restart','app')
                c.require(r.service_ready(s,'app'),'OB_RESTART_NOT_READY')
                after={name:r.service_identity(s,name) for name in before}
                c.require(before['app']!=after['app'] and all(before[k]==after[k] for k in before if k!='app'),'OB_RESTART_SCOPE_MISMATCH')
                reply={'ok':True,'nonce':q['nonce'],'state':observe(r,s),'before':before,'after':after}
            else:raise ValueError('OB_CONTROL_ACTION_REFUSED')
        except Exception as e:reply={'ok':False,'type':type(e).__name__}
        pending=directory/'b4-response.pending';pending.write_text(json.dumps(reply));pending.replace(directory/'b4-response.json')

def execute(r,source):
    from scripts.r13_ci_lab.s13_acceptance import build
    rows=list(schema());r.save('source.json',{**source,'schema':[m for m,_ in rows],'upstream_lock':r.LOCK,
        'auth':'REAL_GOTRUE','transport':'REAL_POSTGREST','runner':'ubuntu-24.04 standard','added_cost':0})
    upstream=r.download();build(r);s=r.prepare(1,upstream,namespace='s13accept');life.configure(r,s)
    p=Path(s['compose']);d=json.loads(p.read_text());d['services']['app']['command']=['python','-m','scripts.night01_obligations.app']
    d['services']['app']['environment'].update(R13_S13_ACCEPTANCE='1',R13_NIGHT01_OBLIGATIONS='1',VINDEX_EMAIL_PODSETNICI_PAUZA='1')
    p.write_text(json.dumps(d));control_dir=Path(s['folder'])/'control';(control_dir/'b4-source.json').write_text(json.dumps(source))
    stop=threading.Event();thread=None;r.b4_threads_stopped=True
    try:
        r.compose(s,'pull','--quiet','db','auth','rest','storage','api-gw',timeout=600)
        versions=[];d=json.loads(p.read_text())
        for name,v in d['services'].items():
            image=json.loads(r.run(['docker','image','inspect',v['image']]).stdout)[0];versions.append({'service':name,'id':image['Id'],'digests':image.get('RepoDigests',[])});v['image']=image['Id']
        p.write_text(json.dumps(d));r.save('ob-services.json',{'images':versions})
        r.compose(s,'up','-d','--pull','never','db','auth','rest','storage','api-gw');r.verify(s);r.ready(s)
        for m,text in rows:r.sql(s,text)
        r.sql(s,"NOTIFY pgrst, 'reload schema';")
        c.require(r.service_ready(s,'rest-baseline'),'OB_POSTGREST_NOT_READY')
        user=f'{os.getuid()}:{os.getgid()}'
        result=r.compose(s,'run','--rm','--no-deps','--user',user,'app','python','-m','scripts.night01_obligations.fixture',check=False,timeout=90)
        r.save('ob-fixture.json',life.fixture_diagnostic(control_dir,result.returncode))
        c.require(result.returncode==0,'OB_FIXTURE_FAILED')
        r.compose(s,'up','-d','--pull','never','app');c.require(r.service_ready(s,'app'),'OB_APP_NOT_READY')
        thread=threading.Thread(target=control,args=(r,s,stop),daemon=True);r.b4_threads_stopped=False;thread.start()
        result=r.compose(s,'run','--rm','--no-deps','--user',user,'-e','PLAYWRIGHT_BROWSERS_PATH=/opt/s13-browser-binaries',
            'app','/opt/s13-browser/bin/python','-m','scripts.night01_obligations.browser',check=False,timeout=420)
        c.require(result.returncode==0,'OB_BROWSER_FAILED')
        proof=json.loads((control_dir/'b4-evidence/browser.json').read_text());c.require(c.identity()==source,'OB_SOURCE_DRIFT')
        r.save('ob-acceptance.json',c.accept(proof,observe(r,s),source))
    finally:
        stop.set()
        if thread:thread.join(55);r.b4_threads_stopped=not thread.is_alive();c.require(r.b4_threads_stopped,'OB_CONTROLLER_STILL_RUNNING')
        for name in ('browser.json','network.json','saved.png','reopened.png','postponed.png','off.png','failure.png'):
            f=control_dir/'b4-evidence'/name
            if f.is_file():c.require(not f.is_symlink() and f.stat().st_size<10000000,'OB_UNSAFE_EXPORT');(r.RESULTS/('ob-'+name)).write_bytes(f.read_bytes())

def main():
    parser=argparse.ArgumentParser();parser.add_argument('action',choices=('preflight','run','cleanup','verdict'));action=parser.parse_args().action
    source=c.preflight()
    if action=='preflight':print('OB_SOURCE '+json.dumps(source));return 0
    base=folder();c.require(not base.is_symlink(),'OB_NAMESPACE_REFUSED')
    if action=='verdict':
        results=base/'results';proof=json.loads((results/'ob-acceptance.json').read_text());result=json.loads((results/'ob-result.json').read_text());clean=json.loads((results/'b4-cleanup.json').read_text())
        c.require(proof['source']==source and result['source']==source and proof['status']=='PASS' and result['exit']==0 and result['executed'] and clean['ok'],'OB_EXECUTED_PASS_AND_CLEANUP_REQUIRED')
        print('OB_REAL_SERVICES_AND_CLEANUP_PASS');return 0
    if action=='run':c.require(not base.exists(),'OB_REUSE_REFUSED');base.mkdir()
    else:c.require(base.is_dir(),'OB_NO_RUN_TO_CLEAN')
    r=life.load_lab(base);code=2;old=signal.getsignal(signal.SIGTERM);signal.signal(signal.SIGTERM,lambda *_:(_ for _ in ()).throw(SystemExit(143)))
    try:
        if action=='cleanup':code=0 if life.cleanup(r) else 4
        else:execute(r,source);code=0
    except Exception as exc:r.save('ob-failure.json',{'type':type(exc).__name__,'code':str(exc) if re.fullmatch('OB_[A-Z0-9_]+',str(exc)) else 'OB_EXECUTION_FAILED'})
    finally:
        if action=='run':
            try:c.require(getattr(r,'b4_threads_stopped',True),'OB_CONTROLLER_STILL_RUNNING');clean=life.cleanup(r)
            except Exception:clean=False;r.save('b4-cleanup.json',{'ok':False})
            if not clean and code==0:code=4
            r.save('ob-result.json',{'exit':code,'executed':True,'source':source,'cleanup_ok':clean})
        signal.signal(signal.SIGTERM,old)
        original=life.EXPORT
        try:life.EXPORT=('source.json','ob-services.json','ob-fixture.json','ob-acceptance.json','ob-result.json','ob-failure.json','b4-cleanup.json','cleanup-c1.json','ob-browser.json','ob-network.json','ob-saved.png','ob-reopened.png','ob-postponed.png','ob-off.png','ob-failure.png');life.export(r.RESULTS)
        finally:life.EXPORT=original
    return code

if __name__=='__main__':raise SystemExit(main())
