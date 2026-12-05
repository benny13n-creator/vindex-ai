"""Separate scoped process exercising the real PG queue RPC; no business mock PASS."""
import json
import os
from pathlib import Path
import sys
from shared.office_instance import OfficeInstance,OfficeDenied
from shared.office_queue import OfficeQueue
from scripts.beni_office_lab.pg_rpc import PgRpc

config=json.loads(Path(sys.argv[1]).read_text())
os.environ['VINDEX_BENI_OFFICE_ENABLED']='1'
if 'database' in config:
    client=PgRpc(config['database'])
else:
    from supabase import create_client,ClientOptions
    client=create_client(config['url'],config['anon'],options=ClientOptions(headers={'Authorization':'Bearer '+config['token']},persist_session=False,auto_refresh_token=False))
instance=OfficeInstance.bind(client,config['instance_id'],config['office_id'],'worker')
queue=OfficeQueue(instance,config.get('lease_seconds',300))
print('{"ready":true}',flush=True)
for line in sys.stdin:
    command=json.loads(line)
    try:
        if command['action']=='claim':result=queue.claim()
        elif command['action']=='reap':result=queue.reap()
        elif command['action']=='finish':result=queue.finish(command['lease'],True)
        elif command['action']=='disable':os.environ['VINDEX_BENI_OFFICE_ENABLED']='0';result=queue.claim()
        else:raise ValueError('INVALID_PROBE_COMMAND')
        print(json.dumps({'ok':True,'result':result}),flush=True)
    except Exception as exc:
        print(json.dumps({'ok':False,'code':getattr(exc,'sqlstate',None) or getattr(exc,'code',None) or ('OFFICE_DISABLED' if isinstance(exc,OfficeDenied) else type(exc).__name__)}),flush=True)
