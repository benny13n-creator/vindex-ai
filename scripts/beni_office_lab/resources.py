"""S02-04 synthetic fixtures and assertions shared by native PG and service lab.

Only the operator receives setup credentials. Scoped callers receive one LOGIN
or one signed role token, never the signing secret or the other office key.
"""
from datetime import datetime, timedelta, timezone
import hashlib
from pathlib import Path
import re
import secrets
from uuid import uuid4
from psycopg import sql
from shared.office_instance import OfficeInstance, OfficeDenied
from shared.office_mandates import OfficeMandates
from scripts.beni_office_lab.pg_rpc import PgRpc

ROOT=Path(__file__).resolve().parents[2]


def native_baseline(c):
    # Explicit metadata-only bootstrap. These auth/storage tables do NOT
    # simulate an Auth/Storage service PASS. HTTP proof runs in the service lab.
    c.execute("""CREATE ROLE anon; CREATE ROLE authenticated; CREATE ROLE service_role BYPASSRLS;
      CREATE SCHEMA auth; CREATE TABLE auth.users(id uuid PRIMARY KEY);
      CREATE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql AS $$ SELECT NULL::uuid $$;
      CREATE FUNCTION auth.role() RETURNS text LANGUAGE sql AS $$ SELECT current_user::text $$;
      CREATE SCHEMA storage;
      CREATE TABLE storage.buckets(id text PRIMARY KEY,name text,public boolean);
      CREATE TABLE storage.objects(id uuid PRIMARY KEY DEFAULT gen_random_uuid(),bucket_id text,name text);
      ALTER TABLE storage.objects ENABLE ROW LEVEL SECURITY;
      ALTER TABLE storage.buckets ENABLE ROW LEVEL SECURITY;""")
    source=(ROOT/'supabase_setup.sql').read_text(encoding='utf-8')
    start=source.index('CREATE TABLE IF NOT EXISTS public.predmeti (')
    c.execute(source[start:source.index(';',start)+1])
    for name in ['018_kancelarija.sql','054_predmet_delegiranja.sql','073_intake_foundations.sql','074_intake_phase1a.sql','114_predmet_tombstone.sql']:
        c.execute((ROOT/'migrations'/name).read_text(encoding='utf-8'))


def seed(c,db,users):
    """Existing trusted intake rows; no email, model or lawyer decision."""
    result={}
    for label in ('A','B'):
        inst,office,matter=map(str,(uuid4(),uuid4(),uuid4()))
        actor=users[label];job=str(uuid4());path='beni-office/'+inst+'/'+str(uuid4())
        content=('Sintetički dozvoljeni izvor '+secrets.token_hex(12)).encode()
        c.execute('INSERT INTO kancelarije(id,naziv,admin_uid) VALUES(%s,%s,%s)',(office,'Office '+label,actor))
        c.execute('INSERT INTO predmeti(id,user_id,naziv) VALUES(%s,%s,%s)',(matter,actor,'TEST-01'))
        c.execute('INSERT INTO beni_office_instances VALUES(%s,%s)',(inst,office))
        c.execute("INSERT INTO intake_jobs(id,content_sha256,storage_path,uploaded_by,kancelarija_id,predmet_id) VALUES(%s,%s,%s,%s,%s,%s)",
                  (job,hashlib.sha256(content).hexdigest(),path,actor,office,matter))
        row={'instance_id':inst,'office_id':office,'matter_id':matter,'actor_id':actor,'job_id':job,'path':path,'content':content}
        for kind,group in [('control','beni_office_control'),('worker','beni_office_worker')]:
            role='s02_'+label.lower()+'_'+kind;password=secrets.token_urlsafe(24)
            c.execute(sql.SQL('CREATE ROLE {} LOGIN PASSWORD {} IN ROLE {} NOBYPASSRLS').format(sql.Identifier(role),sql.Literal(password),sql.Identifier(group)))
            c.execute('INSERT INTO beni_office_credentials VALUES(%s,%s,%s)',(role,inst,kind))
            row[kind]={'role':role,'database':{**db,'user':role,'password':password}}
        result[label]=row
    a=result['A'];member=users['member'];second=str(uuid4())
    c.execute("INSERT INTO kancelarija_clanovi(kancelarija_id,email,user_id,uloga,status,invited_by) VALUES(%s,'member@example.invalid',%s,'saradnik','aktivan',%s)", (a['office_id'],member,a['actor_id']))
    c.execute('INSERT INTO predmeti(id,user_id,naziv) VALUES(%s,%s,%s)',(second,a['actor_id'],'TEST-02'))
    c.execute('INSERT INTO predmet_delegiranja(predmet_id,od_user_id,na_user_id) VALUES(%s,%s,%s)',(a['matter_id'],a['actor_id'],member))
    a.update(member_id=member,second_matter_id=second)
    excluded=str(uuid4());excluded_path='beni-office/'+a['instance_id']+'/'+str(uuid4())
    c.execute('INSERT INTO intake_jobs(id,content_sha256,storage_path,uploaded_by,kancelarija_id,predmet_id) VALUES(%s,%s,%s,%s,%s,%s)',
              (excluded,'0'*64,excluded_path,a['actor_id'],a['office_id'],second))
    a.update(second_job_id=excluded,second_path=excluded_path)
    return result


def register_and_issue(client,row,actor=None):
    actor=actor or row['actor_id']
    client.rpc('beni_office_resource',{'action':'register','a':{'id':row['job_id'],'actor_id':actor,'matter_id':row['matter_id'],'classification':'SYNTHETIC'}}).execute()
    operations=['source_metadata','source_bytes','decrypt','ocr','model','embedding','vector_write','vector_read','result_write','result_read']
    return OfficeMandates(client).issue(id=str(uuid4()),actor_id=actor,matter_id=row['matter_id'],source_id=row['job_id'],purpose='document_preparation',classification='SYNTHETIC',policy={
        'operations':operations,'destinations':{op:'http://127.0.0.1:20001/'+op for op in operations},
        'expires_at':(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()})


def actor_assertions(clients,rows):
    a,b=rows['A'],rows['B'];instances={}
    for label in ('A','B'):
        row=rows[label];instances[label]=OfficeInstance.bind(clients[label],row['instance_id'],row['office_id'],'worker')
        assert instances[label].actor_access(row['actor_id'],row['matter_id'])
        other=rows['B' if label=='A' else 'A']
        try:instances[label].actor_access(other['actor_id'],other['matter_id'])
        except OfficeDenied:pass
        else:raise AssertionError('Cross-office actor accepted')
    assert instances['A'].actor_access(a['member_id'],a['matter_id'])
    for actor,matter in [(a['member_id'],a['second_matter_id']),(str(uuid4()),a['matter_id'])]:
        try:instances['A'].actor_access(actor,matter)
        except OfficeDenied:pass
        else:raise AssertionError('Missing case grant/member was accepted')
    return instances
