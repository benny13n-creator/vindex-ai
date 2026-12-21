"""One-shot real GoTrue admin/PostgREST setup; no session or result injection."""
import json,os,secrets
from pathlib import Path
from uuid import uuid4,UUID
import httpx

STAGES=('AUTH_OWNER','PROFILE_OWNER','ROLE_OWNER','AUTH_FOREIGN','PROFILE_FOREIGN','ROLE_FOREIGN','MATTER_OWNER','MATTER_FOREIGN')
CODES=frozenset(('OK','HTTP_FAILURE','42P01','23505','23503','23514','42501','PGRST205','PGRST204','INVALID_JSON','INVALID_REPLY','TIMEOUT','CONNECT_ERROR','TRANSPORT_ERROR','UNEXPECTED','PROCESS_EXIT','DIAGNOSTIC_INVALID'))

class FixtureFailure(ValueError):
    """Only a constant safe code escapes, never an HTTP body or credentials."""


def diagnostic(control,ok,stage,status,code,completed):
    value={'ok':ok,'stage':stage,'status':status,'code':code,'completed':list(completed)}
    (control/'b4-fixture-result.json').write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')
    return value


def seed(control,client):
    target=control/'b4-private.json';expected=json.loads(Path('tests/night01_b4/expected.json').read_text(encoding='utf-8'))
    completed=[];stage='BOOTSTRAP';status=None
    def stop(code):
        diagnostic(control,False,stage,status,code,completed)
        raise FixtureFailure('B4_FIXTURE_FAILED') from None
    def post(label,path,body):
        nonlocal stage,status
        stage=label;status=None
        try:r=client.post(path,json=body)
        except httpx.TimeoutException:stop('TIMEOUT')
        except httpx.ConnectError:stop('CONNECT_ERROR')
        except httpx.HTTPError:stop('TRANSPORT_ERROR')
        status=r.status_code
        if status not in (200,201):
            try:data=r.json()
            except ValueError:data={}
            code=data.get('code') if isinstance(data,dict) else None
            stop(code if isinstance(code,str) and code in CODES-{'OK'} else 'HTTP_FAILURE')
        try:value=r.json()
        except ValueError:stop('INVALID_JSON')
        if label.startswith('AUTH_'):
            try:UUID(value['id'])
            except (KeyError,ValueError,TypeError,AttributeError):stop('INVALID_REPLY')
        else:
            if not isinstance(value,list) or len(value)!=1 or not isinstance(value[0],dict):stop('INVALID_REPLY')
            if label.startswith('MATTER_'):
                try:UUID(value[0]['id'])
                except (KeyError,ValueError,TypeError,AttributeError):stop('INVALID_REPLY')
        completed.append(label);return value
    try:
        actors=[]
        for who in ('OWNER','FOREIGN'):
            email='b4-'+uuid4().hex+'@example.invalid';password=secrets.token_urlsafe(24)+'Aa1!'
            user=post('AUTH_'+who,'/auth/v1/admin/users',{'email':email,'password':password,'email_confirm':True})
            post('PROFILE_'+who,'/rest/v1/profiles',{'id':user['id'],'email':email})
            post('ROLE_'+who,'/rest/v1/user_roles',{'user_id':user['id'],'rola':'advokat'})
            actors.append({'id':user['id'],'email':email,'password':password})
        a=post('MATTER_OWNER','/rest/v1/predmeti',{'user_id':actors[0]['id'],'naziv':'SYNTHETIC B4 A','tip':'parnicno','postupak':'parnica','opis':'MANUAL NOTE MUST REMAIN','tuzilac':'MANUAL ORIGINAL'})[0]
        b=post('MATTER_FOREIGN','/rest/v1/predmeti',{'user_id':actors[1]['id'],'naziv':'SYNTHETIC B4 B','tip':'parnicno','opis':'FOREIGN MATTER UNCHANGED'})[0]
        cfg={'actors':actors,'matter':a['id'],'foreign_matter':b['id'],'expected':expected}
        fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'w') as f:json.dump(cfg,f)
        (control/'b4-fixture-proof.json').write_text(json.dumps({'users':len(actors),'auth':'REAL_GOTRUE','transport':'REAL_POSTGREST','precreated_jobs':0,'precreated_documents':0,'precreated_field_decisions':0}))
        diagnostic(control,True,'COMPLETE',status,'OK',completed)
    except FixtureFailure:raise
    except Exception:
        diagnostic(control,False,stage,status,'UNEXPECTED',completed)
        raise FixtureFailure('B4_FIXTURE_FAILED') from None


def main():
    if os.environ.get('R13_NIGHT01_B4')!='1' or os.environ.get('SUPABASE_URL')!='http://api-gw:8000':
        raise FixtureFailure('B4_FIXTURE_ENVIRONMENT_REFUSED')
    control=Path('/lab/control')
    if any((control/name).exists() for name in ['b4-private.json','b4-fixture-result.json']):
        raise FixtureFailure('B4_FIXTURE_REUSE_REFUSED')
    h={'apikey':os.environ['SUPABASE_SERVICE_KEY'],'Authorization':'Bearer '+os.environ['SUPABASE_SERVICE_KEY'],'Prefer':'return=representation'}
    with httpx.Client(base_url='http://api-gw:8000',headers=h,trust_env=False,timeout=20) as client:seed(control,client)
if __name__=='__main__':main()
