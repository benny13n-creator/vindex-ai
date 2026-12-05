"""S02-02: independently observe two processes; no isolation PASS is claimed."""
import argparse
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
from urllib.request import urlopen
from uuid import uuid4
from psycopg import sql
from scripts.beni_office_lab.cluster import cluster
from scripts.beni_office_lab.ipc import readline

ROOT=Path(__file__).resolve().parents[2]


def qualify(runtime):
    children=[]
    proof={'criterion':'S02-02_MEASUREMENT_ONLY','cloud_configuration':'NOT_VERIFIED','instances':2}
    try:
        with cluster(runtime) as (admin,db,temp):
            # Exact existing queue table, no new application queue/schema.
            source=(ROOT/'migrations/073_intake_foundations.sql').read_text(encoding='utf-8')
            start=source.index('CREATE TABLE IF NOT EXISTS public.intake_jobs (')
            admin.execute(source[start:source.index(';',start)+1])
            admin.execute('''CREATE SCHEMA measure;
              CREATE TABLE measure.changes(office text, actor text, revision bigint GENERATED ALWAYS AS IDENTITY, attempts int, status text, claimed bool);
              CREATE TABLE measure.matters(id uuid PRIMARY KEY,office text,label text);
              CREATE TABLE measure.members(actor uuid PRIMARY KEY,office text,allowed uuid[]);''')
            a1,a2,b1,member_a,member_b=(uuid4() for _ in range(5))
            for row in [(a1,'A','TEST-01'),(a2,'A','TEST-02'),(b1,'B','TEST-01')]:
                admin.execute('INSERT INTO measure.matters VALUES(%s,%s,%s)',row)
            for row in [(member_a,'A',[a1]),(member_b,'B',[b1])]:
                admin.execute('INSERT INTO measure.members VALUES(%s,%s,%s)',row)
            admin.execute("""CREATE FUNCTION measure.track() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
              BEGIN INSERT INTO measure.changes(office,actor,attempts,status,claimed) VALUES(NEW.kancelarija_id,session_user,NEW.attempts,NEW.status,NEW.claimed_at IS NOT NULL); RETURN NEW; END $$;
              CREATE TRIGGER measured AFTER UPDATE ON public.intake_jobs FOR EACH ROW EXECUTE FUNCTION measure.track();""")
            fixtures={};configs={}
            for office in ('A','B'):
                role='s02_measure_'+office.lower();password=secrets.token_urlsafe(24);job=str(uuid4())
                admin.execute(sql.SQL('CREATE ROLE {} LOGIN PASSWORD {} NOBYPASSRLS').format(sql.Identifier(role),sql.Literal(password)))
                admin.execute(sql.SQL('GRANT SELECT,UPDATE ON public.intake_jobs TO {}').format(sql.Identifier(role)))
                admin.execute("INSERT INTO intake_jobs(id,source,content_sha256,storage_path,uploaded_by,kancelarija_id,predmet_id) VALUES(%s,'api',%s,%s,%s,%s,%s)",
                              (job,'0'*64,'objects/'+job,str(member_a if office=='A' else member_b),office,str(a1 if office=='A' else b1)))
                marker=secrets.token_hex(12)
                fixtures[office]={'token':secrets.token_urlsafe(24),'object_id':job,
                    'content':{'subject':'subject-'+marker,'filename':'attachment-'+marker+'.txt','text':'synthetic-'+marker}}
                configs[office]={'database':{**db,'user':role,'password':password},'job_id':job,**{k:v for k,v in fixtures[office].items() if k!='content'}}
            observer_path=temp/'observer.json';observer_path.write_text(json.dumps(fixtures),encoding='utf-8')
            env={k:v for k,v in os.environ.items() if not k.startswith('PG')}
            def spawn(module,path):
                p=subprocess.Popen([sys.executable,'-u','-m',module,str(path)],cwd=ROOT,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
                children.append(p);return p
            observer=spawn('scripts.beni_office_lab.observer',observer_path)
            base='http://127.0.0.1:'+str(json.loads(readline(observer))['port'])
            probes={}
            for office,config in configs.items():
                path=temp/(office+'.json');path.write_text(json.dumps({**config,'base':base}),encoding='utf-8')
                probes[office]=spawn('scripts.beni_office_lab.probe',path)
                assert json.loads(readline(probes[office]))=={'ready':True}
            assert len({p.pid for p in probes.values()})==2 and all(p.poll() is None for p in probes.values())
            def command(office,action):
                p=probes[office];p.stdin.write(json.dumps({'action':action})+'\n');p.stdin.flush()
                value=json.loads(readline(p));assert value.get('ok') is True;return value
            def snapshot():
                with urlopen(base+'/snapshot',timeout=5) as r: counters=json.load(r)
                writes={o:admin.execute('SELECT count(*) FROM measure.changes WHERE office=%s',(o,)).fetchone()[0] for o in ('A','B')}
                return {'transport':counters,'writes':writes}
            command('A','idle');command('B','idle');assert snapshot()=={'transport':{},'writes':{'A':0,'B':0}}
            proof['idle']=snapshot();proof['steps']=[]
            for office in ('A','B'):
                before=snapshot();result=command(office,'measure');after=snapshot()
                expected=len(json.dumps(fixtures[office]['content'],ensure_ascii=False).encode('utf-8'))
                assert result['bytes']==expected
                for name in ('object_reads','accepted_requests'):assert after['transport'][office+'.'+name]-before['transport'].get(office+'.'+name,0)==1
                for name in ('object_bytes','accepted_bytes'):assert after['transport'][office+'.'+name]-before['transport'].get(office+'.'+name,0)==expected
                other='B' if office=='A' else 'A'
                assert after['writes'][office]-before['writes'][office]==1 and after['writes'][other]==before['writes'][other]
                assert all(v==before['transport'].get(k,0) for k,v in after['transport'].items() if k.startswith(other+'.'))
                proof['steps'].append({'office':office,'expected_reads':1,'expected_requests':1,'expected_writes':1,'expected_bytes':expected,'observed':after})
            assert admin.execute('SELECT count(DISTINCT actor) FROM measure.changes').fetchone()[0]==2
            counts=dict(admin.execute('SELECT office,count(*) FROM measure.matters GROUP BY office').fetchall())
            assert counts=={'A':2,'B':1}
            assert admin.execute('SELECT NOT %s = ANY(allowed) FROM measure.members WHERE actor=%s',(a2,member_a)).fetchone()[0]
            proof['fixtures']={'A_matters':counts['A'],'B_matters':counts['B'],'same_display_label':True,'A_member_without_second_matter':True,'enforcement':'NOT_YET_QUALIFIED'}
            proof['database']='PostgreSQL native LOGIN roles; queue table from exact073; observer trigger only in disposable LAB'
            proof['outcome']='PASS'
            # Stop the actual children before their files/database are removed.
            for p in reversed(children):
                p.terminate();p.wait(timeout=10)
            children.clear()
    finally:
        for p in reversed(children):
            if p.poll() is None:p.kill();p.wait(timeout=10)
    proof['cleanup']=True
    return proof


def main():
    p=argparse.ArgumentParser();p.add_argument('--runtime',required=True);p.add_argument('--evidence',required=True);args=p.parse_args()
    result=qualify(args.runtime)
    Path(args.evidence).write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'criterion':result['criterion'],'outcome':result['outcome'],'instances':2,'cleanup':True}))


if __name__=='__main__':main()
