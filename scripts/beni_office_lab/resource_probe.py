"""One office process. Its private config has only its own scoped credential."""
import json
from pathlib import Path
import sys
import httpx
from supabase import create_client,ClientOptions
from shared.office_instance import OfficeInstance,OfficeDenied


def main():
    config=json.loads(Path(sys.argv[1]).read_text())
    client=create_client(config['url'],config['anon'],options=ClientOptions(
        headers={'Authorization':'Bearer '+config['token']},persist_session=False,auto_refresh_token=False))
    instance=OfficeInstance.bind(client,config['instance_id'],config['office_id'],'worker')
    print(json.dumps({'ready':True}),flush=True)
    assert sys.stdin.readline().strip()=='go'
    row=config['row'];other=config['other']
    assert instance.actor_access(row['actor_id'],row['matter_id'])
    denied=False
    try:instance.actor_access(other['actor_id'],other['matter_id'])
    except OfficeDenied:denied=True
    assert denied
    headers={'apikey':config['anon'],'Authorization':'Bearer '+config['token']}
    reads=[]
    for item in [row,other]:
        response=httpx.get(config['url']+'/storage/v1/object/intake-dokumenti/'+item['path'],headers=headers,timeout=15)
        if item is row:
            assert response.status_code==200,'OWN_STORAGE_HTTP_'+str(response.status_code)
            import hashlib
            assert hashlib.sha256(response.content).hexdigest()==row['content_sha256']
            reads.append({'office':'own','status':200,'bytes':len(response.content)})
        else:
            assert response.status_code in (400,403,404),'CROSS_STORAGE_HTTP_'+str(response.status_code)
            assert item['content_sha256'] not in response.text
            reads.append({'office':'other','denied':True,'content_bytes':0})
    found=client.table('intake_jobs').select('id').execute().data
    assert found==[{'id':row['job_id']}]
    foreign=client.table('intake_jobs').select('id').eq('id',other['job_id']).execute().data
    assert foreign==[]
    if 'member_id' in row:
        assert instance.actor_access(row['member_id'],row['matter_id'])
        try:instance.actor_access(row['member_id'],row['second_matter_id'])
        except OfficeDenied:pass
        else:raise AssertionError('RESTRICTED_MEMBER_ACCEPTED')
    print(json.dumps({'outcome':'PASS','storage':reads,'own_db_rows':len(found),'other_db_rows':len(foreign),
                      'role_token_only':True,'case_gate':True}),flush=True)


if __name__=='__main__':
    try:main()
    except Exception as exc:
        import traceback
        print('S02_PROBE_FAILURE '+json.dumps({'type':type(exc).__name__,
            'code':getattr(exc,'code',None) if str(getattr(exc,'code','')).isalnum() else None,
            'lines':[f.lineno for f in traceback.extract_tb(exc.__traceback__) if Path(f.filename).name=='resource_probe.py']}),file=sys.stderr,flush=True)
        raise SystemExit(1)
