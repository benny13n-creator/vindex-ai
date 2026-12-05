"""Lost reservation/settlement replies cause one readback, never a replay."""
from types import SimpleNamespace
import pytest
from shared.office_attempt import OfficeAttempt
from shared.ai_provenance import ProcessingDenied


@pytest.mark.parametrize('action,state',[('reserve','IN_FLIGHT'),('settle','KNOWN')])
def test_lost_commit_response_readback_without_second_write(monkeypatch,action,state):
    monkeypatch.setenv('VINDEX_BENI_OFFICE_ENABLED','1')
    calls=[];saved={}
    class Client:
        def rpc(self,name,args):
            assert name=='beni_office_attempt';calls.append(args['action'])
            def execute():
                if args['action']=='status':return SimpleNamespace(data=saved)
                saved.update(attempt_id=args['a']['attempt_id'],state=state,attempts=1)
                raise ConnectionError('SYNTHETIC_PRIVATE_TRANSPORT_DETAIL')
            return SimpleNamespace(execute=execute)
    source=SimpleNamespace(source_id='source',mandate_id='mandate',revision=1,lease_revision=1,instance=SimpleNamespace(client=Client()))
    attempt=OfficeAttempt(source,'http://127.0.0.1:20001')
    result=attempt.reserve() if action=='reserve' else attempt.settle('KNOWN')
    assert result['state']==state and calls==[action,'status']


def test_unknown_or_different_attempt_never_confirms_reservation(monkeypatch):
    attempt=OfficeAttempt(None,'http://127.0.0.1:20001');calls=[]
    def transport(action,outcome=None):
        calls.append(action)
        if action=='reserve':raise ConnectionError('PRIVATE')
        return {'attempt_id':'other','state':'UNKNOWN','attempts':1}
    monkeypatch.setattr(attempt,'_call',transport)
    with pytest.raises(ProcessingDenied,match='OFFICE_ATTEMPT_OUTCOME_UNCONFIRMED'):attempt.reserve()
    assert calls==['reserve','status']
