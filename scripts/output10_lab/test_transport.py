"""LAB-only create/read IPC to an independent host witness; no send method."""
import json,os,time
from pathlib import Path
from uuid import uuid4

class Adapter:
    kind='LOCAL_TEST_DRAFT_ONLY'
    def __init__(self,control):
        self.root=Path(control)/'output10-provider';self.root.mkdir(mode=0o700,exist_ok=True)
        if self.root.is_symlink():raise ValueError('OUTPUT10_TEST_TRANSPORT_LINK_REFUSED')
    def call(self,operation,raw=None,identity=None):
        nonce=uuid4().hex
        if raw is not None:
            with (self.root/(nonce+'.eml')).open('xb') as f:f.write(raw)
            (self.root/(nonce+'.eml')).chmod(0o600)
        pending=self.root/(nonce+'.pending')
        pending.write_text(json.dumps({'operation':operation,'nonce':nonce,'id':identity}))
        pending.replace(self.root/(nonce+'.request'))
        response=self.root/(nonce+'.response');deadline=time.monotonic()+5
        while time.monotonic()<deadline:
            if response.is_file():
                value=json.loads(response.read_text());response.unlink()
                if value.get('ok') is not True:raise RuntimeError('OUTPUT10_TEST_PROVIDER_ERROR')
                return (self.root/(nonce+'.readback')).read_bytes() if operation=='read' else value['id']
            time.sleep(.02)
        raise TimeoutError('OUTPUT10_TEST_DRAFT_OUTCOME_UNKNOWN')
    def create_draft(self,raw):return self.call('create',raw=raw)
    def read_draft(self,identity):return self.call('read',identity=identity)
