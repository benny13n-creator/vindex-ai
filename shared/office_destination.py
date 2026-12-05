"""Exact server-owned model destination for the synthetic Office slice.

No public URL input, generic HTTPS permission, redirect or provider fallback.
The default remains the existing isolated loopback laboratory contract.
"""
import os
from urllib.parse import urlsplit

OPENAI_DESTINATION='https://api.openai.com/v1'
MODEL='gpt-4o-mini'
CONFIG='VINDEX_BENI_OFFICE_MODEL_DESTINATION'


def model_destination(target,environment=None):
    environment=os.environ if environment is None else environment
    if not isinstance(target,str):raise ValueError('OFFICE_MODEL_DESTINATION_UNCONFIRMED')
    # SDK adds one trailing slash. Never erase arbitrary/double path segments.
    if target.endswith('/') and not target.endswith('//'):target=target[:-1]
    configured=environment.get(CONFIG)
    if configured:
        if configured==OPENAI_DESTINATION and target==configured:return target
        raise ValueError('OFFICE_MODEL_DESTINATION_UNCONFIRMED')
    try:
        parsed=urlsplit(target)
        local=parsed.scheme=='http' and parsed.hostname=='127.0.0.1' and parsed.port and not (parsed.username or parsed.password or parsed.query or parsed.fragment)
    except ValueError:local=False
    if not local:raise ValueError('OFFICE_MODEL_DESTINATION_UNCONFIRMED')
    return target


MAX_INPUT_BYTES=8192
MAX_OUTPUT_TOKENS=400


def cloud_request(kwargs):
    import json
    if set(kwargs)-{'model','messages','temperature','max_tokens','response_format','timeout'}:
        raise ValueError('OFFICE_MODEL_INPUT_UNCONFIRMED')
    if kwargs.get('response_format') not in (None,{'type':'json_object'}):
        raise ValueError('OFFICE_MODEL_INPUT_UNCONFIRMED')
    messages=kwargs.get('messages')
    if kwargs.get('model')!=MODEL or type(kwargs.get('max_tokens')) is not int or not 1<=kwargs['max_tokens']<=MAX_OUTPUT_TOKENS:
        raise ValueError('OFFICE_MODEL_BUDGET_UNCONFIRMED')
    if not isinstance(messages,list) or len(messages)!=2 or [m.get('role') for m in messages if isinstance(m,dict)]!=['system','user']:
        raise ValueError('OFFICE_MODEL_INPUT_UNCONFIRMED')
    if any(set(m)!={'role','content'} or not isinstance(m.get('content'),str) for m in messages):
        raise ValueError('OFFICE_MODEL_INPUT_UNCONFIRMED')
    size=len(json.dumps(messages,ensure_ascii=False,separators=(',',':')).encode('utf-8'))
    if size>MAX_INPUT_BYTES:raise ValueError('OFFICE_MODEL_INPUT_LIMIT')
    return size
