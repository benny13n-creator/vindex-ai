"""Owned LAB entry: real API/Auth/SQL, explicit Apple transport double only."""
import json
import os
from pathlib import Path
from types import SimpleNamespace

assert os.environ.get('R13_CI_LAB')=='1'
assert os.environ.get('SUPABASE_URL')=='http://api-gw:8000'
assert os.environ.get('VINDEX_BENI_OFFICE_NOTICE_PUSH_ENABLED')=='1'
from shared import office_notice_push as push
original=push.configured_transport
counter=Path(os.environ['S05_PRIVATE_COUNTER'])
assert counter.resolve().parent.name.startswith('s05-service-')


def configured_double():
    transport=original()  # Preserve real VAPID pair/config validation.
    def send(**kwargs):
        assert kwargs['subscription_info']['endpoint'].startswith('https://web.push.apple.com/S05-SYNTHETIC-')
        payload=json.loads(kwargs['data'])
        assert set(payload)=={'kind','id'} and payload['kind']=='beni-office-notice-v1'
        state=json.loads(counter.read_text())
        state['calls']+=1;state['notice_ids'].append(payload['id'])
        temp=counter.with_suffix('.tmp');temp.write_text(json.dumps(state));os.replace(temp,counter)
        return SimpleNamespace(status_code=201)
    transport._send=send
    return transport


push.configured_transport=configured_double
from api import app
assert not app.dependency_overrides
