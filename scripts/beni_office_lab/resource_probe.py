"""One office process. Its private config has only its own scoped credential."""
import json
import base64
from scripts.beni_office_lab.isolation_observer import denied_observation
from pathlib import Path
import sys
import httpx
from supabase import create_client,ClientOptions
from shared.office_instance import configured_instance,OfficeDenied


def main():
    config=json.loads(Path(sys.argv[1]).read_text())
    instance=configured_instance({'VINDEX_BENI_OFFICE_ENABLED':'1','SUPABASE_URL':config['url'],
        'SUPABASE_ANON_KEY':config['anon'],'VINDEX_BENI_OFFICE_TOKEN':config['token'],
        'VINDEX_BENI_OFFICE_INSTANCE_ID':config['instance_id'],'VINDEX_BENI_OFFICE_ID':config['office_id']},'worker')
    client=instance.client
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
            measured=denied_observation(response.status_code,response.content,[base64.b64decode(item['synthetic_marker_b64'])])
            hash_hits=response.text.count(item['content_sha256'])
            assert hash_hits==0,'FOREIGN_HASH_METADATA_IN_DENIAL'
            reads.append({'office':'other','denied':True,**measured,'foreign_hash_metadata_hits':hash_hits})
    found=client.table('intake_jobs').select('id').execute().data
    assert found==[{'id':row['job_id']}]
    foreign=client.table('intake_jobs').select('id').eq('id',other['job_id']).execute().data
    assert foreign==[]
    if 'member_id' in row:
        assert instance.actor_access(row['member_id'],row['matter_id'])
        try:instance.actor_access(row['member_id'],row['second_matter_id'])
        except OfficeDenied:pass
        else:raise AssertionError('RESTRICTED_MEMBER_ACCEPTED')
        r=httpx.get(config['url']+'/storage/v1/object/intake-dokumenti/'+row['second_path'],headers=headers,timeout=15)
        excluded=denied_observation(r.status_code,r.content,[b'EXCLUDED SYNTHETIC TEST-02'])
        reads.append({'office':'excluded_matter',**excluded})
    print(json.dumps({'outcome':'PASS','storage':reads,'own_db_rows':len(found),'other_db_rows':len(foreign),
                      'role_token_only':True,'case_gate':True}),flush=True)


if __name__=='__main__':
    try:main()
    except Exception as exc:
        import traceback
        import re
        reason=str(exc) if re.fullmatch(r'[A-Z][A-Z0-9_]{1,70}',str(exc)) else None
        print('S02_PROBE_FAILURE '+json.dumps({'type':type(exc).__name__,
            'controlled_reason':reason,
            'code':getattr(exc,'code',None) if str(getattr(exc,'code','')).isalnum() else None,
            'lines':[f.lineno for f in traceback.extract_tb(exc.__traceback__) if Path(f.filename).name=='resource_probe.py']}),file=sys.stderr,flush=True)
        raise SystemExit(1)
