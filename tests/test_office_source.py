"""No source bytes on uncertainty, wrong revision/scope or disabled mode."""
from types import SimpleNamespace
from uuid import uuid4
import pytest
from shared.office_source import OfficeSource
from shared.office_instance import OfficeInstance,OfficeDenied


@pytest.fixture
def source(monkeypatch):
    monkeypatch.setenv('VINDEX_BENI_OFFICE_ENABLED','1')
    ids=[str(uuid4()) for _ in range(4)];calls=[]
    class Client:
        supabase_url='http://127.0.0.1:20001'
        def rpc(self,name,args):
            calls.append('check')
            raise ConnectionError('SYNTHETIC_PRIVATE_FAILURE_BODY')
        @property
        def storage(self):pytest.fail('Storage reached before permission')
    instance=OfficeInstance(ids[0],ids[1],'worker',Client())
    return OfficeSource(instance,ids[2],ids[3],1),calls


def test_unavailable_check_does_not_touch_storage(source):
    value,calls=source
    with pytest.raises(OfficeDenied,match='^OFFICE_CONTENT_UNCONFIRMED$'):value.download()
    assert calls==['check']


def test_off_mode_does_not_even_query_repository(source,monkeypatch):
    value,calls=source;monkeypatch.setenv('VINDEX_BENI_OFFICE_ENABLED','0')
    with pytest.raises(OfficeDenied,match='OFFICE_DISABLED'):value.download()
    assert calls==[]


def test_wrong_purpose_rejected_before_lookup(source):
    value,calls=source
    with pytest.raises(OfficeDenied,match='OFFICE_PURPOSE_DENIED'):
        OfficeSource(value.instance,value.source_id,value.mandate_id,1,'mailbox_read')
    assert calls==[]


@pytest.mark.parametrize('revision',[0,-1,True,'1'])
def test_revision_must_be_confirmed_integer(source,revision):
    value,calls=source
    with pytest.raises(OfficeDenied,match='OFFICE_REVISION_UNCONFIRMED'):
        OfficeSource(value.instance,value.source_id,value.mandate_id,revision)
    assert calls==[]
