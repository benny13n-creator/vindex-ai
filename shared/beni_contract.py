"""Internal change hints, not business commands or user-supplied authority."""
import hashlib,json,uuid
from typing import Literal
from pydantic import BaseModel,ConfigDict,Field

class Change(BaseModel):
    model_config=ConfigDict(extra='forbid')
    event_id:str=Field(min_length=1,max_length=180)
    user_id:str=Field(min_length=1,max_length=80)
    matter_id:uuid.UUID
    task_id:uuid.UUID
    source_revision:int=Field(ge=1)
    kind:Literal['TASK_CHANGED','SOURCE_CHANGED']

def fingerprint(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

def decision_id(scope,user,matter,task,kind):
    if kind not in ('clarification','review','delivery'):raise ValueError('unsupported decision')
    return str(uuid.uuid5(uuid.NAMESPACE_URL,fingerprint([scope,user,str(matter),str(task),kind])))

def receipt_id(change):return str(uuid.uuid5(uuid.NAMESPACE_URL,'beni-event:'+fingerprint([change.user_id,change.event_id])))
