"""Fresh synthetic fixture via real GoTrue admin and PostgREST, private file only."""
import json,os
from pathlib import Path
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
import httpx
from scripts.night01_b4.fixture import seed

def main():
    assert os.environ.get('R13_NIGHT01_OBLIGATIONS')=='1' and os.environ['SUPABASE_URL']=='http://api-gw:8000'
    control=Path('/lab/control')
    h={'apikey':os.environ['SUPABASE_SERVICE_KEY'],'Authorization':'Bearer '+os.environ['SUPABASE_SERVICE_KEY'],'Prefer':'return=representation'}
    with httpx.Client(base_url='http://api-gw:8000',headers=h,trust_env=False,timeout=20) as client:
        response=client.get('/rest/v1/audit_immutable',params={'select':'id,seq,entry_hash,correlation_id,metadata','limit':1})
        if response.status_code!=200:raise RuntimeError('OB_AUDIT_SCHEMA_NOT_READY')
        seed(control,client)
        cfg=json.loads((control/'b4-private.json').read_text());uid=cfg['actors'][0]['id'];matter=cfg['matter']
        def post(table,row):
            r=client.post('/rest/v1/'+table,json=row);assert r.status_code==201,'OB_FIXTURE_'+table
            result=r.json();assert len(result)==1;return result[0]['id']
        today=datetime.now(ZoneInfo('Europe/Belgrade')).date()
        hearing=dict(user_id=uid,predmet_id=matter,sud='SYNTHETIC #9 COURT',datum=str(today+timedelta(days=3)),vreme='10:00')
        cfg['hearing']=post('rocista',hearing)
        cfg['replacement_body']={k:v for k,v in {**hearing,'datum':str(today+timedelta(days=10)),'sud':'SYNTHETIC #9 REPLACEMENT'}.items() if k!='user_id'}
        cfg['deadline']=post('predmet_hronologija',dict(user_id=uid,predmet_id=matter,vrsta='rok',stanje='kandidat',izvor='HUMAN_DIRECT',datum_iso=str(today+timedelta(days=2)),dogadjaj='SYNTHETIC #9 CONFIRMED DEADLINE'))
        cfg['local_time']=str(today+timedelta(days=1))+'T09:30'
        (control/'b4-private.json').write_text(json.dumps(cfg))

if __name__=='__main__':main()
