"""Owned PG17 + canonical raw migrations. Auth GUC is a LAB stand-in,
not GoTrue, and direct psycopg is not a PostgREST/Auth acceptance proof.
"""
import hashlib
import json
import os
from pathlib import Path
import secrets
import tempfile
from uuid import uuid4

import psycopg
from psycopg.types.json import Jsonb
import pytest

from scripts.s13_finance_lab.owned import OwnedPostgres
from scripts.s13_finance_lab import schema

ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS = ["073_intake_foundations.sql", "074_intake_phase1a.sql",
              "093_intake_job_segments.sql", "094_case_assimilation.sql",
              "095_intake_bulletproofing.sql", "167_intake_confirmed_fields.sql", "168_intake_source_review.sql",
              "169_matter_taxonomy.sql", "170_intake_draft.sql", "171_serbian_matter_search.sql", "172_intake_original_warning.sql", "173_intake_ocr_source.sql"]


@pytest.fixture(scope="module")
def cluster():
    # Explicit test-owned child; never discover/adopt an existing cluster.
    from scripts.test_db import pronadji_pg_bin, _pokreni, _exe
    bindir = Path(os.environ['NIGHT01_PG_BIN']) if os.environ.get('NIGHT01_PG_BIN') else pronadji_pg_bin()
    if not bindir or not (bindir/_exe('initdb')).is_file():
        raise RuntimeError('NIGHT01_NATIVE_PG_BIN_REQUIRED')
    if os.environ.get('NIGHT01_RUNTIME'):
        parent = Path(os.environ['NIGHT01_RUNTIME']).resolve()
    else:
        # Fresh test-owned namespace, never adopt the generic suite database.
        owned = Path(tempfile.mkdtemp(prefix='vindex-night01-',dir=os.environ.get('RUNNER_TEMP')))
        parent = owned/'night-01-scan-intake'/'runtime'
        parent.mkdir(parents=True)
        for folder in (owned,parent.parent,parent):folder.chmod(0o711)
    assert parent.name == "runtime" and parent.parent.name == "night-01-scan-intake"
    home = parent / str(uuid4())
    home.mkdir(parents=True, exist_ok=False)
    pg_type = OwnedPostgres
    if hasattr(os,'geteuid') and os.geteuid()==0:
        # The production-parity container runs tests as root. PostgreSQL must
        # run as the already provisioned unprivileged CI postgres OS account.
        assert os.environ.get('GITHUB_ACTIONS')=='true', 'NIGHT01_ROOT_ONLY_IN_EXISTING_CI'
        import pwd,shutil
        account=pwd.getpwnam('postgres');dispatch=shutil.which('runuser')
        assert dispatch, 'NIGHT01_CI_RUNUSER_REQUIRED'
        home.chmod(0o711)
        class RunnerPostgres(OwnedPostgres):
            def command(self,binary,*args,check=True):
                self.check_owner()
                for file in (self.home,self.home/'owner.json',self.home/'password'):
                    if file.exists():
                        assert not file.is_symlink() and (file==self.home or file.parent==self.home)
                        os.chown(file,account.pw_uid,account.pw_gid)
                result=_pokreni([dispatch,'-u','postgres','--',str(self.bin/_exe(binary)),*map(str,args)],timeout=60)
                if check and result.returncode:
                    raise RuntimeError('NIGHT01_CI_PG_COMMAND_FAILED_'+binary)
                return result
        pg_type=RunnerPostgres
    pg = pg_type(home,bindir,home.name)
    files = schema.FILES + ['migrations/114_predmet_tombstone.sql'] + ['migrations/'+n for n in MIGRATIONS]
    proof = {"kind": "NIGHT01_CANONICAL_PG", "auth": "GUC_TEST_DOUBLE", "transport": "PSYCOPG",
             "files": [{"path": n, "bytes":len((ROOT/n).read_bytes()), "sha256": hashlib.sha256((ROOT/n).read_bytes()).hexdigest()} for n in files]}
    try:
        proof["server"] = pg.start()
        with psycopg.connect(**pg.db, autocommit=True) as conn:
            proof["server_version"]=conn.execute("SHOW server_version").fetchone()[0]
            schema.apply(conn, secrets.token_urlsafe(32))
            # Storage is unused; only 073's catalog dependency is a stand-in.
            conn.execute("CREATE SCHEMA storage; CREATE TABLE storage.buckets(id text PRIMARY KEY,name text,public boolean)")
            # Deletion lifecycle column is a canonical predecessor, not a test
            # permission bypass. Apply its original file too (below).
            conn.execute((ROOT/"migrations/114_predmet_tombstone.sql").read_text(encoding="utf-8"))
            for name in MIGRATIONS:
                if name == '169_matter_taxonomy.sql':
                    original=conn.execute("SELECT md5(prosrc) FROM pg_proc WHERE oid='apply_intake_fields(uuid,uuid,jsonb,jsonb,text[])'::regprocedure").fetchone()[0]
                    conn.execute('GRANT EXECUTE ON FUNCTION apply_intake_fields(uuid,uuid,jsonb,jsonb,text[]) TO PUBLIC')
                    with pytest.raises(psycopg.errors.RaiseException,match='INTAKE_FIELDS_PREDECESSOR_REQUIRES_REVIEW'):
                        conn.execute((ROOT/'migrations'/name).read_text(encoding='utf-8'))
                    conn.execute('ROLLBACK')
                    after=conn.execute("SELECT md5(prosrc) FROM pg_proc WHERE oid='apply_intake_fields(uuid,uuid,jsonb,jsonb,text[])'::regprocedure").fetchone()[0]
                    assert after==original
                    assert not conn.execute("SELECT EXISTS(SELECT FROM pg_attribute WHERE attrelid='predmeti'::regclass AND attname='postupak' AND NOT attisdropped)").fetchone()[0]
                    conn.execute('REVOKE EXECUTE ON FUNCTION apply_intake_fields(uuid,uuid,jsonb,jsonb,text[]) FROM PUBLIC')
                    proof['169_acl_negative']={'rejected':True,'function_unchanged':after==original,'no_visible_columns':True}
                if name == '173_intake_ocr_source.sql':
                    legacy=str(uuid4())
                    conn.execute("INSERT INTO intake_jobs(id,source,uploaded_by,content_sha256,storage_path,status,attempts,original_filename,mime_type) VALUES(%s,'scanner','synthetic-legacy',%s,'local-only','awaiting_review',2,'legacy.pdf','application/pdf')",(legacy,'f'*64))
                    before=conn.execute('SELECT status,attempts,content_sha256,mime_type FROM intake_jobs WHERE id=%s',(legacy,)).fetchone()
                conn.execute((ROOT/"migrations"/name).read_text(encoding="utf-8"))
                if name == '173_intake_ocr_source.sql':
                    after=conn.execute('SELECT status,attempts,content_sha256,mime_type,ocr_language FROM intake_jobs WHERE id=%s',(legacy,)).fetchone()
                    assert after[:-1]==before and after[-1] is None
                    proof['173_existing_row_preserved']={'same_state_attempts_hash_mime':True,'language_remains_null':True,'no_auto_resume':True}

        yield pg
    finally:
        proof["failure"] = pg.failure
        proof["cleanup"] = pg.cleanup()
        (home/"manifest.json").write_text(json.dumps(proof, indent=2), encoding="utf-8")


@pytest.fixture
def data(cluster):
    actor, other, matter, job, doc = [str(uuid4()) for _ in range(5)]
    values = {"case_number": "P 123/26", "plaintiff": "Ana Test", "defendant": "Bora Test",
              "court": "Osnovni sud u Beogradu", "amount": "18.000,50 dinara"}
    entities = {k: str(uuid4()) for k in values}
    with psycopg.connect(**cluster.db, autocommit=True) as conn:
        conn.execute("INSERT INTO auth.users(id,email) VALUES(%s,'a@example.invalid'),(%s,'b@example.invalid')", (actor, other))
        conn.execute("INSERT INTO predmeti(id,user_id,naziv,tip,opis) VALUES(%s,%s,'SYNTHETIC','opsti','manual note')", (matter,actor))
        conn.execute("INSERT INTO intake_jobs(id,uploaded_by,content_sha256,storage_path,status,predmet_id,assimilation_complete) VALUES(%s,%s,%s,'local-only','completed',%s,true)", (job,actor,'a'*64,matter))
        conn.execute("INSERT INTO intake_documents(id,intake_job_id,document_type,classification_confidence,classification_method) VALUES(%s,%s,'lawsuit',1,'heuristic')", (doc,job))
        for k,v in values.items():
            conn.execute("INSERT INTO extracted_entities(id,document_id,entity_type,value,confidence,extraction_method,reviewed,corrected_value) VALUES(%s,%s,%s,%s,.99,'regex',true,%s)", (entities[k],doc,k,'WRONG' if k=='amount' else v,v))
    return dict(actor=actor,other=other,matter=matter,job=job,doc=doc,entities=entities,values=values)


def call(cluster, d, expected=None, confirmed=None, replace=None, actor=None):
    if expected is not None:expected={'_source_hash':'a'*64,**expected}
    with psycopg.connect(**cluster.db, autocommit=True) as conn:
        conn.execute("SET ROLE service_role")
        return conn.execute("SELECT apply_intake_fields(%s,%s,%s,%s,%s)",
            (actor or d['actor'],d['job'],Jsonb(expected) if expected is not None else None,
             Jsonb(confirmed) if confirmed is not None else None,replace or [])).fetchone()[0]


def confirmed(preview):
    return [{"id":e["id"],"raw":e["raw"]} for e in preview["reviewed"]]


def test_five_fields_decision_original_provenance_replay_and_fresh_connection(cluster,data):
    d=data; p=call(cluster,d); args=confirmed(p)
    result=call(cluster,d,p["current"],args)
    assert result['values'] == {"broj_predmeta":"P 123/26","tuzilac":"Ana Test","tuzeni":"Bora Test",
                               "sud_naziv":"Osnovni sud u Beogradu","vrednost_spora":"18000.50"}
    # New connection, same body after lost acknowledgement: one decision.
    replay=call(cluster,d,p['current'],args)
    assert replay['decision_id']==result['decision_id'] and replay['replayed']
    with psycopg.connect(**cluster.db) as conn:
        assert conn.execute("SELECT count(*) FROM intake_field_applications WHERE job_id=%s",(d['job'],)).fetchone()[0]==1
        row=conn.execute("SELECT provenance,source_hash FROM intake_field_applications WHERE job_id=%s",(d['job'],)).fetchone()
        assert len(row[0])==5 and row[1]=='a'*64
        amount=next(x for x in row[0] if x['field']=='vrednost_spora')
        assert amount['original_value']=='WRONG' and amount['confirmed_value']=='18.000,50 dinara'
        assert conn.execute("SELECT opis FROM predmeti WHERE id=%s",(d['matter'],)).fetchone()[0]=='manual note'


def test_unreviewed_high_confidence_never_transfers(cluster,data):
    d=data
    with psycopg.connect(**cluster.db,autocommit=True) as conn:
        conn.execute("UPDATE extracted_entities SET reviewed=false WHERE id=%s",(d['entities']['case_number'],))
    p=call(cluster,d)
    assert not any(x['field']=='broj_predmeta' for x in p['reviewed'])
    result=call(cluster,d,p['current'],confirmed(p))
    assert result['values']['broj_predmeta'] is None


def test_conflict_requires_explicit_replacement_and_compare_and_swap(cluster,data):
    d=data
    with psycopg.connect(**cluster.db,autocommit=True) as conn:
        conn.execute("UPDATE predmeti SET tuzilac='MANUAL' WHERE id=%s",(d['matter'],))
    p=call(cluster,d); args=confirmed(p)
    assert call(cluster,d,p['current'],args)['conflict']
    with psycopg.connect(**cluster.db,autocommit=True) as conn:
        assert conn.execute("SELECT count(*) FROM intake_field_applications WHERE job_id=%s",(d['job'],)).fetchone()[0]==0
        conn.execute("UPDATE predmeti SET tuzilac='LATER MANUAL' WHERE id=%s",(d['matter'],))
    with pytest.raises(psycopg.errors.SerializationFailure):call(cluster,d,p['current'],args,['tuzilac'])
    fresh=call(cluster,d)
    assert call(cluster,d,fresh['current'],args,['tuzilac'])['values']['tuzilac']=='Ana Test'


def test_changed_source_snapshot_and_wrong_owner_refused(cluster,data):
    d=data;p=call(cluster,d);args=confirmed(p)
    with psycopg.connect(**cluster.db,autocommit=True) as conn:
        conn.execute("UPDATE extracted_entities SET corrected_value='NEW' WHERE id=%s",(d['entities']['case_number'],))
    with pytest.raises(psycopg.errors.SerializationFailure):call(cluster,d,p['current'],args)
    with pytest.raises(psycopg.errors.NoDataFound):call(cluster,d,actor=d['other'])


def test_same_entity_value_but_changed_original_version_refused(cluster,data):
    d=data;p=call(cluster,d)
    with psycopg.connect(**cluster.db,autocommit=True) as conn:
        conn.execute("UPDATE intake_jobs SET content_sha256=%s WHERE id=%s",('b'*64,d['job']))
    with pytest.raises(psycopg.errors.SerializationFailure):call(cluster,d,p['current'],confirmed(p))


def test_rls_read_and_effective_rpc_privileges(cluster,data):
    d=data;p=call(cluster,d);call(cluster,d,p['current'],confirmed(p))
    with psycopg.connect(**cluster.db,autocommit=True) as conn:
        conn.execute("SET ROLE authenticated")
        conn.execute("SELECT set_config('request.jwt.claims',%s,false)",(json.dumps({'sub':d['actor'],'role':'authenticated'}),))
        assert conn.execute("SELECT count(*) FROM intake_field_applications WHERE job_id=%s",(d['job'],)).fetchone()[0]==1
        conn.execute("SELECT set_config('request.jwt.claims',%s,false)",(json.dumps({'sub':d['other'],'role':'authenticated'}),))
        assert conn.execute("SELECT count(*) FROM intake_field_applications WHERE job_id=%s",(d['job'],)).fetchone()[0]==0
        assert not conn.execute("SELECT has_function_privilege(current_user,'apply_intake_fields(uuid,uuid,jsonb,jsonb,text[])','EXECUTE')").fetchone()[0]


def test_receipt_failure_rolls_back_fields_then_retry(cluster,data):
    d=data;p=call(cluster,d)
    with psycopg.connect(**cluster.db,autocommit=True) as conn:
        conn.execute("CREATE FUNCTION public.night01_reject_receipt() RETURNS trigger LANGUAGE plpgsql AS $$BEGIN RAISE EXCEPTION 'SYNTHETIC_WRITE_FAILURE'; END$$")
        conn.execute("CREATE TRIGGER night01_fail BEFORE INSERT ON intake_field_applications FOR EACH ROW EXECUTE FUNCTION night01_reject_receipt()")
    try:
        with pytest.raises(psycopg.errors.RaiseException):call(cluster,d,p['current'],confirmed(p))
        assert call(cluster,d)['current']==p['current']
    finally:
        with psycopg.connect(**cluster.db,autocommit=True) as conn:
            conn.execute("DROP TRIGGER night01_fail ON intake_field_applications; DROP FUNCTION night01_reject_receipt()")
    assert not call(cluster,d,p['current'],confirmed(p))['replayed']


def test_concurrent_confirmation_one_decision(cluster,data):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    d=data;p=call(cluster,d);barrier=Barrier(2,timeout=10)
    def apply():
        barrier.wait()
        return call(cluster,d,p['current'],confirmed(p))
    with ThreadPoolExecutor(max_workers=2) as ex:
        futures=[ex.submit(apply) for _ in range(2)]
        results=[f.result(timeout=20) for f in futures]
    assert len({r['decision_id'] for r in results})==1
    assert sorted(r['replayed'] for r in results)==[False,True]


def test_manual_edit_after_confirm_is_not_overwritten_on_replay_and_purge_not_blocked(cluster,data):
    d=data;p=call(cluster,d);first=call(cluster,d,p['current'],confirmed(p))
    with psycopg.connect(**cluster.db,autocommit=True) as conn:
        conn.execute("UPDATE predmeti SET tuzilac='LATER MANUAL' WHERE id=%s",(d['matter'],))
    assert call(cluster,d,p['current'],confirmed(p))['decision_id']==first['decision_id']
    assert call(cluster,d)['current']['tuzilac']=='LATER MANUAL'
    with psycopg.connect(**cluster.db,autocommit=True) as conn:
        conn.execute('DELETE FROM predmeti WHERE id=%s',(d['matter'],))
        assert conn.execute('SELECT count(*) FROM intake_field_applications WHERE job_id=%s',(d['job'],)).fetchone()[0]==0


def test_receipt_cannot_be_reused_after_owner_reassignment(cluster,data):
    d=data;p=call(cluster,d);call(cluster,d,p['current'],confirmed(p))
    with psycopg.connect(**cluster.db,autocommit=True) as conn:
        conn.execute('UPDATE intake_jobs SET uploaded_by=%s WHERE id=%s',(d['other'],d['job']))
        conn.execute('UPDATE predmeti SET user_id=%s WHERE id=%s',(d['other'],d['matter']))
    with pytest.raises(psycopg.errors.SerializationFailure):
        call(cluster,d,p['current'],confirmed(p),actor=d['other'])


def test_additive_source_review_persists_with_unchanged_rls(cluster,data):
    from shared.intake_review_context import review_context
    d=data;ctx=review_context('SUDSKI POZIV. Dopuna u roku od 8 dana od prijema.',
        {'source_id':d['job'],'original_sha256':'a'*64})
    with psycopg.connect(**cluster.db,autocommit=True) as conn:
        assert conn.execute('SELECT source_review FROM intake_documents WHERE id=%s',(d['doc'],)).fetchone()[0] is None
        conn.execute('SET ROLE service_role')
        conn.execute('UPDATE intake_documents SET source_review=%s WHERE id=%s',(Jsonb(ctx),d['doc']))
    with psycopg.connect(**cluster.db,autocommit=True) as conn:
        assert conn.execute('SELECT source_review FROM intake_documents WHERE id=%s',(d['doc'],)).fetchone()[0]==ctx
        conn.execute('SET ROLE authenticated')
        conn.execute("SELECT set_config('request.jwt.claims',%s,false)",(json.dumps({'sub':d['other'],'role':'authenticated'}),))
        assert conn.execute('SELECT source_review FROM intake_documents WHERE id=%s',(d['doc'],)).fetchall()==[]


def test_known_nonparnica_does_not_publish_plaintiff_defendant_fields(cluster,data):
    d=data
    with psycopg.connect(**cluster.db,autocommit=True) as conn:
        conn.execute("UPDATE predmeti SET postupak='krivicni' WHERE id=%s",(d['matter'],))
    p=call(cluster,d)
    with pytest.raises(psycopg.DatabaseError) as failure:call(cluster,d,p['current'],confirmed(p))
    assert failure.value.sqlstate=='PT422'
    assert call(cluster,d)['current']==p['current']
    subset=[{'id':e['id'],'raw':e['raw']} for e in p['reviewed'] if e['field']=='broj_predmeta']
    assert call(cluster,d,p['current'],subset)['values']['broj_predmeta']=='P 123/26'


def test_catalog_roles_match_real_postgres_constraints_and_old_rows_remain_unclassified(cluster,data):
    from shared.case_taxonomy import PROCEDURES
    d=data
    with psycopg.connect(**cluster.db,autocommit=True) as conn:
        assert conn.execute('SELECT postupak,zahtev,faza,nasa_stranka_uloga FROM predmeti WHERE id=%s',(d['matter'],)).fetchone()==(None,None,None,None)
        for proc,(_,roles) in PROCEDURES.items():
            for role in roles:
                conn.execute('UPDATE predmeti SET postupak=%s,nasa_stranka_uloga=%s,nasa_stranka_ime=%s WHERE id=%s',(proc,role,'Ana Test',d['matter']))
                assert conn.execute('SELECT nasa_stranka_uloga FROM predmeti WHERE id=%s',(d['matter'],)).fetchone()[0]==role
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute("UPDATE predmeti SET postupak='krivicni',nasa_stranka_uloga='tuzilac' WHERE id=%s",(d['matter'],))


@pytest.mark.parametrize('raw,expected', [('18.000 dinara','18000.00'),('20.000,01 RSD','20000.01'),('1200.50','1200.50')])
def test_decimal(cluster,raw,expected):
    with psycopg.connect(**cluster.db) as conn:
        assert conn.execute('SELECT intake_rsd_decimal(%s)',(raw,)).fetchone()[0]==expected


@pytest.mark.parametrize('raw',['18?000','1.200 EUR','10-20','NaN'])
def test_ambiguous_amount_refused(cluster,raw):
    with psycopg.connect(**cluster.db) as conn:
        with pytest.raises(psycopg.errors.InvalidParameterValue):conn.execute('SELECT intake_rsd_decimal(%s)',(raw,))


def test_draft_durable_readback_cas_rls_no_matter_creation(cluster,data):
    d=data;payload={'fields':{'nov-naziv':'UNFINISHED A','nov-opis':'manual note'},'jobs':[d['job']]}
    def rpc(actor,expected=None,content=None):
        with psycopg.connect(**cluster.db,autocommit=True) as c:
            c.execute('SET ROLE service_role')
            return c.execute('SELECT intake_draft(%s,%s,%s)',(actor,expected,Jsonb(content) if content is not None else None)).fetchone()[0]
    assert rpc(d['actor'])['saved'] is None
    first=rpc(d['actor'],0,payload);assert first['version']==1
    assert rpc(d['actor'],0,payload)['version']==1 # lost acknowledgement
    assert rpc(d['actor'])['saved']==payload # new connection, no process memory
    assert rpc(d['other'])['saved'] is None
    with pytest.raises(psycopg.errors.SerializationFailure):rpc(d['actor'],0,{'fields':{'nov-naziv':'overwrite'},'jobs':[]})
    with pytest.raises(psycopg.errors.NoDataFound):rpc(d['other'],0,payload)
    with psycopg.connect(**cluster.db,autocommit=True) as c:
        assert c.execute('SELECT count(*) FROM predmeti WHERE user_id=%s',(d['actor'],)).fetchone()[0]==1
        c.execute('SET ROLE authenticated');c.execute("SELECT set_config('request.jwt.claim.sub',%s,false)",(d['other'],))
        assert c.execute('SELECT * FROM intake_drafts').fetchall()==[]
        with pytest.raises(psycopg.errors.InsufficientPrivilege):c.execute('SELECT intake_draft(%s,0,%s)',(d['actor'],Jsonb(payload)))


def test_serbian_search_forms_courts_ownership_tombstone_and_unchanged_original(cluster,data):
    from shared.matter_search import fold
    d=data;ids=[str(uuid4()) for _ in range(3)]
    with psycopg.connect(**cluster.db,autocommit=True) as c:
        c.execute("UPDATE predmeti SET naziv='Јовић и Ђорђевић',broj_predmeta='П 123/26',sud_naziv='Суд Чачак' WHERE id=%s",(d['matter'],))
        for i,owner in zip(ids,[d['actor'],d['other'],d['actor']]):
            c.execute("INSERT INTO predmeti(id,user_id,naziv,broj_predmeta,sud_naziv,brisanje_zapoceto) VALUES(%s,%s,'Jović','P-123-26','SUD B',%s)",(i,owner,'2030-01-01' if i==ids[2] else None))
        original=c.execute('SELECT naziv,broj_predmeta,sud_naziv FROM predmeti WHERE id=%s',(d['matter'],)).fetchone()
        c.execute('SET ROLE service_role')
        for query in ['П 123/26','P123/26','P-123-26','P 123 - 26','Јовић','Jović','Jovic']:
            rows=c.execute('SELECT id FROM search_matter_text(%s,%s,10)',(d['actor'],query)).fetchall()
            assert {str(x[0]) for x in rows}=={d['matter'],ids[0]}
        for query in ['Đorđević','Djordjevic','Ђорђевић','Čačak','Cacak','Чачак']:
            assert [str(x[0]) for x in c.execute('SELECT id FROM search_matter_text(%s,%s,10)',(d['actor'],query))]==[d['matter']]
            assert c.execute('SELECT fold_serbian_search(%s)',(query,)).fetchone()[0]==fold(query)
        assert not c.execute('SELECT id FROM search_matter_text(%s,%s,10)',(d['actor'],'%,id.eq.foreign()_')).fetchall()
        c.execute('RESET ROLE')
        assert c.execute('SELECT naziv,broj_predmeta,sud_naziv FROM predmeti WHERE id=%s',(d['matter'],)).fetchone()==original
        c.execute('SET ROLE authenticated')
        with pytest.raises(psycopg.errors.InsufficientPrivilege):c.execute('SELECT * FROM search_matter_text(%s,%s,10)',(d['actor'],'Jovic'))


def test_duplicate_original_boolean_is_owner_and_current_case_scoped(cluster,data):
    d=data
    with psycopg.connect(**cluster.db,autocommit=True) as c:
        c.execute('SET ROLE service_role')
        assert c.execute('SELECT intake_original_seen(%s,%s)',(d['actor'],'a'*64)).fetchone()[0] is True
        assert c.execute('SELECT intake_original_seen(%s,%s)',(d['other'],'a'*64)).fetchone()[0] is False
        assert c.execute('SELECT intake_original_seen(%s,%s)',(d['actor'],'b'*64)).fetchone()[0] is False
        c.execute('UPDATE predmeti SET brisanje_zapoceto=now() WHERE id=%s',(d['matter'],))
        assert c.execute('SELECT intake_original_seen(%s,%s)',(d['actor'],'a'*64)).fetchone()[0] is False
        c.execute('SET ROLE authenticated')
        with pytest.raises(psycopg.errors.InsufficientPrivilege):c.execute('SELECT intake_original_seen(%s,%s)',(d['actor'],'a'*64))


@pytest.fixture
def source_data(cluster,data):
    try:yield data
    finally:
        # Only this test's synthetic rows; leave no claimable scheduling input
        # for the next independent test. This is LAB teardown, not a result.
        with psycopg.connect(**cluster.db,autocommit=True) as c:
            c.execute("UPDATE intake_jobs SET status='failed' WHERE uploaded_by=%s AND idempotency_key IS NOT NULL",(data['actor'],))


def source_job(c,actor,key,language='eng',fingerprint='d'*64,mime='application/pdf'):
    return c.execute('SELECT enqueue_intake_job_with_source(%s,%s,%s,%s,%s,%s,%s,%s,%s)',
        ('dropzone',fingerprint,actor+'/receipt/source',actor,None,key,language,'synthetic.pdf',mime)).fetchone()[0]


def test_ocr_source_atomic_claim_replay_and_rollback(cluster,source_data):
    d=source_data;key='ocr:'+str(uuid4())
    with psycopg.connect(**cluster.db,autocommit=True) as c:
        c.execute('SET ROLE service_role');jid=source_job(c,d['actor'],key)
        assert source_job(c,d['actor'],key)==jid
    with psycopg.connect(**cluster.db,autocommit=True) as c:
        row=c.execute('SELECT ocr_language,mime_type,original_filename FROM intake_jobs WHERE id=%s',(jid,)).fetchone()
        assert row==('eng','application/pdf','synthetic.pdf')
        assert c.execute("SELECT count(*) FROM intake_audit_log WHERE intake_job_id=%s AND event_type='job_created'",(jid,)).fetchone()[0]==1
        assert c.execute("SELECT count(*) FROM events WHERE payload->>'intake_job_id'=%s",(str(jid),)).fetchone()[0]==1
        c.execute('SET ROLE service_role')
        claimed=c.execute("SELECT id,ocr_language,mime_type FROM claim_intake_job('received','preprocessing')").fetchone()
        assert claimed==(jid,'eng','application/pdf')
    key2='ocr-rollback:'+str(uuid4())
    with psycopg.connect(**cluster.db) as c:
        c.execute('SET ROLE service_role');uncommitted=source_job(c,d['actor'],key2)
        with psycopg.connect(**cluster.db) as observer:
            assert observer.execute('SELECT count(*) FROM intake_jobs WHERE id=%s',(uncommitted,)).fetchone()[0]==0
        c.rollback()
    with psycopg.connect(**cluster.db,autocommit=True) as c:
        assert c.execute('SELECT count(*) FROM intake_jobs WHERE idempotency_key=%s',(key2,)).fetchone()[0]==0
        c.execute('SET ROLE service_role');source_job(c,d['actor'],key2)


def test_ocr_source_policy_conflict_unknown_language_and_roles(cluster,source_data):
    d=source_data;key='ocr-conflict:'+str(uuid4())
    with psycopg.connect(**cluster.db,autocommit=True) as c:
        c.execute('SET ROLE service_role');jid=source_job(c,d['actor'],key)
        for args in [dict(language='srp+eng'),dict(fingerprint='e'*64),dict(mime='image/png')]:
            with pytest.raises(psycopg.errors.SerializationFailure):source_job(c,d['actor'],key,**args)
        with pytest.raises(psycopg.errors.InvalidParameterValue):source_job(c,d['actor'],'bad-lang:'+str(uuid4()),language='auto')
        assert c.execute('SELECT ocr_language,content_sha256 FROM intake_jobs WHERE id=%s',(jid,)).fetchone()==('eng','d'*64)
        c.execute('RESET ROLE')
        for role in ['anon','authenticated']:
            c.execute('SET ROLE '+role)
            with pytest.raises(psycopg.errors.InsufficientPrivilege):source_job(c,d['actor'],'role:'+str(uuid4()))
            c.execute('RESET ROLE')


def test_two_source_enqueues_commit_one_policy_job_and_effect(cluster,source_data):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    d=source_data;key='ocr-race:'+str(uuid4());barrier=threading.Barrier(2,timeout=10)
    def enqueue():
        with psycopg.connect(**cluster.db,autocommit=True) as c:
            c.execute('SET ROLE service_role');c.execute("SET statement_timeout='15s'");barrier.wait()
            return source_job(c,d['actor'],key)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures=[pool.submit(enqueue) for _ in range(2)];ids=[f.result(timeout=20) for f in futures]
    assert ids[0]==ids[1]
    with psycopg.connect(**cluster.db) as c:
        assert c.execute('SELECT count(*) FROM intake_jobs WHERE idempotency_key=%s',(key,)).fetchone()[0]==1
        assert c.execute("SELECT count(*) FROM intake_audit_log WHERE intake_job_id=%s AND event_type='job_created'",(ids[0],)).fetchone()[0]==1
