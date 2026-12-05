"""LAB-only Google wire double. Auth/RPC/Storage/application are unmodified.

Only the CI launcher can select this uvicorn entry. No production URL/config
switch chooses this transport. Fixture and counters stay in owned private temp.
"""
import asyncio
import base64
import json
import os
import re
from pathlib import Path

import httpx
import shared.office_mailbox as mailbox

assert os.environ['R13_CI_LAB'] == '1'
fixture = json.loads(Path(os.environ['S04_PRIVATE_FIXTURE']).read_text())
counter = Path(fixture['counter'])

def transport(request):
    counts = json.loads(counter.read_text())
    if request.url.host != 'gmail.googleapis.com' or request.method != 'GET':
        counts['unexpected'] += 1;counter.write_text(json.dumps(counts))
        raise AssertionError('S04_UNAPPROVED_TRANSPORT')
    if request.url.path.endswith('/history'):
        counts['history'] += 1
        response = httpx.Response(200, json={'historyId': '11', 'history': [
            {'id': '11', 'messagesAdded': [{'message': {'id': k, 'labelIds': ['Label-S04']}} for k in fixture['messages']]}]})
    else:
        mid = request.url.path.rsplit('/', 1)[-1]
        if mid not in fixture['messages']:
            counts['unexpected'] += 1;counter.write_text(json.dumps(counts))
            raise AssertionError('S04_UNAPPROVED_BODY_FETCH')
        counts['raw'] += 1
        response = httpx.Response(200, json={'id': mid, 'raw': fixture['messages'][mid]})
    counter.write_text(json.dumps(counts))
    return response

original_call = mailbox.OfficeMailboxes.acall
async def committed_call(self, action, args):
    try:
        result = await original_call(self, action, args)
    except Exception as exc:
        message=getattr(exc,'message','')
        if action in ('connections','sources','grant') and re.fullmatch(r'(?:OFFICE_[A-Z_]+|permission denied for (?:table|function|schema) [a-z_]+)',message):
            mailbox.LOG.warning('S04_LAB_RPC_DENIAL action=%s reason=%s',action,message)
        raise
    if action == 'received' and fixture.get('hold_received'):
        Path(fixture['committed']).write_text('committed')
        await asyncio.Event().wait()  # parent independently observes DB then kills this process
    return result
mailbox.OfficeMailboxes.acall = committed_call

OriginalIngress = mailbox.OfficeMailboxIngress
class LabIngress(OriginalIngress):
    def __init__(self, instance, cipher, field_key):
        super().__init__(instance, cipher, field_key, transport=httpx.MockTransport(transport))
mailbox.OfficeMailboxIngress = LabIngress
from api import app  # noqa: E402
