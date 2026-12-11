"""Normal authenticated N5/N6 HTTP calls and independent persistent PG readback."""
import csv
from decimal import Decimal
import io
import json
from uuid import uuid4

import httpx
import psycopg


def observe(db,refs):
    # Independent connection, read-only; never an application write substitute.
    with psycopg.connect(**db,autocommit=True) as conn:
        conn.execute('SET default_transaction_read_only=on')
        entries=conn.execute('SELECT id::text,user_id::text,predmet_id::text,iznos_rsd,obracunato,faktura_id::text,opis FROM billing_entries ORDER BY id').fetchall()
        return {'entries':[{'id':r[0],'actor':r[1],'matter':r[2],'amount_rsd':str(r[3]),'billed':r[4],
                            'invoice':r[5],'description':r[6]} for r in entries],
            'invoices':conn.execute('SELECT count(*) FROM fakture').fetchone()[0],
            'completed_requests':conn.execute("SELECT count(*) FROM v2_mutation_idempotency WHERE state='COMPLETED'").fetchone()[0],
            'work':conn.execute('SELECT id::text,predmet_id::text,status,komentar FROM zadaci WHERE id=%s',(refs['work'],)).fetchone()}


def require(response,status):
    assert response.status_code==status, 'S13_HTTP_EXPECTED_'+str(status)+'_GOT_'+str(response.status_code)
    return response.json()


def run(client,tokens,rest,db,refs,expected,restart,save):
    a={'Authorization':'Bearer '+tokens['actor_a']};b={'Authorization':'Bearer '+tokens['actor_b']}
    def ledger():return require(client.get('/billing/entries',headers=a,params={'predmet_id':refs['matter']}),200)
    body={'predmet_id':refs['matter'],'opis':'SYNTHETIC approved review work:'+refs['work']+' draft:'+refs['draft'],
          'tip':'ostalo','iznos_rsd':expected['amount_rsd'],'datum':expected['fee_date']}
    initial=observe(db,refs)
    assert initial['entries']==[] and initial['invoices']==0
    # Reading a reviewed result/work does not authorize a financial entry.
    draft=require(client.get('/api/staging/'+refs['draft'],headers=a),200)
    assert draft['tekst']==expected['reviewed_text'] and draft['predmet_id']==refs['matter']
    assert draft['izmenio_advokat'] and draft['status']=='pending'
    assert ledger()['entries']==[]
    assert client.post('/billing/entries',json=body).status_code==401
    assert client.post('/billing/entries',headers=b,json=body).status_code==404
    assert client.post('/billing/entries',headers=a,json={'predmet_id':refs['matter'],'opis':'SYNTHETIC missing price'}).status_code==422
    assert observe(db,refs)['entries']==[]
    # Direct real RLS controls, independent of the API's owner predicate.
    direct=httpx.Client(base_url=rest,trust_env=False,timeout=10)
    for token,uid in ((tokens['actor_a'],refs['actor_a']),(tokens['actor_b'],refs['actor_b'])):
        rows=direct.get('/predmeti',params={'id':'eq.'+refs['matter'],'select':'id'},headers={'Authorization':'Bearer '+token})
        assert rows.status_code==200
        assert len(rows.json())==(1 if uid==refs['actor_a'] else 0)
    key=str(uuid4());headers={**a,'Idempotency-Key':key}
    # This explicit N5 POST models the owner's human decision; no model,
    # reviewed draft or timer silently makes that decision.
    accepted=require(client.post('/billing/entries',headers=headers,json=body),200)
    committed=observe(db,refs)
    assert len(committed['entries'])==expected['expected_entries']==1
    entry=committed['entries'][0]
    assert entry['id']==accepted['entry']['id'] and entry['matter']==refs['matter'] and entry['actor']==refs['actor_a']
    assert Decimal(entry['amount_rsd'])==Decimal(expected['amount_rsd'])
    assert entry['billed'] is expected['expected_billed'] and entry['invoice'] is None
    assert committed['invoices']==0 and committed['completed_requests']==1
    for token,visible in ((tokens['actor_a'],1),(tokens['actor_b'],0)):
        response=direct.get('/billing_entries',params={'id':'eq.'+entry['id'],'select':'id,iznos_rsd'},headers={'Authorization':'Bearer '+token})
        assert response.status_code==200 and len(response.json())==visible
    # Repeated click/re-delivery: identical key/body, same committed result.
    again=client.post('/billing/entries',headers=headers,json=body)
    assert again.status_code==200 and again.headers.get('idempotent-replayed')=='true'
    assert again.json()['entry']['id']==entry['id'] and observe(db,refs)==committed
    first=require(client.get('/__s13/observation',headers=a),200)
    assert first['network']['denied']==0 and first['network']['canary_denied']==2
    restarted=restart()
    second=require(client.get('/__s13/observation',headers=a),200)
    assert first['pid']!=second['pid'] and second['pid']==restarted
    replay=client.post('/billing/entries',headers=headers,json=body)
    assert replay.status_code==200 and replay.headers.get('idempotent-replayed')=='true'
    assert replay.json()['entry']['id']==entry['id'] and observe(db,refs)==committed
    assert client.post('/billing/entries',headers=headers,json={**body,'iznos_rsd':'999.99'}).status_code==409
    assert observe(db,refs)==committed
    step5={'status':'PASS','before_approval':initial,'after_explicit_n5_approval':committed,
           'after_restart':observe(db,refs),'request_key':key,'pid_before':first['pid'],'pid_after':second['pid'],
           'currency':expected['currency'],'currency_basis':'canonical iznos_rsd NUMERIC and N5 RSD-only contract',
           'network_before_restart':first['network'],'auth_scope':first['auth_scope'],
           'approval_scope':'synthetic owner explicit authenticated N5 POST, not real lawyer/bank/SEF acceptance'}
    save('step5.json',step5)  # gate6 is never entered before this PASS

    done=require(client.patch('/api/zadaci/'+refs['work']+'/status',headers=a,json={'status':'zavrseno',
        'komentar':'SYNTHETIC reviewed draft '+refs['draft']+'; approved fee entry '+entry['id']}),200)
    state=observe(db,refs)
    assert state['work'][0]==refs['work'] and state['work'][1]==refs['matter'] and state['work'][2]=='zavrseno'
    assert entry['id'] in state['work'][3] and refs['draft'] in state['work'][3]
    current=ledger()
    assert len(current['entries'])==1 and current['entries'][0]['id']==entry['id']
    assert Decimal(str(current['ukupno_rsd']))==Decimal(expected['amount_rsd'])
    export=client.get('/billing/report/csv',headers=a,params={'od':expected['fee_date'],'do':expected['fee_date']})
    assert export.status_code==200
    rows=list(csv.DictReader(io.StringIO(export.content.decode('utf-8-sig')),delimiter=';'))
    assert len(rows)==1
    row=rows[0]
    assert row['Predmet']==expected['matter_name'] and row['Opis']==entry['description']
    assert Decimal(row['Iznos RSD'])==Decimal(entry['amount_rsd'])
    assert row['Obračunato']=='ne' and not row['Faktura ID'] and not row['Status fakture']
    # Same owner, another known matter without approval: not in the report.
    other=require(client.get('/billing/entries',headers=a,params={'predmet_id':refs['other_matter']}),200)
    assert other['entries']==[] and 'SYNTHETIC UNAPPROVED CONTROL' not in export.text
    other_export=client.get('/billing/report/csv',headers=b,params={'od':expected['fee_date'],'do':expected['fee_date']})
    assert other_export.status_code==200 and list(csv.DictReader(io.StringIO(other_export.content.decode('utf-8-sig')),delimiter=';'))==[]
    assert observe(db,refs)['entries']==committed['entries'] and state['invoices']==0
    final=require(client.get('/__s13/observation',headers=a),200)
    assert final['network']['denied']==0 and final['network']['canary_denied']==2
    save('report.csv',export.content,binary=True)
    save('step6.json',{'status':'PASS','draft_id':draft['id'],'draft_text':draft['tekst'],
        'state':state,'ledger':current,'csv_rows':rows,'currency':'RSD','status_semantics':'UNBILLED_NOT_PAID',
        'negative_unapproved_matter':other,'network_after_restart':final['network']})
    direct.close()
    return {'step5':'PASS','step6':'PASS','network':final['network']}
