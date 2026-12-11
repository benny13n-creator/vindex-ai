"""Exact canonical files; no copied billing table, RLS or business function."""
import hashlib
from pathlib import Path
from psycopg import sql
from psycopg.types.json import Jsonb
from uuid import UUID,uuid5

ROOT=Path(__file__).resolve().parents[2]
FILES=['scripts/s13_finance_lab/bootstrap.sql','supabase_setup.sql',
       'migrations/002_klijenti_crm.sql','migrations/003_billing.sql',
       'migrations/015_predmeti_extra_fields.sql','migrations/018_kancelarija.sql',
       'migrations/045_firm_intelligence.sql','migrations/088_staging_memory.sql',
       'migrations/134_v2_mutation_idempotency.sql']

def manifest():
    return [{'path':name,'bytes':len((ROOT/name).read_bytes()),
             'sha256':hashlib.sha256((ROOT/name).read_bytes()).hexdigest(),
             'kind':'LAB_INFRASTRUCTURE' if name.endswith('bootstrap.sql') else 'CANONICAL_RAW_FILE'} for name in FILES]

def apply(conn,password):
    # One transaction: failed canonical dependency never leaves a half schema.
    with conn.transaction():
        for name in FILES:conn.execute((ROOT/name).read_text(encoding='utf-8'))
        conn.execute(sql.SQL('ALTER ROLE s13_authenticator LOGIN PASSWORD {}').format(sql.Literal(password)))

def seed(conn,run_id,expected):
    refs={key:str(uuid5(UUID(run_id),key)) for key in ('actor_a','actor_b','matter','other_matter','draft','work')}
    with conn.transaction():
        for key in ('actor_a','actor_b'):
            conn.execute('INSERT INTO auth.users(id,email) VALUES(%s,%s)',(refs[key],key+'@example.invalid'))
        for key in ('matter','other_matter'):
            conn.execute('INSERT INTO predmeti(id,user_id,naziv,tip) VALUES(%s,%s,%s,%s)',
                (refs[key],refs['actor_a'],expected['matter_name'] if key=='matter' else 'SYNTHETIC UNAPPROVED CONTROL','parnicno'))
        conn.execute('INSERT INTO staging_memory(id,user_id,predmet_id,tip,naziv,tekst,quality_detail) VALUES(%s,%s,%s,%s,%s,%s,%s)',
            (refs['draft'],refs['actor_a'],refs['matter'],'s13_reviewed_snapshot','SYNTHETIC reviewed result snapshot',
             expected['reviewed_text'],Jsonb({'izmenio_advokat':True,'s13_fixture_origin':'REVIEWED_SYNTHETIC_PRECONDITION_NOT_S12_RERUN'})))
        conn.execute('INSERT INTO zadaci(id,predmet_id,kreirao_uid,dodeljen_uid,naziv,status) VALUES(%s,%s,%s,%s,%s,%s)',
            (refs['work'],refs['matter'],refs['actor_a'],refs['actor_a'],'SYNTHETIC review of draft '+refs['draft'],'u_toku'))
    return refs
