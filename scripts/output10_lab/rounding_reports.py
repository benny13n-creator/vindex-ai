"""Read existing reports against the caller's newly owned rounding database.

Real PG/RLS; synthetic authenticated dependency and native SQL transport.
This is neither GoTrue nor PostgREST qualification. No writer or calculation.
"""
import csv,hashlib,io,json
from decimal import Decimal
from unittest.mock import patch

import psycopg


def verify(db,actor,foreign,folder):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from routers import billing_reports as reports
    from shared.deps import get_current_user
    from scripts.s13_finance_lab.pg_transport import Client

    def observed():
        with psycopg.connect(**db) as c:
            # Runtime is deliberately NOINHERIT; use the declared reader role,
            # never grant the login direct rights to make the observer pass.
            c.execute('SET LOCAL ROLE authenticated')
            c.execute("SELECT set_config('request.jwt.claims',%s,true)",(json.dumps({'role':'authenticated','sub':actor}),))
            invoices=c.execute("SELECT id::text,broj_fakture,iznos_sa_pdv::text,status FROM fakture WHERE user_id=%s ORDER BY id",(actor,)).fetchall()
            entries=c.execute("SELECT faktura_id::text,iznos_rsd::text,obracunato FROM billing_entries WHERE user_id=%s ORDER BY id",(actor,)).fetchall()
            snapshot=c.execute("SELECT jsonb_build_object('invoices',(SELECT jsonb_agg(to_jsonb(f) ORDER BY id) FROM fakture f),'entries',(SELECT jsonb_agg(to_jsonb(e) ORDER BY id) FROM billing_entries e))::text").fetchone()[0]
        return invoices,entries,hashlib.sha256(snapshot.encode()).hexdigest()

    before=observed();invoices,entries,_=before
    expected_total=sum((Decimal(r[2]) for r in invoices),Decimal(0))
    expected_entries=sorted((r[0],Decimal(r[1])) for r in entries)
    numbers={r[0]:r[1] for r in invoices}
    active={'user_id':actor}
    app=FastAPI();app.include_router(reports.router)
    app.dependency_overrides[get_current_user]=lambda:active
    def native():return Client(db,role='authenticated',sub=active['user_id'])
    with patch.object(reports,'_get_supa',native),TestClient(app) as http:
        ledger=http.get('/billing/report/csv?od=2000-01-01&do=2035-12-31')
        assert ledger.status_code==200,'ROUNDING_LEDGER_HTTP'
        rows=list(csv.DictReader(io.StringIO(ledger.content.decode('utf-8-sig')),delimiter=';'))
        actual=sorted((r['Faktura ID'],Decimal(r['Iznos RSD'])) for r in rows)
        assert actual==expected_entries,'ROUNDING_LEDGER_IDENTITIES_AMOUNTS'
        assert all(r['Broj fakture']==numbers[r['Faktura ID']] and r['Status fakture']=='nacrt' and r['Obračunato']=='da' for r in rows),'ROUNDING_LEDGER_STATUS_NUMBER'
        client=http.get('/billing/report/po-klijentu?od=2000-01-01&do=2035-12-31')
        assert client.status_code==200,'ROUNDING_CLIENT_REPORT_HTTP'
        body=client.json();groups=body['po_klijentu']
        assert len(groups)==1 and groups[0]['broj_faktura']==len(invoices)==24,'ROUNDING_CLIENT_REPORT_IDS'
        assert all(Decimal(str(value))==expected_total for value in (body['ukupno_rsd'],groups[0]['ukupno_rsd'],groups[0]['neplaceno_rsd'])),'ROUNDING_CLIENT_REPORT_TOTAL'
        assert groups[0]['naplaceno_rsd']==0,'ROUNDING_FALSE_PAID'
        active={'user_id':foreign}
        foreign_csv=http.get('/billing/report/csv?od=2000-01-01&do=2035-12-31')
        foreign_report=http.get('/billing/report/po-klijentu?od=2000-01-01&do=2035-12-31')
        assert foreign_csv.status_code==foreign_report.status_code==200,'ROUNDING_FOREIGN_REPORT_HTTP'
        assert not list(csv.DictReader(io.StringIO(foreign_csv.content.decode('utf-8-sig')),delimiter=';')),'ROUNDING_FOREIGN_LEDGER_LEAK'
        assert foreign_report.json()['po_klijentu']==[] and foreign_report.json()['ukupno_rsd']==0,'ROUNDING_FOREIGN_REPORT_LEAK'
    assert observed()==before,'ROUNDING_READONLY_REPORT_CHANGED_STATE'
    (folder/'ledger.csv').write_bytes(ledger.content)
    (folder/'client-report.json').write_text(json.dumps(body,indent=2)+'\n',encoding='utf-8')
    return {'status':'PASS_EXISTING_REPORTS_NATIVE_PG_RLS','invoices':len(invoices),'ledger_entries':len(rows),
      'gross_rsd':format(expected_total,'.2f'),'invoice_ids':[r[0] for r in invoices],
      'ledger_invoice_ids':sorted({r[0] for r in entries}),'ledger_sha256':hashlib.sha256(ledger.content).hexdigest(),
      'foreign_empty':True,'state_unchanged':True,
      'boundary':'ASGI_HTTP_WITH_SYNTHETIC_AUTH_NATIVE_SQL_TRANSPORT; LEDGER_HAS_ENTRY_NET_ONLY; ENTRYLESS_RECURRING_INCLUDED_IN_CLIENT_GROSS_REPORT_NOT_LEDGER; NOT_GOTRUE_POSTGREST'}
