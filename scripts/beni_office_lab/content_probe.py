"""One scoped worker's first-content adapter, with no setup/global key."""
import hashlib
import json
import os
from pathlib import Path
import sys
from shared.office_instance import configured_instance,OfficeDenied
from shared.office_source import OfficeSource


def main():
    config=json.loads(Path(sys.argv[1]).read_text())
    os.environ['VINDEX_BENI_OFFICE_ENABLED']='1'
    instance=configured_instance({'VINDEX_BENI_OFFICE_ENABLED':'1','SUPABASE_URL':config['url'],
        'SUPABASE_ANON_KEY':config['anon'],'VINDEX_BENI_OFFICE_TOKEN':config['token'],
        'VINDEX_BENI_OFFICE_INSTANCE_ID':config['instance_id'],'VINDEX_BENI_OFFICE_ID':config['office_id']},'worker')
    print('{"ready":true}',flush=True)
    for line in sys.stdin:
        key=json.loads(line)['case'];case=config['cases'][key]
        os.environ['VINDEX_BENI_OFFICE_ENABLED']='0' if case.get('disabled') else '1'
        try:
            source=OfficeSource(instance,case['source_id'],case['mandate_id'],case['revision'],case.get('purpose','document_preparation'))
            metadata=source.metadata()
            assert hashlib.sha256(metadata['original_filename'].encode()).hexdigest()==case['filename_sha256']
            body=source.download();assert hashlib.sha256(body).hexdigest()==case['content_sha256']
        except OfficeDenied:print('{"outcome":"denied"}',flush=True)
        else:print(json.dumps({'outcome':'allowed','bytes':len(body)}),flush=True)


if __name__=='__main__':
    try:main()
    except Exception as exc:
        print(json.dumps({'outcome':'error','type':type(exc).__name__}),flush=True);raise SystemExit(1)
