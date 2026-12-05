"""Owned full API with one scoped control role; real Auth, no service key."""
from contextlib import contextmanager
from datetime import datetime,timedelta,timezone
import base64
import json
import os
import re
from pathlib import Path
import socket
import subprocess
import sys
import time
from uuid import uuid4
import httpx
from scripts.beni_office_lab.resource_service import jwt_key


@contextmanager
def api(temp,row,origin,anon,secret,key,sources,model,expires_at=None,*,extra_env=None,entry='api:app',process_holder=None,privacy_markers=()):
    with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    env={k:os.environ[k] for k in ('PATH','PYTHONPATH','PYTHONUNBUFFERED','TIKTOKEN_CACHE_DIR') if k in os.environ}
    destinations={op:origin for op in ('source_metadata','source_bytes','result_read','result_write')}
    destinations.update(decrypt='local:aes256gcm',ocr='local:tesseract',model=model)
    env.update(SUPABASE_URL=origin,SUPABASE_ANON_KEY=anon,FOUNDER_EMAILS='no-founder@example.invalid',
        FIELD_ENCRYPTION_KEY=base64.urlsafe_b64encode(key).decode(),OPENAI_API_KEY='ci-disabled',
        PINECONE_API_KEY='ci-disabled',PINECONE_HOST='http://127.0.0.1:9',PYTHON_DOTENV_DISABLED='1',
        VINDEX_BENI_OFFICE_ENABLED='1',VINDEX_BENI_OFFICE_KIND='control',
        VINDEX_BENI_OFFICE_INSTANCE_ID=row['instance_id'],VINDEX_BENI_OFFICE_ID=row['office_id'],
        VINDEX_BENI_OFFICE_TOKEN=jwt_key(secret,row['control']['role']),
        VINDEX_BENI_OFFICE_POLICY_JSON=json.dumps({'operations':list(destinations),'destinations':destinations,
            'expires_at':expires_at or (datetime.now(timezone.utc)+timedelta(minutes=30)).isoformat()}),
        VINDEX_BENI_OFFICE_SYNTHETIC_SOURCES=json.dumps(sources),
        VINDEX_MAILBOX_ENABLED='0',VINDEX_MAILBOX_POLL_ENABLED='0')
    env.update(extra_env or {})
    log=open(Path(temp)/(str(uuid4())+'.log'),'w+')
    p=subprocess.Popen([sys.executable,'-m','uvicorn',entry,'--host','127.0.0.1','--port',str(port),'--no-access-log'],
        env=env,stdout=log,stderr=subprocess.STDOUT)
    if process_holder is not None:process_holder.append(p)
    url='http://127.0.0.1:'+str(port)
    try:
        deadline=time.monotonic()+75
        while True:
            if p.poll() is not None:raise RuntimeError('OFFICE_WHOLE_API_NOT_STARTED')
            try:
                if httpx.get(url+'/api/version',timeout=1).status_code==200:break
            except httpx.HTTPError:pass
            assert time.monotonic()<deadline,'OFFICE_WHOLE_API_START_TIMEOUT'
            time.sleep(.2)  # startup readiness, never retry a business action
        yield url
    finally:
        if p.poll() is None:p.terminate()
        try:p.wait(timeout=15)
        except subprocess.TimeoutExpired:p.kill();p.wait(timeout=10)
        log.seek(0);text=log.read();log.close()
        assert all(marker not in text for marker in privacy_markers),'OFFICE_API_PRIVATE_MARKER_LOGGED'
        safe=[{'type':kind,'code':code} for kind,code in re.findall(r'OFFICE_CONTROL_FAILURE type=([A-Za-z_0-9]+) code=([A-Z0-9]{1,12})$',text,re.M)]
        if safe:print('S02_API_CONTROL_DIAGNOSTIC '+json.dumps(safe[-4:]),flush=True)
        diagnostic=[{'action':action,'reason':reason} for action,reason in re.findall(r'S04_LAB_RPC_DENIAL action=(connections|sources|grant) reason=(OFFICE_[A-Z_]+|permission denied for (?:table|function|schema) [a-z_]+)$',text,re.M)]
        if diagnostic:print('S04_LAB_RPC_DIAGNOSTIC '+json.dumps(diagnostic[-4:]),flush=True)
        assert not any(marker in text for marker in ('SINTETICKI TEST','314159','271828','P 1234/2026','LEAK_SENTINEL_PRIVATE_MODEL_OUTPUT')),'OFFICE_API_LOG_CONTENT'
