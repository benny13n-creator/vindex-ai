"""Opt-in server recipe and bounded first-draft transport, no provider calls."""
import json
from uuid import uuid4
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from shared import office_reply as reply
from shared.office_instance import OfficeDenied

def recipe():return {'source_role':'REGISTERED_SYNTHETIC_CLIENT_MESSAGE','rule_id':str(uuid4()),'rule_version':1,'rule_sha256':'a'*64}

def test_default_off_does_not_parse_or_call(monkeypatch):
    monkeypatch.delenv('VINDEX_BENI_OFFICE_REPLY_ENABLED',raising=False)
    monkeypatch.setenv('VINDEX_BENI_OFFICE_REPLY_RECIPES','invalid')
    assert reply.configured(str(uuid4())) is None

@pytest.mark.parametrize('change',[{'source_role':'EMAIL_VERIFIED'},{'rule_version':True},{'rule_sha256':'x'},{'endpoint':'https://example.invalid'}])
def test_unreviewed_semantics_or_recipe_never_reach_queue(monkeypatch,change):
    sid=str(uuid4());monkeypatch.setenv('VINDEX_BENI_OFFICE_REPLY_ENABLED','1')
    monkeypatch.setenv('VINDEX_BENI_OFFICE_REPLY_RECIPES',json.dumps({sid:{**recipe(),**change}}))
    with pytest.raises(OfficeDenied):reply.configured(sid)

def test_only_exact_registered_source_qualifies(monkeypatch):
    sid=str(uuid4());value=recipe();monkeypatch.setenv('VINDEX_BENI_OFFICE_REPLY_ENABLED','1')
    monkeypatch.setenv('VINDEX_BENI_OFFICE_REPLY_RECIPES',json.dumps({sid:value}))
    assert str(reply.configured(sid).rule_id)==value['rule_id']
    assert reply.configured(str(uuid4())) is None

@pytest.mark.asyncio
@pytest.mark.parametrize('state',['NOT_REQUESTED','DONE','WAITING_INPUT','FAILED','UNKNOWN'])
async def test_recovery_states_do_not_regenerate(monkeypatch,state):
    monkeypatch.setenv('VINDEX_BENI_OFFICE_REPLY_ENABLED','1')
    calls=[]
    def call(source,action,**extra):calls.append(action);return {'state':state}
    generate=AsyncMock();monkeypatch.setattr(reply,'call',call);monkeypatch.setattr(reply,'generate',generate)
    if state=='UNKNOWN':
        with pytest.raises(OfficeDenied):await reply.continue_reply(object(),object())
    else:assert (await reply.continue_reply(object(),object()))['state']==state
    assert calls==['begin'];generate.assert_not_awaited()

def test_composer_keeps_origin_explicit_and_rejects_unknown():
    from shared.client_reply_composition import compose_client_reply_messages
    args={'matter_context':'SYNTHETIC','client_message':'Poruka','lawyer_task':'Pripremi pregled','neutralize_evidence_label':lambda x:x,'apply_authority_boundary':lambda x:x}
    old=compose_client_reply_messages(**args)[1]
    new=compose_client_reply_messages(**args,client_message_origin='REGISTERED_SYNTHETIC_DOCUMENT')[1]
    assert 'RUČNO UNETA' in old and 'REGISTROVANA SINTETIČKA' in new
    assert 'nije potvrđen email prijem' in new
    with pytest.raises(ValueError):compose_client_reply_messages(**args,client_message_origin='VERIFIED_EMAIL')
