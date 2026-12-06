"""Existing normal web + scoped read controller + actual V2 browser."""
import base64,json,os,secrets,socket,subprocess,sys,time
from pathlib import Path
from tempfile import TemporaryDirectory
import httpx
from scripts.beni_office_lab.ipc import readline
from scripts.beni_office_lab.isolation_observer import row_changes


def qualify(c,rows,recovered,db_snapshot,received,ctx,*,notice_id=None):
    row=rows['A'];saved=recovered;source=saved['data']['source_id']
    before_jobs=c.execute('SELECT id,to_jsonb(j) FROM intake_jobs j ORDER BY id').fetchall()
    credits=c.execute('SELECT user_id,credits_remaining FROM user_credits ORDER BY user_id').fetchall()
    calls={k:len(v) for k,v in received.items()}
    with TemporaryDirectory(prefix='s04-ui-',dir='/tmp') as temp:
        with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        env={k:os.environ[k] for k in ('PATH','PYTHONPATH','PYTHONUNBUFFERED','TIKTOKEN_CACHE_DIR') if k in os.environ}
        env.update(SUPABASE_URL='http://api-gw:8000',SUPABASE_SERVICE_KEY=ctx['admin_key'],SUPABASE_ANON_KEY=ctx['anon'],
            VINDEX_BENI_OFFICE_ENABLED='0',VINDEX_BENI_OFFICE_READ_ORIGIN=ctx['urls']['A'],VINDEX_V2_NG_PRIMARY_ENABLED='1',
            VINDEX_MAILBOX_ENABLED='0',VINDEX_MAILBOX_POLL_ENABLED='0',PYTHON_DOTENV_DISABLED='1',
            FOUNDER_EMAILS='no-founder@example.invalid',FIELD_ENCRYPTION_KEY=base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(),OPENAI_API_KEY='ci-disabled',PINECONE_API_KEY='ci-disabled',
            PINECONE_HOST='http://127.0.0.1:9',R13_CI_LAB='1',S04_WEB_PORT=str(port))
        if notice_id:env['VINDEX_BENI_OFFICE_NOTICES_PROXY_ENABLED']='1'
        log=open(Path(temp)/'web.log','w+');web=subprocess.Popen([sys.executable,'-m','scripts.beni_office_lab.s04_web_probe'],env=env,stdout=log,stderr=log)
        browser=None
        try:
            base='http://127.0.0.1:'+str(port);deadline=time.monotonic()+60
            while True:
                if web.poll() is not None:raise AssertionError('S04_UI_WEB_START_FAILED')
                try:
                    if httpx.get(base+'/api/version',timeout=1).status_code==200:break
                except httpx.HTTPError:pass
                assert time.monotonic()<deadline,'S04_UI_WEB_START_TIMEOUT'
                time.sleep(.2)
            session=ctx['sessions']['A'];headers={'Authorization':'Bearer '+session['access_token']}
            r=httpx.get(base+'/api/beni/office/notices/'+notice_id,headers=headers,timeout=30) if notice_id else httpx.get(base+'/api/beni/office/sources',params={'matter_id':row['matter_id']},headers=headers,timeout=30)
            assert r.status_code==200,'S04_UI_BRIDGE_HTTP_'+str(r.status_code)
            assert r.headers['cache-control']=='no-store'
            values=[r.json()['result']] if notice_id else r.json()['results'];assert len([v for v in values if v['source_id']==source])==1
            assert next(v for v in values if v['source_id']==source)['document']['id']==str(db_snapshot(saved)[4])
            case=httpx.get(base+'/api/predmeti/'+row['matter_id'],headers=headers,timeout=30)
            assert case.status_code==200,'S04_UI_CASE_HTTP_'+str(case.status_code)
            output=Path('/lab/control/s05-output' if notice_id else '/lab/control/s04-output');output.mkdir(parents=True,exist_ok=True)
            cfg={'base':base,'session':session,'matter_id':row['matter_id'],'source_id':source,'document_id':str(db_snapshot(saved)[4]),'output':str(output),'temp':temp}
            if notice_id:cfg['notice_id']=notice_id
            path=Path(temp)/'browser-private.json';path.write_text(json.dumps(cfg));path.chmod(0o600)
            browser_env={**env,'PLAYWRIGHT_BROWSERS_PATH':'/opt/vindex-s17-browser-binaries'}
            # Browser does not inherit server/admin credentials.
            browser_env={k:v for k,v in browser_env.items() if k in ('PATH','PYTHONPATH','PYTHONUNBUFFERED','PLAYWRIGHT_BROWSERS_PATH','TEMP','TMP')}
            browser=subprocess.Popen(['/opt/vindex-s17-browser/bin/python','-u','-m','scripts.beni_office_lab.s05_browser' if notice_id else 'scripts.beni_office_lab.s04_browser',str(path)],env=browser_env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=log,text=True)
            startup=json.loads(readline(browser,90))
            if notice_id and startup.get('browser_failure'):
                print('S05_PHASE_RESULT '+json.dumps({'criterion':'S05_BROWSER_DIAGNOSTIC','outcome':'FAIL',**startup}),flush=True)
                raise RuntimeError('S05_BROWSER_FAILED')
            if startup.get('browser_start_failed') in ('CRASHPAD_HOME','PERMISSION','MISSING_EXECUTABLE','UNCLASSIFIED'):
                raise RuntimeError('S04_BROWSER_START_'+startup['browser_start_failed'])
            assert startup=={'browser_ready_to_revoke':True}
            c.execute("UPDATE predmeti SET brisanje_zapoceto=clock_timestamp() WHERE id=%s",(row['matter_id'],))
            browser.stdin.write('{"continue":true}\n');browser.stdin.flush()
            assert json.loads(readline(browser,60))=={'revoked_observed':True}
            c.execute("UPDATE predmeti SET brisanje_zapoceto=NULL WHERE id=%s",(row['matter_id'],))
            browser.stdin.write('{"continue":true}\n');browser.stdin.flush()
            proof=json.loads(readline(browser,60));browser.wait(timeout=15)
            assert browser.returncode==0 and proof['outcome']=='PASS'
            job_changes=row_changes(before_jobs,c.execute('SELECT id,to_jsonb(j) FROM intake_jobs j ORDER BY id').fetchall())
            credit_changes=row_changes(credits,c.execute('SELECT user_id,credits_remaining FROM user_credits ORDER BY user_id').fetchall())
            call_changes=None if notice_id else sum(len(v)-calls[k] for k,v in received.items())
            assert job_changes==credit_changes==0
            if not notice_id:assert call_changes==0
            return {**proof,'job_changes':job_changes,'credit_changes':credit_changes,'additional_processor_calls':call_changes,'actual_recovered_source_id':source,'actual_document_id':str(db_snapshot(saved)[4]),'web_identity':'normal existing service-key web, NOT a worker identity','controller_worker':'separate single-office scoped identities; no broad key forwarded','discovery_scope':'existing configured synthetic references, DB-authoritative readback; not all-history index'}
        finally:
            c.execute("UPDATE predmeti SET brisanje_zapoceto=NULL WHERE id=%s",(row['matter_id'],))
            for p in (browser,web):
                if p is not None:
                    if p.poll() is None:p.kill()
                    p.wait(timeout=10)
            log.seek(0);text=log.read();log.close()
            assert ctx['admin_key'] not in text and ctx['sessions']['A']['access_token'] not in text,'S04_UI_SECRET_LOGGED'
