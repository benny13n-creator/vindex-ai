"""S06 actual application instruction/writer against disposable PostgreSQL.

Minimal staging/matter fixture, real LOGIN+RLS; NOT production-schema,
GoTrue/PostgREST parity or model quality. No production migration is applied.
"""
import argparse,asyncio,contextvars,json,socket,threading,os
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4
from unittest.mock import patch
import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb
from scripts.beni_office_lab.cluster import cluster

class Query:
    def __init__(self,client,table):self.client=client;self.table=table;self.conditions=[];self.values=None;self.single=False;self.fields='*';self.sort=None
    def select(self,fields):self.fields=fields;return self
    def eq(self,key,value):self.conditions.append((key,'=',value));return self
    def is_(self,key,value):
        assert value=='null';self.conditions.append((key,'IS NULL',None));return self
    def maybe_single(self):self.single=True;return self
    def limit(self,n):return self
    def order(self,key,desc=False):self.sort=(key,desc);return self
    def update(self,values):self.values=values;return self
    def execute(self):
        clauses=[];params=[]
        for key,op,value in self.conditions:
            if '->>' in key:
                col,prop=key.split('->>');expression=sql.SQL('{}->>{}').format(sql.Identifier(col),sql.Literal(prop))
            else:expression=sql.Identifier(key)
            clauses.append(expression+sql.SQL(' '+op+(' %s' if op=='=' else '')))
            if op=='=':params.append(value)
        where=sql.SQL(' AND ').join(clauses) if clauses else sql.SQL('TRUE')
        if self.values is not None:
            assignments=sql.SQL(',').join(sql.Identifier(k)+sql.SQL('=%s') for k in self.values)
            values=[Jsonb(v) if isinstance(v,dict) else v for v in self.values.values()]
            statement=sql.SQL('UPDATE {} SET {} WHERE {} RETURNING *').format(sql.Identifier(self.table),assignments,where);params=values+params
        else:
            fields=sql.SQL('*') if self.fields=='*' else sql.SQL(',').join(sql.Identifier(k) for k in self.fields.split(','))
            statement=sql.SQL('SELECT {} FROM {} WHERE {}').format(fields,sql.Identifier(self.table),where)
            if self.sort:
                statement+=sql.SQL(' ORDER BY {} {}').format(sql.Identifier(self.sort[0]),sql.SQL('DESC' if self.sort[1] else 'ASC'))
        if self.values and self.client.barrier and ((self.values.get('quality_detail') or {}).get('draft_instruction') or {}).get('state')=='IN_FLIGHT':self.client.barrier.wait(5)
        cursor=self.client.conn.execute(statement,params);names=[d.name for d in cursor.description];rows=[dict(zip(names,row)) for row in cursor.fetchall()]
        return SimpleNamespace(data=(rows[0] if rows else None) if self.single else rows)

class Client:
    def __init__(self,conn,barrier=None):self.conn=conn;self.barrier=barrier
    def table(self,table):return Query(self,table)

async def scenario(client,other,observer):
    from shared.draft_instruction import execute,InstructionRequest,sha
    from routers import drafting
    from fastapi import Request,FastAPI
    from shared import beni
    import services.quality_gate as quality
    current=contextvars.ContextVar('s06_native_client');current.set(client)
    user={'user_id':'s06_actor_a'};request=Request({'type':'http','method':'POST','path':'/s06','headers':[], 'client':('127.0.0.1',1),'app':FastAPI()})
    before='Iznos je 18.000 dinara.\nAdvokatska napomena.'
    meta={'n06_rev':1,'n06_text_sha256':sha(before),'n06_client_reply':{'rev':1,'tekst_sha256':sha(before)}}
    observer.execute('INSERT INTO staging_memory(id,user_id,predmet_id,tip,status,tekst,quality_detail) VALUES(%s,%s,%s,%s,%s,%s,%s)',('draft','s06_actor_a','matter','odgovor_klijentu','pending',before,Jsonb(meta)))
    calls=[];commits=[]
    async def generate(*args):calls.append('accepted');return json.dumps({'edits':[{'old':'18.000','new':'20.000'}]})
    async def fresh(*args):return True
    async def evaluate(*args):return {'confidence_score':0.2,'detail':{}}
    async def refresh(*args,**kwargs):return None
    writer=drafting.staging_sacuvaj_tekst.__wrapped__
    async def lost(*args,**kwargs):
        result=await writer(*args,**kwargs)
        # Independent DB connection observes the complete text+receipt commit
        # before the application is allowed to receive its confirmation.
        text,detail=observer.execute('SELECT tekst,quality_detail FROM staging_memory WHERE id=%s',('draft',)).fetchone()
        assert text.startswith('Iznos je 20.000') and detail['draft_instruction']['state']=='DONE'
        commits.append(observer.execute('SELECT clock_timestamp()').fetchone()[0].isoformat())
        raise ConnectionError('SYNTHETIC_COMMIT_REPLY_LOST')
    command=InstructionRequest(request_id=uuid4(),base_rev=1,base_sha256=sha(before),instruction='Ispravi iznos na 20.000 dinara.')
    with patch.object(drafting,'_get_supa',lambda:current.get()),patch.object(drafting,'_n06_izvori_svezi',fresh),patch.object(drafting,'staging_sacuvaj_tekst',lost),patch('shared.draft_instruction.generate',generate),patch.object(quality,'evaluate_draft_quality',evaluate),patch.object(beni,'refresh_matter',refresh),patch('shared.audit_immutable.log_action',refresh):
        async def submit(selected):
            current.set(selected)
            return await execute('draft',command,request,user,selected)
        outcomes=await asyncio.gather(submit(client),submit(other),return_exceptions=True)
        winners=[x for x in outcomes if isinstance(x,dict)]
        losers=[x for x in outcomes if not isinstance(x,dict)]
        assert len(winners)==1 and len(losers)==1 and getattr(losers[0],'status_code',None)==409
        result=winners[0]
        client.barrier=other.barrier=None
        assert result['state']=='DONE' and result['rev']==2 and calls==['accepted']
        assert await execute('draft',command,request,user,client)==result and calls==['accepted']
    row=observer.execute('SELECT tekst,quality_detail,status FROM staging_memory WHERE id=%s',('draft',)).fetchone()
    assert row[0]=='Iznos je 20.000 dinara.\nAdvokatska napomena.' and row[1]['revision_history'][0]['tekst']==before and row[2]=='pending'
    return {'application_writer':'PASS','independent_commit_before_reply_loss':'PASS','same_request_replay_no_regeneration':'PASS','history_and_other_lawyer_text':'PASS','provider_double_calls':len(calls),'simultaneous_db_sessions':2,'reservation_winners':1,'independent_commit_observed_at':commits}

def qualify(runtime):
    with cluster(runtime) as (operator,config,_):
        operator.execute(sql.SQL('CREATE ROLE s06_actor_a LOGIN PASSWORD {}').format(sql.Literal(config['password'])))
        operator.execute(sql.SQL('CREATE ROLE s06_actor_b LOGIN PASSWORD {}').format(sql.Literal(config['password'])))
        operator.execute('CREATE TABLE predmeti(id text primary key,user_id text,brisanje_zapoceto timestamptz); CREATE TABLE staging_memory(id text primary key,user_id text,predmet_id text,tip text,status text,tekst text,quality_detail jsonb,confidence_score numeric)')
        operator.execute("INSERT INTO predmeti(id,user_id) VALUES('matter','s06_actor_a')")
        for table in ('predmeti','staging_memory'):
            operator.execute(sql.SQL('ALTER TABLE {} ENABLE ROW LEVEL SECURITY; ALTER TABLE {} FORCE ROW LEVEL SECURITY').format(sql.Identifier(table),sql.Identifier(table)))
            operator.execute(sql.SQL('CREATE POLICY own ON {} USING(user_id=current_user) WITH CHECK(user_id=current_user)').format(sql.Identifier(table)))
        operator.execute('GRANT USAGE ON SCHEMA public TO s06_actor_a,s06_actor_b; GRANT SELECT ON predmeti TO s06_actor_a,s06_actor_b; GRANT SELECT,UPDATE ON staging_memory TO s06_actor_a,s06_actor_b')
        with psycopg.connect(**{**config,'user':'s06_actor_a'},autocommit=True) as a,psycopg.connect(**{**config,'user':'s06_actor_a'},autocommit=True) as a2,psycopg.connect(**{**config,'user':'s06_actor_b'},autocommit=True) as b:
            assert a.execute('SELECT current_user').fetchone()[0]=='s06_actor_a'
            connect=socket.socket.connect
            def local_only(sock,address):
                if isinstance(address,tuple) and address[0] not in ('127.0.0.1','::1','localhost'):raise RuntimeError('S06_EXTERNAL_DENIED')
                return connect(sock,address)
            barrier=threading.Barrier(2)
            with patch.object(socket.socket,'connect',local_only),patch.dict(os.environ,{'VINDEX_BENI_DRAFT_INSTRUCTION_LAB_ENDPOINT':'http://127.0.0.1:1/v1'}):result=asyncio.run(scenario(Client(a,barrier),Client(a2,barrier),operator))
            assert b.execute('SELECT count(*) FROM staging_memory').fetchone()[0]==0
            assert b.execute("UPDATE staging_memory SET tekst='forbidden' RETURNING id").fetchall()==[]
            result['foreign_rls_read_and_write']='DENIED'
        return {'outcome':'PASS','proof':result,'real_roles':True,'real_auth':False,'postgrest':False,'schema_parity':False,'provider_calls':0,'scope':'actual app instruction/writer with minimal native PG fixture, fresh-source transport explicitly doubled'}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--runtime',required=True);p.add_argument('--evidence',required=True);a=p.parse_args()
    try:result=qualify(a.runtime)
    except Exception as exc:
        Path(a.evidence).write_text(json.dumps({'outcome':'FAIL','type':type(exc).__name__,'sqlstate':getattr(exc,'sqlstate',None)})+'\n',encoding='utf-8');raise
    Path(a.evidence).write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8');print(json.dumps(result))
