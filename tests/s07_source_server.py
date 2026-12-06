"""Owned loopback V2/FastAPI S07 fixture. Fake Auth/DB; real deadline routes."""
import sys,os,json,hashlib
from uuid import uuid4
from datetime import date,timedelta
from unittest.mock import patch
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
# Reuse the existing real app harness, suppress ONLY its unconditional run.
with patch('uvicorn.run',lambda *a,**k:None):
    from tests import ns2_rok_odluka_server as base
import uvicorn
from shared import rokovi
from shared.rok_potvrda import odluke
import routers.rok_odluka as route
PID='00000000-0000-4000-8000-000000000701'
RID='00000000-0000-4000-8000-000000000702'
DID='00000000-0000-4000-8000-000000000703'
SENDS=[]
os.environ['VINDEX_BENI_SOURCE_APPROVAL_ENABLED']='1'
os.environ['VINDEX_BENI_SOURCE_APPROVAL_MATTERS']=json.dumps([PID])

async def event(*args):return None

def dispatch(*args):
    current=odluke([RID],True)
    if rokovi.sme_pristupiti({'id':RID},current,potrosac=rokovi.POTROSAC_AKCIJA):SENDS.append('LOCAL_DELIVERY_DOUBLE')
base.mp.setattr(route,'_javi_odluku',event)
base.mp.setattr(route,'_hitni_podsetnici',dispatch)
base.mp.setattr(rokovi,'_sema_ima_129',lambda supa=None:True)

@base.api.app.post('/__s07/seed',include_in_schema=False)
async def seed(body:dict):
    base._KVAR.clear();base._POSLE_UPISA.clear();SENDS.clear();rokovi._resetuj_sondu()
    for name in ('predmeti','predmet_hronologija','predmet_dokumenti','audit_immutable','events'):
        base.BAZA.tabele[name]=[]
    base.BAZA.tabele['predmeti'].append({'id':PID,'user_id':'uid-A','naziv':'S07 sintetički predmet','status':'aktivan','brisanje_zapoceto':None})
    day=(date.today()+timedelta(days=4)).isoformat()
    base.BAZA.tabele['predmet_hronologija'].append({'id':RID,'user_id':'uid-A','predmet_id':PID,'datum_iso':day,'datum':day,'dogadjaj':'S07 sintetička dopuna iz izvora','vrsta':'rok','izvor':'AI_AUTONOMOUS','akter':'Smart Intake (AI)','vaznost':'vazan','dokument_id':DID,'dokument_naziv':'S07.pdf','obaveza_kljuc':None})
    base.BAZA.tabele['predmet_dokumenti'].append({'id':DID,'user_id':'uid-A','predmet_id':PID,'naziv_fajla':'S07.pdf','content_sha256':hashlib.sha256(b'S07_SYNTHETIC_BYTES').hexdigest(),'tekst_sadrzaj':'S07 sintetički izvor, prva verzija.'})
    return {'ok':True,'row_id':RID,'matter_id':PID}

@base.api.app.post('/__s07/change',include_in_schema=False)
async def change(body:dict):
    if body['mode']=='text':base.BAZA.tabele['predmet_dokumenti'][0]['tekst_sadrzaj']+=' Druga verzija.'
    elif body['mode']=='unavailable':base._KVAR['predmet_dokumenti']='select'
    elif body['mode']=='revoke':base.BAZA.tabele['predmeti'][0]['user_id']='uid-B'
    else:raise ValueError('UNKNOWN_SYNTHETIC_CHANGE')
    return {'ok':True}

@base.api.app.get('/__s07/state',include_in_schema=False)
async def state():
    decisions=odluke([RID],True)
    return {'decision':decisions.get(RID),'audit_count':len(base.BAZA.tabele['audit_immutable']),'local_delivery_double_calls':len(SENDS),
            'external_allowed':{consumer:rokovi.sme_pristupiti({'id':RID},decisions,potrosac=consumer) for consumer in (rokovi.POTROSAC_AKCIJA,rokovi.POTROSAC_IZVOZ_SPOLJA,rokovi.POTROSAC_KLIJENT)},'real_provider_calls':0}

if __name__=='__main__':
    port=int(sys.argv[1]);assert 1024<=port<=65535
    uvicorn.run(base.api.app,host='127.0.0.1',port=port,lifespan='off',access_log=False,log_level='warning')
