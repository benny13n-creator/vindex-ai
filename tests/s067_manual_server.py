"""Private loopback manual fixture, actual V2/routes, explicit Auth/DB/model doubles.

No Office first-admission/GoTrue/Storage claim. Initial drafts are synthetic
revision1 fixtures; ordinary save/instruction/diff routes perform subsequent
writes. Existing S07 control is reused. No production app installs these routes.
"""
import os,sys,json,hashlib
from unittest.mock import patch
from datetime import datetime,timezone
_allowed=('PATH','SYSTEMROOT','WINDIR','TEMP','TMP','TIKTOKEN_CACHE_DIR','PYTHONPATH','COMSPEC','PATHEXT')
_environment={key:os.environ[key] for key in _allowed if key in os.environ}
os.environ.clear();os.environ.update(_environment)
os.environ['PYTHON_DOTENV_DISABLED']='1'
os.environ['PYTHONUTF8']='1'
for key,value in {'OPENAI_API_KEY':'SYNTHETIC_LOCAL_ONLY','SUPABASE_URL':'https://fake.supabase.co',
    'SUPABASE_SERVICE_KEY':'SYNTHETIC_NOT_A_REAL_KEY','SUPABASE_ANON_KEY':'SYNTHETIC_NOT_A_REAL_KEY',
    'PINECONE_API_KEY':'SYNTHETIC_NOT_A_REAL_KEY','PINECONE_HOST':'https://fake.pinecone.io',
    'FIELD_ENCRYPTION_KEY':'a'*64,'VINDEX_BENI_OFFICE_ENABLED':'0','VINDEX_MAILBOX_ENABLED':'0',
    'VINDEX_BENI_ELEVEN_TTS_ENABLED':'0','VINDEX_BENI_DRAFT_INSTRUCTIONS_ENABLED':'1',
    'VINDEX_BENI_DRAFT_REVISIONS_ENABLED':'1','VINDEX_BENI_DRAFT_INSTRUCTION_LAB_ENDPOINT':'http://127.0.0.1:1/v1'}.items():os.environ[key]=value
for key in ('VINDEX_BENI_OFFICE_READ_ORIGIN','VINDEX_BENI_OFFICE_REPLY_RECIPES','VINDEX_BENI_DRAFT_INSTRUCTION_OFFICE_SOURCE_IDS'):os.environ.pop(key,None)
import uvicorn
with patch('uvicorn.run',lambda *args,**kwargs:None):from tests import s07_source_server as s07
os.environ['VINDEX_BENI_DRAFT_REVISIONS_MATTERS']=json.dumps([s07.PID])
from fastapi.responses import HTMLResponse
from fastapi import HTTPException
from shared.draft_revisions import history
import routers.drafting as drafting
import shared.draft_instruction as instruction

SID_A='00000000-0000-4000-8000-000000000611'
SID_B='00000000-0000-4000-8000-000000000612'
os.environ['VINDEX_BENI_DRAFT_INSTRUCTION_SYNTHETIC_IDS']=json.dumps([SID_A,SID_B])

async def fresh(supa,row,meta):
    case=next((p for p in s07.base.BAZA.tabele['predmeti'] if p['id']==row['predmet_id'] and p['user_id']=='uid-A'),None)
    if not case or case.get('brisanje_zapoceto'):return False
    try:
        supa.table('predmet_dokumenti').select('id').eq('predmet_id',row['predmet_id']).eq('user_id','uid-A').execute()
    except Exception:return False
    return True

async def generate(text,command,context):
    if '20.000' not in command or text.count('18.000')!=1:
        raise HTTPException(503,'Lokalni model double podržava samo navedenu sintetičku promenu 18.000 → 20.000.')
    return json.dumps({'edits':[{'old':'18.000','new':'20.000'}]})
s07.base.mp.setattr(drafting,'_n06_izvori_svezi',fresh)
s07.base.mp.setattr(instruction,'generate',generate)

@s07.base.api.app.post('/__s067/reset',include_in_schema=False)
async def reset():
    await s07.seed({})
    db=s07.base.BAZA;db.tabele['staging_memory']=[]
    case=db.tabele['predmeti'][0];case.update(naziv='S06/S07 — TEST-01, sintetička proba',broj_predmeta='TEST-01',tip='parnicni',created_at='2026-12-01T10:00:00Z',updated_at='2026-12-06T10:00:00Z')
    for sid,label,stamp in ((SID_A,'PRIJEM A — raniji nacrt','2026-12-01T10:00:00Z'),(SID_B,'PRIJEM B — noviji nacrt','2026-12-02T10:00:00Z')):
        text=label+'\nPoštovani, iznos je 18.000 dinara. Dokument nije poslat.'
        sha=hashlib.sha256(text.encode()).hexdigest()
        meta={'rev':1,'tekst_sha256':sha,'odobrenje':None,'poruka_klijenta':{'tekst':'SINTETIČKA početna poruka','poreklo':'REGISTERED_SYNTHETIC_DOCUMENT'},
              'zadatak_advokata':{'tekst':'Pripremi interni odgovor za pregled.'},'izvori':{},'evidencija_izvora':{'ukljuceni':[],'bez_teksta':[],'izostavljeni':[]}}
        db.table('staging_memory').insert({'id':sid,'predmet_id':s07.PID,'user_id':'uid-A','tip':'odgovor_klijentu',
            'naziv':label,'tekst':text,'status':'pending','created_at':stamp,'quality_detail':{'n06_client_reply':meta,'n06_rev':1,'n06_text_sha256':sha}}).execute()
    return {'ok':True,'matter_id':s07.PID,'draft_A':SID_A,'draft_B':SID_B,'rev':1,'auth':'DOUBLE','database':'MEMORY_DOUBLE','model':'CONTROLLED_DOUBLE','Office_first_prepare':'NOT_AVAILABLE','external_calls':0}

@s07.base.api.app.get('/__s067',response_class=HTMLResponse,include_in_schema=False)
async def landing():
    return '''<!doctype html><meta charset="utf-8"><title>Privatna S06/S07 proba</title>
<style>body{font:18px system-ui;max-width:780px;margin:48px auto;background:#181b1c;color:#eee}a,button{margin:12px;color:#85d4ed}button{background:#253038;padding:12px}</style>
<h1>S06/S07 — samo sintetička localhost proba</h1>
<p>V2 i API rute su stvarne. Auth i baza su dublovi. Prvi nacrti su pripremljeni testni redovi, nisu ovde nastali Office worker-om. Ovo nije produkcija ili nova GoTrue/Storage kvalifikacija.</p>
<p>Model je kontrolisani dvojnik: podržava samo izmenu 18.000 u 20.000. Ne unosite klijentske podatke.</p>
<button id="session">Uđi u sintetičku sesiju</button><p id="ready"></p>
<p><a href="/app#/predmeti/'''+s07.PID+'''/nacrt/'''+SID_A+'''">Nacrt A (stariji)</a>
<a href="/app#/predmeti/'''+s07.PID+'''/nacrt/'''+SID_B+'''">Nacrt B (noviji)</a></p>
<p><a href="/app#/predmeti/'''+s07.PID+'''/nacrt">Opšta lista: B je prvi</a><a href="/app#/danas">S07 — rok i izvor</a></p>
<p>U nacrt A dopišite „Advokatska napomena ostaje.” i sačuvajte. Zatim unesite: „Ispravi iznos na 20.000 dinara. Sačuvaj napomenu.” Pregledajte sačuvane revizije i ponovo učitajte stranicu.</p>
<p>Promena izvora/reset/stop rade se samo kontrolnom komandom iz uputstva. Nema produktnog dugmeta za kvar ili mrežnog tunela.</p>
<script>document.querySelector('#session').onclick=()=>{localStorage.setItem('sb-czsxymueizfqrbbgqqob-auth-token',JSON.stringify({access_token:'tok-A',expires_at:Math.floor(Date.now()/1000)+3600,user:{id:'uid-A'}}));document.querySelector('#ready').textContent='Sintetička sesija je spremna. Izaberite nacrt A ili B.';};</script>'''

if __name__=='__main__':
    import asyncio
    asyncio.run(reset())
    port=int(sys.argv[1]);assert 1024<=port<=65535
    uvicorn.run(s07.base.api.app,host='127.0.0.1',port=port,lifespan='off',access_log=False,log_level='warning')
