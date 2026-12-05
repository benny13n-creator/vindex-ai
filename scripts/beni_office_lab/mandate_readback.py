"""Fresh-process readback; emits no identifiers or configuration."""
import json
import sys
from shared.office_mandates import OfficeMandates
from scripts.beni_office_lab.pg_rpc import PgRpc

with open(sys.argv[1],encoding='utf-8') as f: config=json.load(f)
row=OfficeMandates(PgRpc(config['database'])).status(config['id'])
assert row and row['actor_id']==config['actor_id'] and row['source_id']==config['source_id']
print(json.dumps({'found':True,'revision':row['revision'],'active':row['active']}))
