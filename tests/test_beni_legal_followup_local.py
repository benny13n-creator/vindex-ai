"""One explicitly bound synthetic change through existing intake/rules/N06 writer.

No relevance classifier, official feed adapter or new assistant engine. Auth/DB,
mailbox transport and model are controlled doubles; archive storage is SQLite.
"""
import copy,hashlib,json,os
from datetime import date
from email.message import EmailMessage
from tests.beni_night.paths import session_root
from tests.test_beni_legal_archive_recovery import CATALOG,inputs,resumed
from shared.beni_legal_coverage import ArchiveInventory,LegalCoverageLedger
from shared.beni_legal_feed import FeedResult,LawNotice
from tests.test_osb002_solo_tok import A,B,solo
from tests.test_sprint07_email_ingress import lab,signal,review_and_resume
from tests.test_sprint15_ingress import configured
from tests.test_three_vertical_integration import matter
from tests.test_n06_client_reply import _resp


def test_admitted_change_prepares_one_review_and_new_version_preserves_human_decision(lab,monkeypatch,tmp_path):
    folder=tmp_path/'archive';inputs(folder);assert resumed(folder)['status']=='COMPLETE'
    ledger=LegalCoverageLedger(folder/'ledger.sqlite')
    inventory=ArchiveInventory(date(2030,3,15),'SYNTHETIC independent issue catalog',
                               frozenset(x['sha256'] for x in CATALOG['issues']))
    selected=next(n for n in ledger.archive_items(inventory) if n.source_id=='102')
    conn,pid,engine,bank,rule=configured(lab,monkeypatch,occurrences=('law-v1','law-v2'))
    k,db,store,provider,pump,calls,drain=lab
    unrelated,_=matter(k,A)
    unrelated_before=k.get('/api/predmeti/'+unrelated,headers=A).json()
    model_calls=[]
    import routers.multi_agent as ma
    def model(_client,_system,message):
        assert 'SYNTHETIC issue 102' in message
        model_calls.append(message)
        return _resp('SYNTHETIC interna dopuna za pregled. Izvor: broj 102. '
                     'Razlog: eksplicitno vezana promena sintetičkog izvora zahteva proveru nacrta. '
                     'Bez pravnog zaključka, potvrde roka ili slanja.')
    monkeypatch.setattr(ma,'_pozovi_agent_api',model)

    def deliver(notice,occ):
        # Exact matter/owner/rule binding was confirmed above; never inferred from XML.
        msg=EmailMessage();msg['From']='synthetic@example.invalid';msg['To']='local@example.invalid'
        msg['Subject']='SYNTHETIC explicitly bound publication '+occ
        msg.set_content('SYNTHETIC message: interna dopuna samo za pregled. '
                        'Razlog: potvrđena veza promene broja102 sa ovim predmetom. Ništa ne šaljite.')
        source=('SYNTHETIC PUBLIC SOURCE '+notice.source_id+'\n'+notice.source_url+'\n'+
                notice.title+'\nPublication SHA256: '+notice.snapshot_hash)
        msg.add_attachment(source.encode(),maintype='text',subtype='plain',filename='publication-102.txt')
        event=signal(occ,change='SYNTHETIC-publication-'+occ)
        provider.messages[event['message_id']]=msg.as_bytes()
        engine.notify(conn,event,provider.proof(conn,event))
        assert engine.step(conn,occ)=='NEEDS_REVIEW'
        review_and_resume(lab,conn,engine,occ)
        assert engine.step(conn,occ)=='COMPLETED'
        data=json.loads(store.get(conn,occ)['data'])
        prep=k.get('/api/staging/'+data['staging_id'],headers=A).json()['preparation']
        assert prep['state']=='READY_FOR_REVIEW' and prep['preparation_rule']['id']==rule['id']
        result=k.get('/api/staging/'+prep['result_id'],headers=A).json()
        assert result['predmet_id']==pid and result['status']=='pending'
        assert 'broj 102' in result['tekst'] and 'Razlog:' in result['tekst']
        assert result['client_reply']['izvori']['dokumenti']
        assert result['client_reply']['odobrenje'] is None
        assert k.get('/api/staging/'+result['id'],headers=B).status_code==404
        count=len(model_calls)
        engine.notify(conn,event,provider.proof(conn,event))
        assert engine.step(conn,occ)=='COMPLETED' and len(model_calls)==count
        assert k.get('/api/staging/'+data['staging_id'],headers=A).json()['preparation']['result_id']==result['id']
        return result

    first=deliver(selected,'law-v1')
    assert len(model_calls)==1
    note='SYNTHETIC ljudska napomena: prvo proveriti obim izvora.'
    saved=k.patch('/api/staging/'+first['id']+'/tekst',headers=A,
        json={'tekst':first['tekst']+'\n'+note,'rev':first['rev'],'sha256':first['sha256']})
    assert saved.status_code==200,saved.text
    assert k.post('/api/staging/'+first['id']+'/reject',headers=A).status_code==200
    first_row=copy.deepcopy(next(r for r in db.tabele['staging_memory'] if r['id']==first['id']))
    changed_text=selected.title+' SYNTHETIC revised source version 2.'
    changed=LawNotice(selected.source_id,selected.source_url,selected.published_on,changed_text,
                      hashlib.sha256(changed_text.encode()).hexdigest())
    updated_inventory=ArchiveInventory(inventory.day,'SYNTHETIC revised issue catalog',
        frozenset((inventory.fingerprints-{selected.snapshot_hash})|{changed.snapshot_hash}))
    body=tuple(changed if n.source_id=='102' else n for n in ledger.archive_items(inventory))
    assert ledger.accept_archive_day(updated_inventory,FeedResult('ok',body,len(body))) is False
    assert ledger.coverage(inventory.day,inventory.day).through is None
    # A known individual change can be reviewed without claiming archive completeness.
    second=deliver(changed,'law-v2')
    old=k.get('/api/staging/'+first['id'],headers=A).json()
    assert old['status']=='rejected' and note in old['tekst']
    assert old['client_reply']['stanje_izvora']!='AKTUELNI_SNAPSHOT'
    assert next(r for r in db.tabele['staging_memory'] if r['id']==first['id'])==first_row
    assert second['id']!=first['id'] and len(model_calls)==2
    assert k.get('/api/predmeti/'+unrelated,headers=A).json()==unrelated_before
    assert not [r for r in db.tabele['staging_memory'] if r.get('predmet_id')==unrelated]
    assert not db.tabele.get('rokovi') and db.s07_effects['smtp_attempts']==0
    output=session_root()/'evidence'/os.environ.get('BENI_NIGHT_PROOF_LABEL','legal-followup')
    output.mkdir(parents=True,exist_ok=True)
    (output/'followup.json').write_text(json.dumps({'status':'PASS','source_id':selected.source_id,
        'rule_id':rule['id'],'related_matter':pid,'unrelated_matter':unrelated,
        'first_result':first['id'],'second_result':second['id'],'first_human_status':old['status'],
        'first_source_state':old['client_reply']['stanje_izvora'],'old_record_unchanged':True,
        'first_saved_record':first_row,
        'second_saved_record':next(r for r in db.tabele['staging_memory'] if r['id']==second['id']),
        'second_authenticated_readback':second,
        'local_model_calls':len(model_calls),'smtp_attempts':db.s07_effects['smtp_attempts'],
        'archive_completeness_after_version_change':'INCOMPLETE',
        'scope':'SQLite archive; normal API/intake/worker/rule/staging writer with synthetic Auth/DB/model and explicitly bound synthetic ingress; no official relevance or source qualification'},indent=2)+'\n')
