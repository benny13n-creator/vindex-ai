"""Private loopback S10: real V2/API/worker, explicit synthetic Auth/DB/model adapters."""
import os,sys,json,logging,argparse
from pathlib import Path
allowed=('PATH','SYSTEMROOT','WINDIR','TEMP','TMP','TIKTOKEN_CACHE_DIR','PYTHONPATH','COMSPEC','PATHEXT')
clean={k:os.environ[k] for k in allowed if k in os.environ};os.environ.clear();os.environ.update(clean)
os.environ.update(PYTHON_DOTENV_DISABLED='1',PYTHONUTF8='1',VINDEX_V2_NG_PRIMARY_ENABLED='1',VINDEX_BENI_OFFICE_ENABLED='0',VINDEX_MAILBOX_ENABLED='0',VINDEX_BENI_ELEVEN_TTS_ENABLED='0')
from tests.beni_night import offline
from tests import conftest
logging.disable(logging.CRITICAL)
import pytest
from tests.test_osb002_solo_tok import postavi_solo
from tests.test_sprint07_email_ingress import lab
from tests.beni_night.s10_fixture import setup
from fastapi.responses import HTMLResponse
import shared.draft_instruction as instruction
import services.quality_gate as quality
import uvicorn


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,required=True);parser.add_argument('--runtime',required=True);args=parser.parse_args()
    assert 1024<=args.port<=65535
    folder=Path(args.runtime).resolve();folder.mkdir(parents=True,exist_ok=True)
    mp=pytest.MonkeyPatch();client,db=postavi_solo(mp)
    state=setup(lab.__wrapped__((client,db),mp,folder),mp,folder/'frozen')
    assert state['engine'].step(state['conn'],'o1')=='COMPLETED';state['drain']()
    sid=json.loads(state['store'].get(state['conn'],'o1')['data'])['staging_id'];pid=state['matter']
    assert len(db.tabele['staging_memory'])==1
    os.environ.update(VINDEX_BENI_DRAFT_INSTRUCTIONS_ENABLED='1',VINDEX_BENI_DRAFT_REVISIONS_ENABLED='1',VINDEX_BENI_DRAFT_INSTRUCTION_SYNTHETIC_IDS=json.dumps([sid]),VINDEX_BENI_DRAFT_INSTRUCTION_LAB_ENDPOINT='http://127.0.0.1:1/v1')
    revision_calls=[]
    async def revise(text,command,sources):
        assert sources
        edits=[]
        if '20.000' in command and '18.000' in text:edits.append({'old':'18.000','new':'20.000'})
        if 'prilog b' in command.lower() and 'Prilog B' not in text:edits.append({'old':'Dokument nije poslat.','new':'Potrebno je pribaviti Prilog B. Dokument nije poslat.'})
        revision_calls.append(True);return json.dumps({'edits':edits})
    async def evaluate(*a):return {'confidence_score':0.2,'detail':{'synthetic_double':True}}
    mp.setattr(instruction,'generate',revise);mp.setattr(quality,'evaluate_draft_quality',evaluate)
    import api
    @api.app.get('/__night/state',include_in_schema=False)
    def observed():
        row=db.tabele['staging_memory'][0]
        return {'matter':pid,'draft':sid,'drafts':len(db.tabele['staging_memory']),'text':row['tekst'],'revision':row['quality_detail']['n06_rev'],'first_model_double_calls':len(state['transport']),'revision_double_calls':len(revision_calls),'mail_double_reads':len(state['provider'].reads),'intake_jobs':len(db.tabele['intake_jobs']),'smtp_attempts':db.s07_effects['smtp_attempts'],'network':offline.snapshot(),'source_document_ids':[d['id'] for d in db.tabele['predmet_dokumenti']],'scope':'SYNTHETIC Auth/DB/model doubles; native app writer; not real Gmail or expert acceptance'}
    @api.app.get('/__night',response_class=HTMLResponse,include_in_schema=False)
    def landing():
        return '<!doctype html><meta charset="utf-8"><title>Privatna S10 proba</title><h1>S10 - lokalni sinteticki tok</h1><p>Prvi nacrt nastao je iz ulaznog EML-a preko postojeceg prijema/radnika. Auth, baza i model su dvojnici. Nista nije poslato.</p><p>Uporedite original i nacrt; zabelezite uocene nedostatke pre izmene. Uputstvo ne sadrzi kljuc slepe probe.</p><button id="session">Udi u sinteticku sesiju</button><p id="ready"></p><a id="draft" href="/app?rezim=live#/predmeti/'+pid+'/nacrt/'+sid+'">Otvori sacuvani nacrt</a><p><a href="/app?rezim=live#/predmeti/'+pid+'">Izvorni dokument u predmetu</a></p><script>document.querySelector("#session").onclick=()=>{localStorage.setItem("sb-czsxymueizfqrbbgqqob-auth-token",JSON.stringify({access_token:"tok-A",expires_at:Math.floor(Date.now()/1000)+3600,user:{id:"uid-A"}}));document.querySelector("#ready").textContent="Sinteticka sesija je spremna.";};</script>'
    (folder/'initial-state.json').write_text(json.dumps(observed(),indent=2)+'\n',encoding='utf-8')
    print('S10_LOCAL_READY '+str(args.port),flush=True)
    try:uvicorn.run(api.app,host='127.0.0.1',port=args.port,lifespan='off',access_log=False,log_level='error')
    finally:
        (folder/'final-state.json').write_text(json.dumps(observed(),indent=2)+'\n',encoding='utf-8');client.close();mp.undo()

if __name__=='__main__':main()
