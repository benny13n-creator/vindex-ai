"""Actual N06 HTTP routes on real PG; Auth transport explicitly doubled here.

The service LAB separately supplies real GoTrue sessions to the same scenario.
"""
import copy,json,os
from uuid import uuid4
from types import SimpleNamespace
from unittest.mock import patch
from fastapi import FastAPI,Request,HTTPException
from fastapi.testclient import TestClient
from scripts.beni_office_lab.s06_native import Query
from scripts.beni_office_lab.pg_rpc import PgRpc

class WebClient(PgRpc):
    def __init__(self,conn,config):super().__init__(config);self.conn=conn;self.barrier=None
    def table(self,name):
        class WireQuery(Query):
            def execute(self):
                response=super().execute()
                return SimpleNamespace(data=json.loads(json.dumps(response.data,default=str)))
        return WireQuery(self,name)

def scenario(http,sid,row,c,headers,foreign):
    url='/api/staging/'+sid
    initial=http.get(url,headers=headers);assert initial.status_code==200,initial.text
    value=initial.json();assert value['rev']==1 and value['instruction_available']
    assert value['client_reply']['stanje_izvora']=='AKTUELNI_SNAPSHOT'
    assert http.get(url,headers=foreign).status_code==404
    # Normal lawyer edit uses the existing writer, before model instruction.
    note='\nAdvokatska napomena ostaje.'
    manual=http.patch(url+'/tekst',headers=headers,json={'tekst':value['tekst']+note,'rev':1,'sha256':value['sha256']})
    assert manual.status_code==200,manual.text
    after=http.get(url,headers=headers).json();assert after['rev']==2 and after['tekst'].endswith(note)
    command={'request_id':str(uuid4()),'base_rev':2,'base_sha256':after['sha256'],'instruction':'Ispravi iznos na 20.000 dinara. Sačuvaj napomenu.'}
    result=http.post(url+'/instruction',headers=headers,json=command)
    assert result.status_code==200,result.text
    assert result.json()=={'state':'DONE','rev':3,'sha256':__import__('hashlib').sha256(after['tekst'].replace('18.000','20.000').encode()).hexdigest(),'approved':False,'sent':False}
    repeated=http.post(url+'/instruction',headers=headers,json=command)
    assert repeated.status_code==200 and repeated.json()==result.json()
    reopened=http.get(url,headers=headers);assert reopened.status_code==200
    final=reopened.json();assert final['id']==sid and final['tekst']==after['tekst'].replace('18.000','20.000')
    assert final['status']=='pending' and final['client_reply']['odobrenje'] is None
    assert [x['rev'] for x in final['revisions']]==[1,2,3]
    diff=http.get(url+'/revisions/diff?base_rev=2&target_rev=3',headers=headers)
    assert diff.status_code==200 and '18.000' in diff.json()['diff'] and '20.000' in diff.json()['diff']
    assert diff.json()['sent'] is False and diff.json()['approved'] is False
    assert c.execute('SELECT count(*) FROM staging_memory').fetchone()[0]==1
    return {'first_draft_read':True,'manual_note_preserved':True,'same_id_revision':3,'stored_diff':True,'instruction_replay':'SAME_RECEIPT','sent':False,'approved':False,'foreign_read':404}

def qualify(c,db,row,sid,foreign_actor):
    from routers import drafting
    import shared.beni as beni
    import shared.audit_immutable as audit
    import psycopg
    from psycopg import sql
    c.execute(sql.SQL('ALTER ROLE service_role LOGIN PASSWORD {}').format(sql.Literal(db['password'])))
    config={**db,'user':'service_role'}
    async def quiet(*args,**kwargs):pass
    app=FastAPI();app.state.limiter=drafting.limiter;app.include_router(drafting.router)
    async def auth(request:Request):
        selected={'Bearer owner':row['actor_id'],'Bearer foreign':foreign_actor}.get(request.headers.get('Authorization'))
        if not selected:raise HTTPException(401)
        return {'user_id':selected}
    app.dependency_overrides[drafting.get_current_user]=auth
    with psycopg.connect(**config,autocommit=True) as conn:
        client=WebClient(conn,config)
        with patch.object(drafting,'_get_supa',lambda:client),patch.object(beni,'refresh_matter',quiet),patch.object(audit,'log_action',quiet),patch.dict(os.environ,{
            'VINDEX_BENI_DRAFT_INSTRUCTIONS_ENABLED':'1','VINDEX_BENI_DRAFT_REVISIONS_ENABLED':'1',
            'VINDEX_BENI_DRAFT_REVISIONS_MATTERS':json.dumps([row['matter_id']]),
            'VINDEX_BENI_DRAFT_INSTRUCTION_OFFICE_SOURCE_IDS':json.dumps([row['job_id']])}),TestClient(app) as http:
            headers={'Authorization':'Bearer owner'}
            proof=scenario(http,sid,row,c,headers,{'Authorization':'Bearer foreign'})
            import shared.draft_instruction as instruction
            from psycopg.types.json import Jsonb
            original=instruction.generate
            settings=c.execute('SELECT settings FROM kancelarije WHERE id=%s',(row['office_id'],)).fetchone()[0]
            async def pause_before_transport(*args):
                changed=copy.deepcopy(settings)
                next(x for x in changed['preparation_rules']['items'] if x['id']==row['rule_id'])['state']='PAUSED'
                c.execute('UPDATE kancelarije SET settings=%s WHERE id=%s',(Jsonb(changed),row['office_id']))
                try:return await original(*args)
                finally:c.execute('UPDATE kancelarije SET settings=%s WHERE id=%s',(Jsonb(settings),row['office_id']))
            saved=http.get('/api/staging/'+sid,headers=headers).json()
            with patch.object(instruction,'generate',pause_before_transport):
                failed=http.post('/api/staging/'+sid+'/instruction',headers=headers,json={'request_id':str(uuid4()),'base_rev':3,'base_sha256':saved['sha256'],'instruction':'Ispravi još jedan deo nacrta.'})
                assert failed.status_code==503
            assert http.get('/api/staging/'+sid,headers=headers).json()['tekst']==saved['tekst']
            for mode in ('owner','tombstone'):
                if mode=='owner':c.execute('UPDATE predmeti SET user_id=%s WHERE id=%s',(foreign_actor,row['matter_id']))
                else:c.execute('UPDATE predmeti SET brisanje_zapoceto=clock_timestamp() WHERE id=%s',(row['matter_id'],))
                try:
                    assert http.get('/api/staging/'+sid,headers=headers).status_code==404
                    assert http.get('/api/staging/predmet/'+row['matter_id'],headers=headers).status_code==404
                    assert http.post('/api/staging/'+sid+'/docx',headers=headers).status_code==404
                    assert http.patch('/api/staging/'+sid+'/tekst',headers=headers,json={'tekst':'Forbidden edit','rev':3,'sha256':saved['sha256']}).status_code==404
                finally:
                    c.execute('UPDATE predmeti SET user_id=%s,brisanje_zapoceto=NULL WHERE id=%s',(row['actor_id'],row['matter_id']))
            return {**proof,'pause_at_model_boundary':'DENIED_BEFORE_TRANSPORT','current_case_owner_or_tombstone':'404_BEFORE_TEXT_LIST_DOCX_EDIT'}
