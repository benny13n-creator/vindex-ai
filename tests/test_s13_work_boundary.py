"""S13 step 4 only: work completion is not financial authorization.

No positive financial write here. Real isolated financial qualification belongs
to the next gate, not this synthetic in-memory Auth/DB proof.
"""
import json

from tests.test_s12_source_evidence import A, B, solo, lanac, case, receive
from tests.test_s12_legal_preparation import GOOD
from tests.test_n06_client_reply import _resp
from tests.beni_night.paths import session_root


def test_review_and_completed_work_do_not_create_bill_or_invent_missing_price(case,monkeypatch):
    k,b,pid=case
    receive(k,b,pid,'minutes_v1.txt','S13-WORK-SOURCE')
    import routers.multi_agent as ma
    import services.quality_gate as quality
    calls=[]
    def model(*args):
        calls.append(1)
        return _resp(GOOD)
    async def local_quality(*args,**kwargs):
        return {'confidence_score':0.0,'detail':{'synthetic_transport_double':True}}
    monkeypatch.setattr(ma,'_pozovi_agent_api',model)
    monkeypatch.setattr(quality,'evaluate_draft_quality',local_quality)
    generated=k.post('/api/agents/run',headers=A,json={'agent':'drafting','predmet_id':pid,
        'task':'SYNTHETIC pregled zapisnika.', 'namena':'odgovor_klijentu','poruka_klijenta':'SYNTHETIC poruka.'})
    assert generated.status_code==200,generated.text
    sid=generated.json()['staging_id'];path='/api/staging/'+sid
    draft=k.get(path,headers=A).json()
    reviewed=k.patch(path+'/tekst',headers=A,json={'tekst':draft['tekst']+'\nSYNTHETIC pregled obavljen; odluka o naknadi nije data.',
        'rev':draft['rev'],'sha256':draft['sha256']})
    assert reviewed.status_code==200,reviewed.text
    task=k.post('/api/zadaci/kreiraj',headers=A,json={'predmet_id':pid,
        'naziv':'SYNTHETIC interni pregled','opis':'Pregled sačuvanog nacrta '+sid})
    assert task.status_code==200,task.text
    task=task.json()['zadatak']
    assert task['predmet_id']==pid and task['kreirao_uid']=='uid-A'
    done=k.patch('/api/zadaci/'+task['id']+'/status',headers=A,json={
        'status':'zavrseno','komentar':'SYNTHETIC rad obavljen, bez odluke o naplati.'})
    assert done.status_code==200,done.text
    stored=next(t for t in b.tabele['zadaci'] if t['id']==task['id'])
    assert stored['status']=='zavrseno' and stored['predmet_id']==pid and stored['zavrseno_u']
    ledger=k.get('/billing/entries',headers=A,params={'predmet_id':pid})
    assert ledger.status_code==200,ledger.text
    assert ledger.json()['entries']==[] and ledger.json()['ukupno_rsd']==0
    # Ordinary human entry requires an amount or an explicit existing basis.
    missing=k.post('/billing/entries',headers=A,json={'predmet_id':pid,'opis':'SYNTHETIC pregled'})
    assert missing.status_code==422,missing.text
    denied=k.post('/billing/entries',headers=B,json={'predmet_id':pid,'opis':'SYNTHETIC tuđ pokušaj','iznos_rsd':1200.50})
    assert denied.status_code==404,denied.text
    assert not b.tabele.get('billing_entries') and not b.tabele.get('fakture')
    assert k.get(path,headers=A).json()['rev']==2 and len(calls)==1
    output=session_root()/'evidence'/'s13-step4';output.mkdir(parents=True,exist_ok=True)
    (output/'boundary.json').write_text(json.dumps({'status':'PASS_SCOPED','matter':pid,'draft':sid,
        'task_before':task,'task_after':stored,'ledger':ledger.json(),'missing_amount_http':missing.status_code,
        'foreign_owner_http':denied.status_code,'financial_entries':len(b.tabele.get('billing_entries',[])),
        'invoices':len(b.tabele.get('fakture',[])),'local_model_calls':len(calls),
        'scope':'actual normal API routes with synthetic Auth/DB; no financial approval or positive financial write'},
        ensure_ascii=False,indent=2),encoding='utf-8')
