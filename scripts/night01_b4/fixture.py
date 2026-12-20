"""One-shot real GoTrue admin/PostgREST setup; no session or result injection."""
import json,os,secrets
from pathlib import Path
from uuid import uuid4
import httpx

def main():
    assert os.environ.get('R13_NIGHT01_B4')=='1' and os.environ['SUPABASE_URL']=='http://api-gw:8000'
    control=Path('/lab/control');target=control/'b4-private.json';assert not target.exists()
    expected=json.loads(Path('tests/night01_b4/expected.json').read_text(encoding='utf-8'))
    h={'apikey':os.environ['SUPABASE_SERVICE_KEY'],'Authorization':'Bearer '+os.environ['SUPABASE_SERVICE_KEY'],'Prefer':'return=representation'}
    with httpx.Client(base_url='http://api-gw:8000',headers=h,trust_env=False,timeout=20) as c:
        def post(path,body):
            r=c.post(path,json=body);assert r.status_code in (200,201),'B4_FIXTURE_HTTP_ERROR';return r.json()
        actors=[]
        for _ in range(2):
            email='b4-'+uuid4().hex+'@example.invalid';password=secrets.token_urlsafe(24)+'Aa1!'
            user=post('/auth/v1/admin/users',{'email':email,'password':password,'email_confirm':True})
            post('/rest/v1/profiles',{'id':user['id'],'email':email});post('/rest/v1/user_roles',{'user_id':user['id'],'rola':'advokat'})
            actors.append({'id':user['id'],'email':email,'password':password})
        a=post('/rest/v1/predmeti',{'user_id':actors[0]['id'],'naziv':'SYNTHETIC B4 A','tip':'parnicno','postupak':'parnica','opis':'MANUAL NOTE MUST REMAIN','tuzilac':'MANUAL ORIGINAL'})[0]
        b=post('/rest/v1/predmeti',{'user_id':actors[1]['id'],'naziv':'SYNTHETIC B4 B','tip':'parnicno','opis':'FOREIGN MATTER UNCHANGED'})[0]
        cfg={'actors':actors,'matter':a['id'],'foreign_matter':b['id'],'expected':expected}
        fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'w') as f:json.dump(cfg,f)
        (control/'b4-fixture-proof.json').write_text(json.dumps({'users':2,'auth':'REAL_GOTRUE','transport':'REAL_POSTGREST','precreated_jobs':0,'precreated_documents':0,'precreated_field_decisions':0}))
if __name__=='__main__':main()
