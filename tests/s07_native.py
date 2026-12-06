"""S07 actual canonical decision writer/readers over minimal native PG + LOGIN/RLS.

Not production schema parity, GoTrue, PostgREST or an external delivery proof.
"""
import argparse,asyncio,json,os,socket
from datetime import date,datetime
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID
from unittest.mock import patch
import psycopg
from psycopg import sql
from scripts.beni_office_lab.cluster import cluster

class Query:
    def __init__(self,client,table):
        self.client=client;self.table=table;self.conditions=[];self.fields='*';self.values=None;self.single=False;self.ordering=None;self.maximum=None
    def select(self,fields,count=None):self.fields=fields;return self
    def eq(self,key,value):self.conditions.append((key,'=',value));return self
    def gt(self,key,value):self.conditions.append((key,'>',value));return self
    def in_(self,key,value):self.conditions.append((key,'IN',value));return self
    def order(self,key,desc=False):self.ordering=(key,desc);return self
    def limit(self,n):self.maximum=n;return self
    def maybe_single(self):self.single=True;return self
    def insert(self,values):self.values=values;return self
    def execute(self):
        params=[];conditions=[]
        for key,op,value in self.conditions:
            if op=='IN':
                conditions.append(sql.Identifier(key)+sql.SQL(' IN (')+sql.SQL(',').join(sql.Placeholder() for _ in value)+sql.SQL(')'));params.extend(value)
            else:conditions.append(sql.Identifier(key)+sql.SQL(' '+op+' %s'));params.append(value)
        if self.values is not None:
            statement=sql.SQL('INSERT INTO {} ({}) VALUES ({}) RETURNING *').format(sql.Identifier(self.table),sql.SQL(',').join(map(sql.Identifier,self.values)),sql.SQL(',').join(sql.Placeholder() for _ in self.values));params=list(self.values.values())
        else:
            fields=sql.SQL('*') if self.fields=='*' else sql.SQL(',').join(sql.Identifier(x.strip()) for x in self.fields.split(','))
            statement=sql.SQL('SELECT {} FROM {} WHERE {}').format(fields,sql.Identifier(self.table),sql.SQL(' AND ').join(conditions) if conditions else sql.SQL('TRUE'))
            if self.ordering:statement+=sql.SQL(' ORDER BY {} {}').format(sql.Identifier(self.ordering[0]),sql.SQL('DESC' if self.ordering[1] else 'ASC'))
            if self.maximum is not None:statement+=sql.SQL(' LIMIT {}').format(sql.Literal(self.maximum))
        cursor=self.client.conn.execute(statement,params);names=[d.name for d in cursor.description]
        def wire(v):return str(v) if isinstance(v,UUID) else v.isoformat() if isinstance(v,(date,datetime)) else v
        rows=[{k:wire(v) for k,v in zip(names,row)} for row in cursor.fetchall()]
        return SimpleNamespace(data=(rows[0] if rows else None) if self.single else rows,count=len(rows))

class Client:
    def __init__(self,conn):self.conn=conn
    def table(self,table):return Query(self,table)

def qualify(runtime):
    uid='00000000-0000-4000-8000-000000000001';foreign='00000000-0000-4000-8000-000000000002'
    matter='00000000-0000-4000-8000-000000000011';doc='00000000-0000-4000-8000-000000000021';rid='00000000-0000-4000-8000-000000000031'
    with cluster(runtime) as (operator,config,_):
        for role in ('s07_a','s07_b'):operator.execute(sql.SQL('CREATE ROLE {} LOGIN PASSWORD {}').format(sql.Identifier(role),sql.Literal(config['password'])))
        operator.execute('CREATE TABLE predmeti(id uuid primary key,user_id uuid,brisanje_zapoceto timestamptz); CREATE TABLE predmet_dokumenti(id uuid primary key,user_id uuid,predmet_id uuid,content_sha256 text,tekst_sadrzaj text); CREATE TABLE predmet_hronologija(id uuid primary key,user_id uuid,predmet_id uuid,datum_iso date,dogadjaj text,vrsta text,izvor text,dokument_id uuid,obaveza_kljuc text); CREATE TABLE audit_immutable(id uuid primary key default gen_random_uuid(),seq bigint generated always as identity,prev_hash text,entry_hash text,user_id uuid,action text,resource_type text,resource_id text,ip_hash text,metadata text,created_at timestamptz,correlation_id text)')
        operator.execute('INSERT INTO predmeti(id,user_id) VALUES(%s,%s),(%s,%s)',(matter,uid,'00000000-0000-4000-8000-000000000012',foreign))
        operator.execute('INSERT INTO predmet_dokumenti VALUES(%s,%s,%s,%s,%s)',(doc,uid,matter,'a'*64,'Sintetički izvor: 10. decembar.'))
        operator.execute('INSERT INTO predmet_hronologija VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)',(rid,uid,matter,'2026-12-10','Sintetička obaveza','rok','dokument',doc,'synthetic-key'))
        operator.execute('CREATE TABLE rocista(id uuid primary key,user_id uuid,predmet_id uuid,datum date,vreme time,sud text,status text,updated_at timestamptz,sudnica text,broj_predmeta_suda text)')
        operator.execute("INSERT INTO rocista(id,user_id,predmet_id,datum,vreme,sud,status,updated_at) VALUES(%s,%s,%s,'2026-12-10','09:30','SYNTHETIC COURT','zakazano',clock_timestamp())",(rid,uid,matter))
        for table in ('predmeti','predmet_dokumenti','predmet_hronologija','audit_immutable','rocista'):
            operator.execute(sql.SQL('ALTER TABLE {} ENABLE ROW LEVEL SECURITY; ALTER TABLE {} FORCE ROW LEVEL SECURITY').format(sql.Identifier(table),sql.Identifier(table)))
            operator.execute(sql.SQL("CREATE POLICY owned ON {} USING(user_id=CASE current_user WHEN 's07_a' THEN {}::uuid WHEN 's07_b' THEN {}::uuid END) WITH CHECK(user_id=CASE current_user WHEN 's07_a' THEN {}::uuid WHEN 's07_b' THEN {}::uuid END)").format(sql.Identifier(table),*[sql.Literal(x) for x in (uid,foreign,uid,foreign)]))
            operator.execute(sql.SQL('GRANT SELECT ON {} TO s07_a,s07_b').format(sql.Identifier(table)))
        operator.execute('GRANT USAGE ON SCHEMA public TO s07_a,s07_b; GRANT INSERT ON audit_immutable,rocista TO s07_a,s07_b; GRANT USAGE ON SEQUENCE audit_immutable_seq_seq TO s07_a,s07_b')
        with psycopg.connect(**{**config,'user':'s07_a'},autocommit=True) as a,psycopg.connect(**{**config,'user':'s07_b'},autocommit=True) as b:
            from shared import rok_source_approval as source,rok_potvrda as decisions,rokovi,deps
            import api
            client=Client(a)
            connect=socket.socket.connect
            def loopback(sock,address):
                if isinstance(address,tuple) and address[0] not in ('127.0.0.1','localhost','::1'):raise RuntimeError('S07_EXTERNAL_DENIED')
                return connect(sock,address)
            with patch.dict(os.environ,{'VINDEX_BENI_SOURCE_APPROVAL_ENABLED':'1','VINDEX_BENI_SOURCE_APPROVAL_MATTERS':json.dumps([matter])}),patch.object(deps,'_get_supa',lambda:client),patch.object(api,'_get_supa',lambda:client),patch.object(socket.socket,'connect',loopback):
                hearing=client.table('rocista').select('*').eq('id',rid).maybe_single().execute().data
                assert source.hearing_current(client,uid,hearing)
                operator.execute("UPDATE rocista SET status='otkazano' WHERE id=%s",(rid,))
                assert not source.hearing_current(client,uid,hearing)
                assert b.execute('SELECT count(*) FROM rocista').fetchone()[0]==0
                current=source.capture(client,uid,rid);assert current is not None
                assert asyncio.run(decisions.potvrdi_rok(rid,uid,**source.confirmation_kwargs(current)))
                assert source.binding_matches(current) and source.execution_current({'id':rid})
                assert source.view(client,uid,rid,'CONFIRMED')['source_approval_scope']=='SOURCE_BOUND_V1'
                first=operator.execute('SELECT id,metadata,entry_hash FROM audit_immutable').fetchall();assert len(first)==1 and isinstance(first[0][1],str)
                committed_at=operator.execute('SELECT clock_timestamp()').fetchone()[0].isoformat()
                operator.execute('UPDATE predmet_dokumenti SET tekst_sadrzaj=%s WHERE id=%s',('Sintetički izvor: 12. decembar.',doc))
                assert decisions.odluke([rid],True)[rid]=='CONFIRMED'
                assert not source.execution_current({'id':rid})
                assert operator.execute('SELECT id,metadata,entry_hash FROM audit_immutable').fetchall()==first
                fresh=source.capture(client,uid,rid);assert fresh['snapshot_sha256']!=current['snapshot_sha256']
                assert asyncio.run(decisions.potvrdi_rok(rid,uid,**source.confirmation_kwargs(fresh)))
                assert source.execution_current({'id':rid})
                assert asyncio.run(decisions.odbij_rok(rid,uid))
                assert not source.execution_current({'id':rid})
                assert operator.execute('SELECT count(*) FROM audit_immutable').fetchone()[0]==3
                # New document-bound decision uses the same actual audit writer
                # and runtime LOGIN role, not a service-role or mocked DB.
                from shared import hearing_source_binding as origin
                from shared.audit_immutable import log_action
                text='Osnovni sud u Beogradu. Ročište će se održati dana 10.12.2099. u 10:00 časova u sudnici 1.'
                second_doc='00000000-0000-4000-8000-000000000022'
                operator.execute('UPDATE predmet_dokumenti SET tekst_sadrzaj=%s WHERE id=%s',(text,doc))
                operator.execute('INSERT INTO predmet_dokumenti VALUES(%s,%s,%s,%s,%s)',(second_doc,uid,matter,'b'*64,text))
                docs=client.table('predmet_dokumenti').select('*').eq('predmet_id',matter).execute().data
                proposals=origin.proposals(uid,matter,docs,date(2026,12,6));assert len(proposals)==2
                targets=[]
                for item in proposals:
                    target=item['target_id'];targets.append(target)
                    assert asyncio.run(log_action(origin.ACTION,user_id=uid,resource_type='rociste',resource_id=target,
                        metadata={'hearing_source_binding_v1':item['_binding'],'state':'HUMAN_APPROVED_PROPOSAL'}))
                    payload={**item['_binding']['event'],'id':target,'user_id':uid,'predmet_id':matter,'status':'zakazano'}
                    client.table('rocista').insert(payload).execute()
                    assert operator.execute('SELECT count(*) FROM rocista WHERE id=%s',(target,)).fetchone()[0]==1
                    saved=client.table('rocista').select('*').eq('id',target).maybe_single().execute().data
                    assert origin.current(client,uid,saved) and source.hearing_current(client,uid,saved)
                    assert origin.decisions(client,uid,target)==[item['_binding']]
                assert len(set(targets))==2
                assert b.execute('SELECT count(*) FROM rocista').fetchone()[0]==0
                bound_history=operator.execute("SELECT id,metadata,entry_hash FROM audit_immutable WHERE action=%s ORDER BY seq",(origin.ACTION,)).fetchall()
                assert len(bound_history)==2
                operator.execute('UPDATE predmet_dokumenti SET tekst_sadrzaj=%s WHERE id IN (%s,%s)',(text+' Izmenjen izvor.',doc,second_doc))
                for target in targets:
                    saved=client.table('rocista').select('*').eq('id',target).maybe_single().execute().data
                    assert not origin.current(client,uid,saved) and not source.hearing_current(client,uid,saved)
                assert operator.execute("SELECT id,metadata,entry_hash FROM audit_immutable WHERE action=%s ORDER BY seq",(origin.ACTION,)).fetchall()==bound_history

                assert b.execute('SELECT count(*) FROM predmeti').fetchone()[0]==1
                assert b.execute('SELECT count(*) FROM predmet_dokumenti').fetchone()[0]==0
                assert b.execute('SELECT count(*) FROM audit_immutable').fetchone()[0]==0
                try:b.execute('INSERT INTO audit_immutable(user_id,action) VALUES(%s,%s)',(uid,'rok_potvrdjen'))
                except psycopg.errors.InsufficientPrivilege:pass
                else:raise AssertionError('Foreign audit forgery accepted')
                try:a.execute('DELETE FROM audit_immutable')
                except psycopg.errors.InsufficientPrivilege:pass
                else:raise AssertionError('Decision deletion accepted')
        return {'outcome':'PASS','hearing_current_cancelled_and_foreign_rls':'PASS','canonical_audit_writer_json_text':'PASS','confirmed_current_source_positive':'PASS','changed_source_blocks_with_history_preserved':'PASS','explicit_new_review':'PASS','rejection_absorbing':'PASS','foreign_login_rls_and_forgery_denied':'PASS','delete_denied':'PASS','independent_commit_observed_at':committed_at,'provider_calls':0,'real_auth':False,'postgrest':False,'production_schema_parity':False,'document_bound_hearings':'PASS: two same-time documents, two stable targets and actual audit writes, independent commit, source change blocks, history intact, foreign RLS empty','scope':'minimal native PG actual LOGIN/RLS and canonical application writer/readers; not HTTP/Auth/PostgREST service parity'}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--runtime',required=True);p.add_argument('--evidence',required=True);args=p.parse_args()
    try:result=qualify(args.runtime)
    except Exception as exc:
        Path(args.evidence).write_text(json.dumps({'outcome':'FAIL','type':type(exc).__name__,'sqlstate':getattr(exc,'sqlstate',None)})+'\n',encoding='utf-8');raise
    Path(args.evidence).write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8');print(json.dumps(result))
