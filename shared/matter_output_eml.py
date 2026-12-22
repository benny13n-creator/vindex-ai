"""Local unsent EML from an already saved DOCX; never a Gmail drafts API call."""
import asyncio
import uuid
from email.message import EmailMessage
from email.policy import SMTP
from typing import Literal
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from shared import matter_output_docx as word

class MessageSelection(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    attachment_id:str=Field(pattern=r'^[0-9a-f-]{36}$')
    attachment_sha256:str=Field(pattern=r'^[0-9a-f]{64}$')
    recipient:str=Field(min_length=3,max_length=254,pattern=r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
    recipient_confirmed:Literal[True]
    subject:str=Field(min_length=1,max_length=200)
    body:str=Field(min_length=1,max_length=50000)

    @field_validator('recipient_confirmed',mode='before')
    @classmethod
    def explicit_confirmation(cls,value):
        if value is not True:raise ValueError('Explicit recipient confirmation required')
        return value

    @field_validator('subject','body')
    @classmethod
    def safe_text(cls,value,info):
        if '\x00' in value or not value.strip():raise ValueError('Empty or unsafe message')
        if info.field_name=='subject' and ('\r' in value or '\n' in value):raise ValueError('Header injection')
        return value

def render(body,attachment,raw,identity):
    msg=EmailMessage(policy=SMTP)
    msg['To']=body.recipient;msg['Subject']=body.subject
    msg['X-Unsent']='1';msg['Message-ID']='<'+identity+'@local.invalid>'
    msg.set_content(body.body,charset='utf-8')
    msg.add_attachment(raw,maintype='application',subtype='vnd.openxmlformats-officedocument.wordprocessingml.document',
                       filename=attachment['filename'])
    msg.set_boundary('output10-'+identity)
    return msg.as_bytes()

async def put(supa,path,raw):
    await word.put_bytes(supa,path,raw)

def public(meta,uid=None):
    return {**word.public(meta,uid),'gmail_draft_created':False,'sent':False,'provider_outcome':'NOT_REQUESTED'}

async def prepare(supa,uid,mid,body):
    word.require(uid)
    attachment,docx=await word.download(supa,uid,mid,body.attachment_id)
    if attachment['kind']!='docx' or attachment['sha256']!=body.attachment_sha256:
        raise HTTPException(409,'Prilog nije izabrani sačuvani DOCX. Osvežite pregled.')
    identity=word.digest({'owner':uid,'matter':mid,'attachment':attachment['id'],'message':body.model_dump()})
    aid=str(uuid.uuid5(uuid.NAMESPACE_URL,identity))
    found=(await asyncio.to_thread(word.records,supa,uid,mid)).get(aid)
    if found:
        await download(supa,uid,mid,aid)
        return public(found,uid)
    raw=render(body,attachment,docx,aid)
    if len(raw)>4*1024*1024:raise HTTPException(413,'Poruka prelazi dozvoljenu veličinu.')
    # Re-check the attachment after MIME assembly; never regenerate it.
    await word.download(supa,uid,mid,body.attachment_id)
    path=uid+'/output10/'+aid+'.eml'
    word.require(uid);await put(supa,path,raw);word.require(uid)
    meta={**{k:attachment[k] for k in ('matter_id','staging_id','revision','text_sha256','memorandum_sha256','row_sha256')},
          'schema':1,'id':aid,'kind':'eml','attachment_id':attachment['id'],
          'attachment_sha256':attachment['sha256'],'sha256':word.sha(raw),'bytes':len(raw),
          'filename':'Neposlata-poruka.eml','storage_path':path,'message_fingerprint':identity}
    from shared.audit_immutable import log_action
    await log_action(word.ACTION,user_id=uid,resource_type='matter_output',resource_id=mid+'/'+aid,metadata=meta)
    saved=(await asyncio.to_thread(word.records,supa,uid,mid)).get(aid)
    if saved!=meta:raise HTTPException(503,'Ishod čuvanja nije potvrđen. Proverite sačuvane poruke pre ponavljanja.')
    await download(supa,uid,mid,aid)
    return public(saved,uid)

async def download(supa,uid,mid,aid):
    word.require(uid);await asyncio.to_thread(word.matter,supa,uid,mid)
    meta=(await asyncio.to_thread(word.records,supa,uid,mid)).get(aid)
    if not meta or meta.get('kind')!='eml':raise HTTPException(404,'Sačuvana poruka nije pronađena.')
    attached,_=await word.download(supa,uid,mid,meta['attachment_id'])
    if attached['sha256']!=meta['attachment_sha256']:raise HTTPException(409,'Prilog poruke nije potvrđen.')
    if meta.get('storage_path')!=uid+'/output10/'+aid+'.eml':raise HTTPException(503,'Putanja poruke nije potvrđena.')
    try:raw=await word.load_bytes(meta['storage_path'])
    except Exception:raise HTTPException(503,'Sačuvana poruka trenutno nije dostupna.') from None
    if len(raw)!=meta['bytes'] or word.sha(raw)!=meta['sha256']:
        raise HTTPException(503,'Integritet sačuvane poruke nije potvrđen.')
    await word.download(supa,uid,mid,meta['attachment_id'])
    word.require(uid)
    return meta,raw
