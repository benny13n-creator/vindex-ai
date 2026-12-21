"""Real owned PG17/canonical audit: commit, fresh process, RLS and cleanup.

Auth is a synthetic ASGI dependency; SQL transport is psycopg, not GoTrue/REST.
"""
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
from datetime import datetime,timedelta,timezone
from uuid import uuid4
import psycopg
import pytest
from scripts.s13_finance_lab import schema
from tests.night01_obligations_pg import Client
from tests.test_night01_fields_postgres import cluster  # owned lifecycle, including root CI dispatch

ROOT=Path(__file__).resolve().parents[1]
FILES=['migrations/005_rocista.sql','migrations/043_security_bulletproof.sql',
       'migrations/081_audit_immutable_prev_hash_unique.sql']


def test_real_commit_fresh_process_readback_rls_and_immutable_history(monkeypatch,cluster):
    pg=cluster;home=pg.runtime
    proof={'schema':schema.manifest(),'additional_schema':[],'cleanup_owner':'existing_cluster_fixture/manifest.json'}
    import hashlib
    for name in FILES:proof['additional_schema'].append({'path':name,'sha256':hashlib.sha256((ROOT/name).read_bytes()).hexdigest()})
    try:
        proof['server']=pg.proof
        password=secrets.token_urlsafe(32)
        actor,other,matter,hearing=[str(uuid4()) for _ in range(4)]
        day=(datetime.now(timezone.utc)+timedelta(days=2)).date()
        with psycopg.connect(**pg.db,autocommit=True) as conn:
            from psycopg import sql
            conn.execute(sql.SQL('ALTER ROLE s13_lab_runtime PASSWORD {}').format(sql.Literal(password)))
            for name in FILES:conn.execute((ROOT/name).read_text(encoding='utf-8'))
            proof['server_version']=conn.execute('SHOW server_version').fetchone()[0]
            conn.execute("INSERT INTO auth.users(id,email) VALUES(%s,'a@example.invalid'),(%s,'b@example.invalid')",(actor,other))
            conn.execute("INSERT INTO predmeti(id,user_id,naziv,tip) VALUES(%s,%s,'SYNTHETIC #9','opsti')",(matter,actor))
            conn.execute("INSERT INTO rocista(id,user_id,predmet_id,sud,datum,vreme) VALUES(%s,%s,%s,'SYNTHETIC COURT',%s,'10:00')",(hearing,actor,matter,day))
        db={**pg.db,'user':'s13_lab_runtime','password':password};transport=Client(db)
        import shared.audit_immutable as audit
        actual_writer=audit.log_action
        from tests.ns005_harness import pripremi,ocisti,TOKENI,zaglavlje
        monkeypatch.setitem(TOKENI,'tok-A',actor);monkeypatch.setitem(TOKENI,'tok-B',other)
        monkeypatch.setenv('VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED','1')
        monkeypatch.setenv('VINDEX_BENI_SOURCE_APPROVAL_ENABLED','0')
        client,_=pripremi(monkeypatch)
        import api,routers.obligations as router
        monkeypatch.setattr(api,'_get_supa',lambda:transport)
        monkeypatch.setattr(router,'_get_supa',lambda:transport)
        monkeypatch.setattr(audit,'log_action',actual_writer)
        try:
            before=client.get('/api/obaveze',headers=zaglavlje('A'))
            assert before.status_code==200,before.text
            item=before.json()['items'][0];assert item['id']==hearing
            body={'local_time':str(day)+'T09:00','source_revision':item['source_revision'],'previous_decision_id':None}
            url='/api/obaveze/rociste/'+hearing+'/podsetnik'
            # Commit succeeds; application loses the writer acknowledgement.
            import shared.obligations as service
            original=service.record_choice
            async def lost(*args):await original(*args);return None
            monkeypatch.setattr(service,'record_choice',lost)
            response=client.post(url,headers=zaglavlje('A'),json=body)
            assert response.status_code==200,response.text
            choice=response.json()['reminder'];assert choice['state']=='SCHEDULED'
            with psycopg.connect(**db) as independent:
                independent.execute('SET LOCAL ROLE service_role')
                saved=independent.execute("SELECT id::text,metadata FROM audit_immutable WHERE action='obaveza_podsetnik_izabran'").fetchall()
                assert len(saved)==1 and saved[0][0]==choice['decision_id']
            child=subprocess.run([sys.executable,'-m','tests.night01_obligations_pg'],input=json.dumps({'db':db,'actor':actor}),text=True,capture_output=True,cwd=ROOT,timeout=30)
            assert child.returncode==0,'FRESH_PROCESS_READBACK_FAILED'  # never print connection/stdin
            reopened=json.loads(child.stdout)['items'][0]
            assert reopened['id']==hearing and reopened['reminder']==choice
            assert client.post(url,headers=zaglavlje('A'),json=body).json()['reminder']==choice
            assert client.get('/api/obaveze',headers=zaglavlje('B')).json()['items']==[]
            assert client.post(url,headers=zaglavlje('B'),json=body).status_code==404
            with psycopg.connect(**db,autocommit=True) as conn:
                conn.execute('SET ROLE authenticated');conn.execute("SELECT set_config('request.jwt.claims',%s,false)",(json.dumps({'sub':other,'role':'authenticated'}),))
                assert conn.execute('SELECT id FROM rocista WHERE id=%s',(hearing,)).fetchall()==[]
                assert conn.execute('SELECT id FROM audit_immutable').fetchall()==[]
                conn.execute('RESET ROLE');conn.execute('SET ROLE service_role')
                assert conn.execute("SELECT count(*) FROM audit_immutable WHERE action='obaveza_podsetnik_izabran'").fetchone()[0]==1
                with pytest.raises(psycopg.errors.RaiseException):conn.execute('UPDATE audit_immutable SET action=action WHERE id=%s',(choice['decision_id'],))
            proof.update(result='PASS',auth='ASGI_AUTH_DOUBLE_AND_PG_AUTH_GUC',transport='PSYCOPG_NOT_POSTGREST',
                commit_seen_independently=True,ack_lost_resolved=True,fresh_process_same_choice=True,replay_rows=1,
                other_actor_rows=0,rls_foreign_hearing_rows=0,rls_private_audit_rows=0,immutable_update_denied=True,
                hearing_id=hearing,decision_id=choice['decision_id'],external_provider_calls=0)
        finally:client.close();ocisti()
    finally:
        proof['failure']=pg.failure
        (home/'obligations-manifest.json').write_text(json.dumps(proof,indent=2),encoding='utf-8')
        print('OWNED_OBLIGATIONS_MANIFEST',home/'obligations-manifest.json')
