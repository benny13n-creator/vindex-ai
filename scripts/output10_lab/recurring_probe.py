"""Actual recurring HTTP/PG proof; called inside the owned financial LAB."""
import copy,json,threading,time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4
import psycopg

def probe(db,http,headers,cfg,restart,folder,owner,matter,foreign,evidence):
    checks={};tid=str(uuid4());cid=str(uuid4());barriers={}
    evidence.update(checks=checks,barriers=barriers)
    with psycopg.connect(**db,autocommit=True) as c:
        c.execute("INSERT INTO klijenti(id,user_id,ime) VALUES(%s,%s,'SYNTHETIC recurring')",(cid,owner))
        c.execute("INSERT INTO recurring_templates(id,user_id,klijent_id,predmet_id,naziv,ucestalost,iznos_rsd,pdv_procenat,opis,sledeci_datum,created_at,updated_at) VALUES(%s,%s,%s,%s,'SYNTHETIC monthly','mesecno',0.15,10,'SYNTHETIC',DATE '2030-01-31',TIMESTAMPTZ '2030-01-01T12:30:45.123450+00:00',TIMESTAMPTZ '2030-01-01T12:30:45.123450+00:00')",(tid,owner,cid,matter))
    def state():
        with psycopg.connect(**db) as c:
            invoices=c.execute('SELECT id::text,broj_fakture,iznos_bez_pdv::text,pdv_iznos::text,iznos_sa_pdv::text,recurring_period::text,status FROM fakture WHERE recurring_template_id=%s ORDER BY recurring_period',(tid,)).fetchall()
            date=str(c.execute('SELECT sledeci_datum FROM recurring_templates WHERE id=%s',(tid,)).fetchone()[0])
            audits=c.execute("SELECT count(*) FROM audit_immutable WHERE action='faktura_create' AND resource_id IN(SELECT id::text FROM fakture WHERE recurring_template_id=%s)",(tid,)).fetchone()[0]
            entries=c.execute('SELECT count(*) FROM billing_entries WHERE faktura_id IN(SELECT id FROM fakture WHERE recurring_template_id=%s)',(tid,)).fetchone()[0]
            return {'invoices':invoices,'date':date,'audits':audits,'work_entries':entries}
    url='/billing/recurring/'+tid+'/generisi'
    key=str(uuid4());h={**headers,'Idempotency-Key':key,'X-Vindex-Recurring-Period':'2030-01-31'}
    cfg['barrier_keys']=[key];restart()
    with ThreadPoolExecutor(max_workers=2) as pool:
        initial=list(pool.map(lambda _:http.post(url,headers=h),range(2)))
    assert all(r.status_code==201 for r in initial),('RECURRING_CREATE',[r.status_code for r in initial])
    assert initial[0].json()['faktura_id']==initial[1].json()['faktura_id']
    claim=json.loads((Path(folder)/'runtime/claim.json').read_text());assert claim['arrivals']==2
    cfg['barrier_keys']=[];first=initial[0]
    saved=first.json();s=state();assert len(s['invoices'])==1 and s['date']=='2030-02-28' and s['audits']==1 and s['work_entries']==0
    assert s['invoices'][0][2:5]==('0.15','0.01','0.16'),'EXISTING_ROUNDING_CHANGED'
    checks['first_period_canonical_python_amount_no_invented_work_audit_once']='PASS'
    restart()
    with ThreadPoolExecutor(max_workers=2) as pool:replies=list(pool.map(lambda _:http.post(url,headers=h),range(2)))
    assert all(r.status_code==201 and r.json()['faktura_id']==saved['faktura_id'] for r in replies)
    assert state()==s;checks['restart_parallel_replay_same_id_number_schedule_audit']='PASS'
    changed={**h,'X-Vindex-Recurring-Period':'2030-02-28'};assert http.post(url,headers=changed).status_code==409
    with psycopg.connect(**db,autocommit=True) as c:c.execute('UPDATE recurring_templates SET aktivan=false WHERE id=%s',(tid,))
    second_h={**changed,'Idempotency-Key':str(uuid4())}
    assert http.post(url,headers=second_h).status_code==409 and state()==s
    with psycopg.connect(**db,autocommit=True) as c:c.execute('UPDATE recurring_templates SET aktivan=true WHERE id=%s',(tid,))
    assert http.post(url,headers={**second_h,'Authorization':'Bearer SYNTHETIC-Y'}).status_code==404
    assert state()==s;checks['changed_key_body_deactivation_foreign_no_effect']='PASS'
    cfg['hold_after_commit']=True;restart();marker=Path(folder)/'runtime/committed.json';marker.unlink(missing_ok=True)
    pool=ThreadPoolExecutor(max_workers=1);future=pool.submit(http.post,url,headers=second_h)
    try:
        deadline=time.monotonic()+25
        while not marker.exists():
            assert time.monotonic()<deadline,'RECURRING_COMMIT_BARRIER_TIMEOUT';threading.Event().wait(.02)
        committed=state();assert len(committed['invoices'])==2 and committed['date']=='2030-03-28'
        cfg['hold_after_commit']=False;restart()
        try:future.result(timeout=10)
        except Exception:pass
    finally:pool.shutdown(wait=True)
    replay=http.post(url,headers=second_h);assert replay.status_code==201 and replay.json()['faktura_id']==committed['invoices'][1][0]
    assert len(state()['invoices'])==2 and state()['audits']==2;checks['second_period_commit_seen_lost_reply_restart_same_record']='PASS'
    pdf=http.get('/billing/faktura/'+saved['faktura_id']+'/pdf',headers=headers);assert pdf.status_code==200 and pdf.content.startswith(b'%PDF')
    with psycopg.connect(**db,autocommit=True) as c:
        c.execute("UPDATE recurring_templates SET sledeci_datum=DATE '2030-04-30' WHERE id=%s",(tid,))
    stale={**headers,'Idempotency-Key':str(uuid4()),'X-Vindex-Recurring-Period':'2030-03-28'}
    assert http.post(url,headers=stale).status_code==409 and len(state()['invoices'])==2
    checks['schedule_change_stale_event_no_effect_pdf_same_id']='PASS'
    # Before-COMMIT interruption: an independent session must see neither
    # header nor schedule advance. Killing this exact API rolls both back.
    before=state();cfg['hold_before_commit']=True;restart()
    marker=Path(folder)/'runtime/uncommitted.json';marker.unlink(missing_ok=True)
    rollback_h={**headers,'Idempotency-Key':str(uuid4()),'X-Vindex-Recurring-Period':'2030-04-30'}
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending=pool.submit(http.post,url,headers=rollback_h)
        deadline=time.monotonic()+25
        while not marker.exists():
            assert time.monotonic()<deadline,'RECURRING_PRECOMMIT_TIMEOUT';threading.Event().wait(.02)
        assert state()==before
        barriers['before_commit']={'captured':json.loads(marker.read_text()),'observer':before}
        cfg['hold_before_commit']=False;restart()
        try:pending.result(timeout=10)
        except Exception:pass
    assert state()==before
    resumed=http.post(url,headers=rollback_h);assert resumed.status_code==201
    assert len(state()['invoices'])==3 and state()['date']=='2030-05-30' and state()['audits']==3
    checks['recurring_before_commit_api_cut_full_rollback_then_one_recovery']='PASS'
    # Two different keys for one period contend with a separate ordinary
    # invoice. The same owner lock protects numbering across both writers.
    entry=str(uuid4())
    with psycopg.connect(**db,autocommit=True) as c:
        c.execute("INSERT INTO billing_entries(id,user_id,predmet_id,opis,iznos_rsd) VALUES(%s,%s,%s,'SYNTHETIC mixed writer',11.25)",(entry,owner,matter))
    recurring_h={**headers,'Idempotency-Key':str(uuid4()),'X-Vindex-Recurring-Period':'2030-05-30'}
    other_h={**recurring_h,'Idempotency-Key':str(uuid4())}
    ordinary={'predmet_id':matter,'entry_ids':[entry],'klijent_naziv':'SYNTHETIC mixed','pdv_stopa':20,'request_key':str(uuid4())}
    cfg['barrier_keys']=[recurring_h['Idempotency-Key'],ordinary['request_key']];restart()
    holding=psycopg.connect(**db)
    holding.execute("SELECT pg_advisory_xact_lock(hashtextextended('output10-invoice:'||%s,0))",(owner,))
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            fr=pool.submit(http.post,url,headers=recurring_h)
            fo=pool.submit(http.post,'/billing/faktura',headers=headers,json=ordinary)
            try:
                deadline=time.monotonic()+6
                with psycopg.connect(**db,autocommit=True) as observer:
                    while True:
                        waiting=observer.execute("SELECT pid FROM pg_stat_activity WHERE usename='s13_lab_runtime' AND wait_event='advisory' AND (query LIKE '%%billing_invoice_atomic%%' OR query LIKE '%%billing_recurring_atomic%%')").fetchall()
                        if len(waiting)==2:break
                        assert time.monotonic()<deadline,'RECURRING_ORDINARY_TWO_PG_CONTENDERS_NOT_OBSERVED'
                        threading.Event().wait(.01)
                barriers['mixed_writers']={'database_processes':[r[0] for r in waiting],'same_owner_lock_waiters':len(waiting)}
            finally:holding.commit()
            rr,ro=fr.result(),fo.result()
    finally:holding.close()
    assert rr.status_code==201 and ro.status_code==200,(rr.status_code,ro.status_code)
    assert rr.json()['broj_fakture']!=ro.json()['faktura']['broj_fakture']
    assert json.loads((Path(folder)/'runtime/claim.json').read_text())['arrivals']==2
    cfg['barrier_keys']=[];restart()
    assert http.post(url,headers=other_h).status_code==409
    with psycopg.connect(**db) as c:
        assert c.execute('SELECT count(*),count(DISTINCT broj_fakture) FROM fakture WHERE user_id=%s',(owner,)).fetchone()[0]==c.execute('SELECT count(DISTINCT broj_fakture) FROM fakture WHERE user_id=%s',(owner,)).fetchone()[0]
        assert c.execute('SELECT obracunato,faktura_id::text FROM billing_entries WHERE id=%s',(entry,)).fetchone()==(True,ro.json()['faktura']['id'])
    checks['ordinary_recurring_real_two_contenders_unique_numbers_and_same_period_other_key_denied']='PASS'
    # Existing canonical invoice list is the report of draft recurring headers;
    # work-entry CSV intentionally has no fabricated entry for this kind.
    report=http.get('/billing/faktura',headers=headers);assert report.status_code==200
    rows=report.json()['fakture'];matched=[r for r in rows if r['id']==saved['faktura_id']]
    assert len(matched)==1 and matched[0]['broj_fakture']==saved['broj_fakture'] and matched[0]['iznos_sa_pdv']==0.16
    import pymupdf
    with pymupdf.open(stream=pdf.content,filetype='pdf') as doc:text='\n'.join(p.get_text() for p in doc)
    (Path(folder)/'recurring.pdf').write_bytes(pdf.content)
    (Path(folder)/'recurring-pdf-text.txt').write_text(text,encoding='utf-8')
    # Canonical existing renderer uses Python :,.2f (dot decimal), not a
    # localized comma. Check the complete currency-labelled exact amount.
    assert saved['broj_fakture'] in text and 'SYNTHETIC recurring' in text and '0.16 RSD' in text,'RECURRING_PDF_EXACT_ID_CLIENT_TOTAL'
    checks['canonical_draft_invoice_report_and_independent_pdf_text_same_id_amount']='PASS'
    before=state();review=http.get('/__output10/reaper-observation',headers=headers)
    assert review.status_code==200 and review.json()['reaped']==0 and review.json()['checked']>0 and state()==before
    checks['canonical_reaper_actual_pg_never_deletes_valid_entryless_or_unknown_outcome']='PASS'
    return {'checks':checks,'final':state(),'invoice_id':saved['faktura_id'],'barriers':barriers,
      'source':'canonical recurring router; real PG; Auth/native transport explicitly doubled'}
