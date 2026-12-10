"""Private loopback V2 proof of the existing E source-question UI, no real accounts."""
import os
clean={k:os.environ[k] for k in ('PATH','SYSTEMROOT','WINDIR','TEMP','TMP','TIKTOKEN_CACHE_DIR','PYTHONPATH','COMSPEC','PATHEXT') if k in os.environ}
os.environ.clear();os.environ.update(clean)
os.environ.update(PYTHON_DOTENV_DISABLED='1',VINDEX_V2_NG_PRIMARY_ENABLED='1',VINDEX_BENI_ENABLED='1',VINDEX_BENI_OFFICE_ENABLED='0',VINDEX_MAILBOX_ENABLED='0',VINDEX_BENI_ELEVEN_TTS_ENABLED='0')
import argparse,json,logging
logging.disable(logging.CRITICAL)
from pathlib import Path
from tests.beni_night import offline
from tests import conftest
import pytest
from tests.test_osb002_solo_tok import postavi_solo,A
from tests.test_sprint07_email_ingress import lab,connect,signal,mime,review_and_resume
from tests.sprint16_disk import SQLiteRepository,create_schema
from fastapi.responses import HTMLResponse
import uvicorn


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,required=True);parser.add_argument('--runtime',required=True)
    parser.add_argument('--client',action='store_true',help='C missing attachment instead of the preserved E fixture')
    parser.add_argument('--revision-proof',action='store_true',help='Local C proof with the existing instruction workflow')
    args=parser.parse_args();assert 1024<=args.port<=65535
    if args.revision_proof and not args.client:parser.error('--revision-proof requires --client')
    folder=Path(args.runtime).resolve();folder.mkdir(parents=True,exist_ok=True)
    mp=pytest.MonkeyPatch();client,db=postavi_solo(mp)
    test_lab=lab.__wrapped__((client,db),mp,folder)
    k,db,store,provider,pump,calls,drain=test_lab
    from shared import beni
    create_schema(folder/'beni.sqlite');repo=SQLiteRepository(folder/'beni.sqlite')
    mp.setenv('VINDEX_BENI_ENABLED','1');mp.setattr(beni,'repository',lambda supa:repo)
    client_state=None;revision_calls=[]
    if args.client:
        from tests.beni_night.s10_fixture import setup,SOURCE
        from uuid import uuid4
        client_state=setup(test_lab,mp,folder/'frozen',missing=True,select_source=True)
        if args.revision_proof:
            from tests.beni_night.s10_revision_fixture import install
            revision_calls=install(mp)
        conn,pid,engine=client_state['conn'],client_state['matter'],client_state['engine']
        assert engine.step(conn,'o1')=='NEEDS_REVIEW'
        # A later synthetic source is supplied by the ordinary authenticated
        # upload/worker/review/finalize routes. The lawyer still selects it in V2.
        _,config=store.connection(conn)
        uploaded=engine.bridge.upload(config,[('later-source.txt',SOURCE.encode(),'text/plain')],[str(uuid4())])
        assert uploaded.status_code==202,uploaded.text
        pump();job=uploaded.json()['rezultati'][0]['job_id']
        if k.get('/api/smart-intake/jobs/'+job,headers=A).json()['job']['status']=='awaiting_review':
            assert k.post('/api/smart-intake/jobs/'+job+'/review/resolve',headers=A).status_code==200
        saved=k.post('/api/smart-intake/jobs/'+job+'/finalize',headers={**A,'Idempotency-Key':str(uuid4())},json={'predmet_id':pid,'use_preparation_rules':False})
        assert saved.status_code==200,saved.text
        selected=next(d['id'] for d in db.tabele['predmet_dokumenti'] if d.get('source_intake_job_id')==job)
    else:
        conn,pid,engine=connect(test_lab)
        _,config=store.connection(conn);config['id']+='-selection';config['bindings']['o1']['select_source']=True
        store.register(config);conn=config['id'];event=signal();provider.messages[event['message_id']]=mime()
        engine.notify(conn,event,provider.proof(conn,event))
        assert engine.step(conn,'o1')=='NEEDS_REVIEW'
        review_and_resume(test_lab,conn,engine);assert engine.step(conn,'o1')=='NEEDS_REVIEW'
        from tests.test_sprint05_expert_vertical import REPORT
        selected=next(d['id'] for d in db.tabele['predmet_dokumenti'] if d['predmet_id']==pid and REPORT in d['tekst_sadrzaj'])
    sid=json.loads(store.get(conn,'o1')['data'])['preparation_id']
    import api
    @api.app.get('/__question/state',include_in_schema=False)
    def observed():
        prep=engine.read_preparation(conn,'o1')
        result=k.get('/api/staging/'+prep['result_id'],headers=A).json() if prep.get('result_id') else None
        return {'matter':pid,'preparation_id':sid,'preparation':prep,'selected_source':selected,
            'draft_calls':len(client_state['transport']) if client_state else len(calls),'staging_count':len(db.tabele['staging_memory']),
            'question_field':'prilog_klijenta_id' if args.client else 'nalaz_id',
            'result':result,'revision_double_calls':len(revision_calls),'revision_proof':args.revision_proof,
            'beni':k.get('/api/beni',headers=A).json(),'smtp_attempts':db.s07_effects['smtp_attempts'],
            'network':offline.snapshot(),'scope':'actual local API/V2, synthetic Auth/DB/model, SQLite projection'}
    @api.app.get('/__question',response_class=HTMLResponse,include_in_schema=False)
    def landing():
        return '<!doctype html><meta charset="utf-8"><title>S10 pitanje o izvoru</title><h1>Sinteticka priprema: izbor izvora</h1><button id="session">Sinteticka sesija</button><a id="draft" href="/app?rezim=live#/predmeti/'+pid+'/nacrt/'+sid+'">Otvori sacuvano pitanje</a><script>document.querySelector("#session").onclick=()=>localStorage.setItem("sb-czsxymueizfqrbbgqqob-auth-token",JSON.stringify({access_token:"tok-A",expires_at:Math.floor(Date.now()/1000)+3600,user:{id:"uid-A"}}));</script>'
    print('S10_QUESTION_READY '+str(args.port),flush=True)
    logging.disable(logging.CRITICAL)
    try:uvicorn.run(api.app,host='127.0.0.1',port=args.port,lifespan='off',access_log=False,log_level='error')
    finally:
        (folder/'final-state.json').write_text(json.dumps(observed(),indent=2)+'\n',encoding='utf-8')
        client.close();mp.undo()

if __name__=='__main__':main()
