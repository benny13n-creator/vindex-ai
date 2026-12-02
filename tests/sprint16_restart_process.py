"""Two separate test processes; actual app, synthetic primary adapters, disk Beni."""
import os,sys,json,time,asyncio
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from tests import n09_no_external_network as guard
guard.pytest_configure()
import pytest
from tests.test_osb002_solo_tok import postavi_solo,A
from tests.test_sprint07_email_ingress import lab as lab_fixture
from tests.test_sprint15_ingress import configured,manual
from tests.test_sprint14_continuation import answer
from tests.sprint16_disk import SQLiteRepository,create_schema
from shared import beni

phase,folder=sys.argv[1],Path(sys.argv[2]);own=folder/phase;own.mkdir()
for key in ('TEMP','TMP','TMPDIR'):os.environ[key]=str(own)
os.environ['VINDEX_BENI_ENABLED']='1'
mp=pytest.MonkeyPatch();k,db=postavi_solo(mp)
lab=lab_fixture.__wrapped__((k,db),mp,own)
path=folder/'projection.sqlite'
if phase=='P1':create_schema(path)
repo=SQLiteRepository(path);mp.setattr(beni,'repository',lambda supa:repo)
def rows():return sorted(repo.list('uid-A'),key=lambda r:r['id'])
def summary(values):return [{'id':r['id'],'version':r['version'],'read_version':r['read_version'],'task_id':r['task_id'],'source':r['payload']['source'],'state':r['payload']['state']} for r in values]
try:
    if phase=='P1':
        _,pid,*_=configured(lab,mp);_,first=manual(lab,pid);_,second=manual(lab,pid)
        first_item=next(r for r in rows() if r['task_id']==first['staging_id'])
        assert k.post('/api/beni/items/'+first_item['id']+'/read',headers=A,json={'version':first_item['version']}).status_code==200
        assert answer(k,first['staging_id'],first['preparation']['rev'],{'poruka_klijenta':'SYNTHETIC message: restart continuation.'}).status_code==200;lab[6]()
        current=rows();assert len(current)==3 and len({r['task_id'] for r in current})==2
        # This is a saved synthetic source adapter snapshot, not a production task DB guarantee.
        (folder/'primary-adapter.json').write_text(json.dumps(db.tabele,ensure_ascii=False),encoding='utf-8')
        (folder/'expected-projection.json').write_text(json.dumps(current,ensure_ascii=False),encoding='utf-8')
        report={'phase':phase,'pid':os.getpid(),'started_at':time.time(),'store':str(path),'committed_before_exit':True,'projection':summary(current),'source_adapter':'Synthetic authoritative tables snapshotted for repeatable P2 rights/task context; Beni rows are NOT in this snapshot.'}
    else:
        # FIRST read the existing Beni disk before replay, reconciliation or any list seed.
        before=rows();expected=json.loads((folder/'expected-projection.json').read_text(encoding='utf-8'));assert before==expected
        db.tabele.clear();db.tabele.update(json.loads((folder/'primary-adapter.json').read_text(encoding='utf-8')))
        visible=k.get('/api/beni?history=true',headers=A);assert visible.status_code==200,visible.text
        assert {r['id'] for r in visible.json()['items']}=={r['id'] for r in before}
        ready=next(r for r in before if r['payload']['state']=='READY_FOR_REVIEW');did=ready['payload']['source']['result_id']
        assert k.post('/api/beni/items/'+ready['id']+'/read',headers=A,json={'version':ready['version']}).status_code==200
        current=k.get('/api/staging/'+did,headers=A).json();real_cas=repo.cas;mp.setattr(repo,'cas',lambda *args:False)
        count=len(lab[5]);edit=k.patch('/api/staging/'+did+'/tekst',headers=A,json={'tekst':current['tekst']+'\nS16 restart edit; tačno.','rev':current['rev'],'sha256':current['sha256']});assert edit.status_code==200,edit.text
        pending=k.get('/api/beni',headers=A);assert pending.json()['coverage']=='REFRESH_REQUIRED'
        mp.setattr(repo,'cas',real_cas)
        result=k.post('/api/beni/reconcile',headers=A);assert result.status_code==200 and result.json()['status']=='SYNCHRONIZED'
        after=rows();changed=repo.get('uid-A',ready['id']);assert changed['version']>ready['version'] and changed['read_version']==ready['version']
        assert {r['id'] for r in after}=={r['id'] for r in before} and len(lab[5])==count
        assert k.get('/api/beni',headers=A).json()['coverage']=='COMPLETE_SUPPORTED_SCOPE'
        report={'phase':phase,'pid':os.getpid(),'started_at':time.time(),'store':str(path),'read_before_replay':summary(before),'after_reconciliation':summary(after),'no_beni_reseed':True,'business_jobs_started_by_reconciliation':0,'model_calls_added':len(lab[5])-count,'primary_adapter_restored_separately':True,'pending_refresh_observed':True}
    (folder/(phase+'.json')).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
finally:k.close();mp.undo()
