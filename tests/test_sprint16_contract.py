import uuid,pytest
from pydantic import ValidationError
from shared.beni_contract import Change,decision_id,fingerprint

def test_event_is_reference_not_authority_and_decision_key_has_task_scope():
    matter,task,other=uuid.uuid4(),uuid.uuid4(),uuid.uuid4()
    c=Change(event_id='delivery-1',user_id='uid-A',matter_id=matter,task_id=task,source_revision=1,kind='TASK_CHANGED')
    assert c.source_revision==1 and c.kind=='TASK_CHANGED'
    key=decision_id('office-A','uid-A',matter,task,'clarification')
    assert key==decision_id('office-A','uid-A',matter,task,'clarification')
    assert key!=decision_id('office-A','uid-A',matter,other,'clarification')
    assert key!=decision_id('office-A','uid-A',matter,task,'review')
    assert key!=decision_id('office-B','uid-A',matter,task,'clarification')
    assert fingerprint(c.model_dump(mode='json'))!=fingerprint({**c.model_dump(mode='json'),'source_revision':2})

@pytest.mark.parametrize('field,value',[('matter_id',None),('task_id','same-name'),('source_revision',0),('kind','APPROVE'),('user_id',''),('approved',True)])
def test_incomplete_or_command_shaped_change_is_rejected(field,value):
    body=dict(event_id='e',user_id='uid-A',matter_id=str(uuid.uuid4()),task_id=str(uuid.uuid4()),source_revision=1,kind='TASK_CHANGED')
    body[field]=value
    with pytest.raises(ValidationError):Change.model_validate(body)
