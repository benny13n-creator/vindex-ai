"""Private edit-only synthetic probe; real API/writer, no production connection."""
import os
clean={k:os.environ[k] for k in ('PATH','SYSTEMROOT','WINDIR','TEMP','TMP','TIKTOKEN_CACHE_DIR','COMSPEC','PATHEXT') if k in os.environ}
os.environ.clear();os.environ.update(clean)
os.environ.update(PYTHON_DOTENV_DISABLED='1',VINDEX_V2_NG_PRIMARY_ENABLED='1',VINDEX_BENI_OFFICE_ENABLED='0',
                  VINDEX_MAILBOX_ENABLED='0',VINDEX_BENI_ELEVEN_TTS_ENABLED='0')
from tests.beni_night import offline
from tests import conftest
import argparse,json,logging
from pathlib import Path
import pytest,uvicorn
from fastapi.responses import HTMLResponse
from tests.test_osb002_solo_tok import postavi_solo,A
from tests.test_sprint07_email_ingress import lab
from tests.beni_night.s10_instruction_fixture import prepared

COMMANDS={'amount-only':'Promeni samo iznos sa 18.000 na 20.000. Sačuvaj napomenu.',
          'appendix-only':'Dodaj Prilog B. Ostali tekst i napomenu ne menjaj.'}


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,required=True)
    parser.add_argument('--runtime',type=Path,required=True);parser.add_argument('--scenario',choices=COMMANDS,required=True)
    args=parser.parse_args();assert 1024<=args.port<=65535
    args.runtime.mkdir(parents=True,exist_ok=True);logging.disable(logging.CRITICAL)
    mp=pytest.MonkeyPatch();k,db=postavi_solo(mp)
    state=prepared(lab.__wrapped__((k,db),mp,args.runtime),mp,args.runtime/'frozen')
    sid=state['sid'];pid=state['matter']
    import api
    @api.app.get('/__instruction/state',include_in_schema=False)
    def observed():
        current=k.get('/api/staging/'+sid,headers=A)
        assert current.status_code==200
        return {'scenario':args.scenario,'base':state['base'],'current':current.json(),
            'first_double_calls':len(state['transport']),'revision_double_calls':len(state['revision_calls']),
            'smtp_attempts':db.s07_effects['smtp_attempts'],'network':offline.snapshot(),
            'scope':'Synthetic Auth/DB/model; actual local V2/API/N06 writer; not real model validation'}
    @api.app.get('/__instruction',response_class=HTMLResponse,include_in_schema=False)
    def landing():
        return ('<!doctype html><meta charset="utf-8"><h1>S10 — samo korak izmene</h1>'
            '<p>Sintetička proba. Nacrt je na reviziji 2, sa 18.000 dinara i sačuvanom napomenom. '
            'Priprema i napomena sačuvane su normalnim API rutama. Ništa nije poslato.</p>'
            '<p>Instrukcija za ovu odvojenu probu: <strong>'+COMMANDS[args.scenario]+'</strong></p>'
            '<button id="session">Sintetička sesija</button> '
            '<a id="draft" href="/app?rezim=live#/predmeti/'+pid+'/nacrt/'+sid+'">Otvori pripremljenu reviziju 2</a>'
            '<script>document.querySelector("#session").onclick=()=>localStorage.setItem('
            '"sb-czsxymueizfqrbbgqqob-auth-token",JSON.stringify({access_token:"tok-A",'
            'expires_at:Math.floor(Date.now()/1000)+3600,user:{id:"uid-A"}}));</script>')
    (args.runtime/'initial.json').write_text(json.dumps(observed(),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('S10_INSTRUCTION_READY '+str(args.port)+' '+args.scenario,flush=True)
    try:uvicorn.run(api.app,host='127.0.0.1',port=args.port,lifespan='off',access_log=False,log_level='error')
    finally:k.close();mp.undo()


if __name__=='__main__':main()
