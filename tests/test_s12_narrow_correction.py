"""Same synthetic matter/source/draft, ordinary N06 edit and instruction routes."""
import copy
import json
from uuid import uuid4

import pytest

from tests.test_s12_source_evidence import A, B, solo, lanac, case, receive
from tests.test_n06_client_reply import _resp
from tests.beni_night.s10_revision_fixture import install
from tests.beni_night.s10_instruction_fixture import NOTE
from tests.beni_night.paths import session_root


def assert_exact_correction(base,current):
    assert current['id']==base['id']
    assert current['tekst']==base['tekst'].replace('18.000','20.000',1)
    assert NOTE in current['tekst']
    assert current['rev']==base['rev']+1


@pytest.mark.parametrize('field,value',[
    ('id','other-draft'),('tekst','Iznos 20.000. '+NOTE+' Nezatražen Prilog B.'),
    ('tekst','Iznos 20.000.'),('rev',4),
])
def test_exact_correction_checker_rejects_unrequested_changes(field,value):
    base={'id':'synthetic-draft','tekst':'Iznos 18.000. '+NOTE,'rev':2}
    current={**base,'tekst':base['tekst'].replace('18.000','20.000'),'rev':3}
    assert_exact_correction(base,current)
    current[field]=value
    with pytest.raises(AssertionError):assert_exact_correction(base,current)


def test_narrow_instruction_preserves_whole_text_note_identity_and_source_history(case,monkeypatch):
    k,b,pid=case
    jid,doc=receive(k,b,pid,'minutes_v1.txt','S12-CORRECTION-SOURCE')
    revision_calls=install(monkeypatch)
    import routers.multi_agent as ma
    generated=[]
    initial='Poštovani, iznos je 18.000 dinara. Dokument nije poslat.'
    def model(_client,_system,message):
        assert '20.000 dinara' in message
        generated.append(message)
        return _resp(initial)
    monkeypatch.setattr(ma,'_pozovi_agent_api',model)
    reply=k.post('/api/agents/run',headers=A,json={'agent':'drafting','predmet_id':pid,
        'task':'SYNTHETIC interni odgovor za pregled.', 'namena':'odgovor_klijentu',
        'poruka_klijenta':'SYNTHETIC molim pregled zapisnika.'})
    assert reply.status_code==200,reply.text
    sid=reply.json()['staging_id'];path='/api/staging/'+sid
    first=k.get(path,headers=A).json()
    assert first['rev']==1 and first['tekst']==initial
    note=k.patch(path+'/tekst',headers=A,json={'tekst':initial+'\n'+NOTE,
        'rev':first['rev'],'sha256':first['sha256']})
    assert note.status_code==200,note.text
    base=k.get(path,headers=A).json()
    assert base['rev']==2 and base['tekst']==initial+'\n'+NOTE
    # Frozen independent expectation, not the replacement returned by the double.
    expected=base['tekst'].replace('18.000','20.000',1)
    body={'request_id':str(uuid4()),'base_rev':base['rev'],'base_sha256':base['sha256'],
        'instruction':'Promeni samo iznos sa 18.000 na 20.000. Sačuvaj napomenu.'}
    changed=k.post(path+'/instruction',headers=A,json=body)
    assert changed.status_code==200,changed.text
    current=k.get(path,headers=A).json()
    assert_exact_correction(base,current)
    assert current['id']==base['id']==sid and current['predmet_id']==pid
    assert current['tekst']==expected and NOTE in current['tekst']
    assert current['rev']==3==base['rev']+1
    assert len(current['revisions'])==len(base['revisions'])+1
    assert current['revisions'][:-1]==base['revisions']
    assert len(revision_calls)==1 and len(generated)==1
    assert current['status']=='pending' and current['client_reply']['odobrenje'] is None
    assert k.post(path+'/instruction',headers=A,json=body).status_code==200
    assert k.get(path,headers=A).json()['tekst']==expected
    assert k.get(path,headers=A).json()['rev']==3 and len(revision_calls)==1
    delta=k.get(path+'/revisions/diff?base_rev=2&target_rev=3',headers=A)
    assert delta.status_code==200,delta.text
    assert delta.json()['base']['tekst']==base['tekst'] and delta.json()['target']['tekst']==expected
    assert k.get(path,headers=B).status_code==404
    before=copy.deepcopy(next(r for r in b.tabele['staging_memory'] if r['id']==sid))
    _,new_doc=receive(k,b,pid,'minutes_v2.txt','S12-CORRECTION-NEW-VERSION')
    assert new_doc['id']!=doc['id']
    old=k.get(path,headers=A).json()
    assert old['tekst']==expected and old['rev']==3 and old['id']==sid
    assert old['client_reply']['stanje_izvora']!='AKTUELNI_SNAPSHOT'
    assert next(r for r in b.tabele['staging_memory'] if r['id']==sid)==before
    # A stale source blocks another instruction without an extra provider call.
    denied=k.post(path+'/instruction',headers=A,json={**body,'request_id':str(uuid4()),
        'base_rev':old['rev'],'base_sha256':old['sha256']})
    assert denied.status_code==409,denied.text
    assert len(revision_calls)==1 and len(generated)==1
    assert not b.tabele.get('billing_entries') and not b.tabele.get('fakture')
    folder=session_root()/'evidence'/'s12-step3';folder.mkdir(parents=True,exist_ok=True)
    (folder/'correction.json').write_text(json.dumps({'status':'PASS','matter':pid,'draft':sid,
        'source_job':jid,'old_document':doc['id'],'new_document':new_doc['id'],
        'base':base,'expected_whole_text':expected,'saved':current,'after_source_change':old,
        'stale_instruction_http':denied.status_code,'generation_calls':len(generated),
        'revision_calls':len(revision_calls),'same_id':current['id']==base['id']==sid,
        'new_revisions':current['rev']-base['rev'],
        'source_change_preserves_record':next(r for r in b.tabele['staging_memory'] if r['id']==sid)==before,
        'lawyer_acceptance':'NOT_RUN',
        'scope':'actual ASGI/intake/worker/writers; synthetic Auth/DB/Storage/model'},
        ensure_ascii=False,indent=2),encoding='utf-8')


def test_code_off_keeps_ordinary_draft_readable_without_instruction_or_new_work(case,monkeypatch):
    k,b,pid=case
    receive(k,b,pid,'minutes_v1.txt','S12-OFF-SOURCE')
    import routers.multi_agent as ma
    import services.quality_gate as quality
    calls=[]
    def model(*args):
        calls.append(1)
        return _resp('SYNTHETIC iznos 18.000. Samo interni pregled.')
    async def local_quality(*args,**kwargs):
        return {'confidence_score':0.0,'detail':{'synthetic_transport_double':True}}
    monkeypatch.setattr(ma,'_pozovi_agent_api',model)
    monkeypatch.setattr(quality,'evaluate_draft_quality',local_quality)
    monkeypatch.delenv('VINDEX_BENI_DRAFT_INSTRUCTIONS_ENABLED',raising=False)
    monkeypatch.delenv('VINDEX_BENI_DRAFT_REVISIONS_ENABLED',raising=False)
    reply=k.post('/api/agents/run',headers=A,json={'agent':'drafting','predmet_id':pid,
        'task':'SYNTHETIC pregled.', 'namena':'odgovor_klijentu','poruka_klijenta':'SYNTHETIC poruka.'})
    assert reply.status_code==200,reply.text
    path='/api/staging/'+reply.json()['staging_id']
    initial=k.get(path,headers=A).json()
    before=copy.deepcopy(b.tabele)
    denied=k.post(path+'/instruction',headers=A,json={'request_id':str(uuid4()),
        'base_rev':initial['rev'],'base_sha256':initial['sha256'],'instruction':'Promeni samo iznos na 20.000.'})
    assert denied.status_code==404,denied.text
    assert k.get(path+'/revisions/diff?base_rev=1&target_rev=1',headers=A).status_code==404
    assert k.get(path,headers=A).json()['tekst']==initial['tekst']
    assert b.tabele==before and calls==[1], 'OFF must not mutate or invoke the provider'
