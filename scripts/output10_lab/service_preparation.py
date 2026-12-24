"""Sanitized LAB failure metadata; no fetch, retry, secrets or verdict changes."""
import re
from urllib.error import HTTPError

BASE='https://raw.githubusercontent.com/supabase/supabase/33b35d8bc181dcccec62165fdf9d8e2e9a74a4ed/'
MEMBERS=('docker/docker-compose.yml','docker/volumes/db/jwt.sql',
 'docker/volumes/db/roles.sql','docker/volumes/db/_supabase.sql',
 'docker/volumes/api/envoy/cds.yaml','docker/volumes/api/envoy/docker-entrypoint.sh',
 'docker/volumes/api/envoy/envoy.yaml','docker/volumes/api/envoy/lds.template.yaml',
 'docker/volumes/db/webhooks.sql')
PHASES=frozenset(('TOOLING','UPSTREAM_DOWNLOAD','APP_BUILD','SERVICE_CYCLE_1',
 'SERVICE_CYCLE_2','FINAL_SOURCE_CHECK'))

def failure(exc,phase,lock):
    phase=phase if phase in PHASES else 'UNKNOWN'
    if phase=='UPSTREAM_DOWNLOAD' and isinstance(exc,HTTPError):
        files=lock.get('files') if isinstance(lock,dict) else None
        member='UNMAPPED'
        if isinstance(files,dict) and lock.get('source_base')==BASE:
            member=next((name for name in MEMBERS if name in files and exc.geturl()==BASE+name),'UNMAPPED')
        return {'class':'HTTPError','code':'OUTPUT10_UPSTREAM_HTTP_ERROR','phase':phase,
            'http_status':exc.code if type(exc.code) is int and 100<=exc.code<=599 else None,
            'upstream_member':member}
    text=str(exc)
    return {'class':type(exc).__name__,'code':text if re.fullmatch('[A-Z0-9_]+',text) else 'OUTPUT10_EXECUTION_FAILED','phase':phase}
