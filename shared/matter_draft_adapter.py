"""Explicit LAB-only draft contract. No live Gmail transport or OAuth change."""
import asyncio,json,os
from email import policy
from email.parser import BytesParser
from fastapi import HTTPException
from shared import matter_output_docx as word,matter_output_eml as eml

CLAIM='matter_test_draft_attempt'
RESULT='matter_test_draft_result'
_adapter=None

class DefinitelyNotSent(Exception):pass

def configure_test_adapter(adapter):
    global _adapter
    if os.environ.get('R13_OUTPUT10_ACCEPTANCE')!='1' or os.environ.get('SUPABASE_URL')!='http://api-gw:8000':
        raise ValueError('OUTPUT10_TEST_ADAPTER_ENVIRONMENT_REFUSED')
    if _adapter is not None or getattr(adapter,'kind',None)!='LOCAL_TEST_DRAFT_ONLY':
        raise ValueError('OUTPUT10_TEST_ADAPTER_REFUSED')
    _adapter=adapter

def get_adapter():return _adapter

def mime_contract(raw):
    message=BytesParser(policy=policy.default).parsebytes(raw);parts=list(message.iter_attachments())
    if len(parts)!=1:raise HTTPException(409,'Poruka nema tačno jedan potvrđen prilog.')
    part=parts[0];body=message.get_body(preferencelist=('plain',))
    if body is None or not message.get('To') or not message.get('Subject'):raise HTTPException(409,'Pregled poruke nije potpun.')
    return {'recipient':str(message['To']),'subject':str(message['Subject']),'body':body.get_content(),
      'filename':part.get_filename(),'mime':part.get_content_type(),'attachment_sha256':word.sha(part.get_payload(decode=True))}

def read(supa,uid,mid,aid):
    r=supa.table('audit_immutable').select('action,metadata',count='exact').eq('user_id',uid)\
      .eq('resource_type','matter_test_draft').eq('resource_id',mid+'/'+aid).in_('action',[CLAIM,RESULT]).limit(3).execute()
    if not isinstance(r.data,list) or type(r.count) is not int or r.count!=len(r.data) or r.count>2:
        raise HTTPException(503,'Potpun status nacrta nije dostupan.')
    result={}
    for row in r.data:
        meta=row['metadata']
        if isinstance(meta,str):
            if len(meta)>16000:raise HTTPException(503,'Status nacrta nije potvrđen.')
            meta=json.loads(meta)
        if not isinstance(meta,dict) or meta.get('eml_id')!=aid or meta.get('matter_id')!=mid or row['action'] in result:
            raise HTTPException(503,'Status nacrta nije jednoznačno potvrđen.')
        result[row['action']]=meta
    return result

def public(records):
    final=records.get(RESULT)
    return {'state':final['state'] if final else 'OUTCOME_UNKNOWN' if CLAIM in records else 'NOT_REQUESTED',
      'test_draft_id':final.get('test_draft_id') if final else None,'live_gmail':False,'sent':False,
      'automatic_retry_allowed':False,'adapter_available':get_adapter() is not None,
      'reason':final.get('reason') if final else 'Proverite ishod; nema automatskog ponavljanja.' if records else None}

async def status(supa,uid,mid,aid):
    word.require(uid);await asyncio.to_thread(word.matter,supa,uid,mid)
    _,raw=await eml.download(supa,uid,mid,aid)
    return {**public(await asyncio.to_thread(read,supa,uid,mid,aid)),'preview':mime_contract(raw)}

async def prepare(supa,uid,mid,aid):
    word.require(uid);adapter=get_adapter()
    if adapter is None:raise HTTPException(404,'Odobren adapter za nacrt nije raspoloživ. EML nije Gmail nacrt.')
    meta,raw=await eml.download(supa,uid,mid,aid);contract=mime_contract(raw)
    if contract['attachment_sha256']!=meta['attachment_sha256']:raise HTTPException(409,'Prilog je promenjen.')
    records=await asyncio.to_thread(read,supa,uid,mid,aid)
    if records:return public(records)
    from shared.audit_immutable import log_action
    common={'eml_id':aid,'matter_id':mid,'eml_sha256':word.sha(raw),'attachment_sha256':meta['attachment_sha256']}
    claim=await log_action(CLAIM,user_id=uid,resource_type='matter_test_draft',resource_id=mid+'/'+aid,metadata=common)
    if not claim:
        records=await asyncio.to_thread(read,supa,uid,mid,aid)
        if records:return public(records)
        raise HTTPException(503,'Pokušaj nije potvrđen. Ne ponavljajte nacrt naslepo.')
    await eml.download(supa,uid,mid,aid)
    try:
        provider_id=await asyncio.to_thread(adapter.create_draft,raw)
        actual=await asyncio.to_thread(adapter.read_draft,provider_id)
        if not isinstance(provider_id,str) or not 1<=len(provider_id)<=200 or mime_contract(actual)!=contract:
            raise ValueError('TEST_DRAFT_CONTENT_MISMATCH')
        final={**common,'state':'CONFIRMED_TEST_DRAFT','test_draft_id':provider_id,'reason':'Potvrđen lokalni testni nacrt; pravi Gmail nije pozvan.'}
    except DefinitelyNotSent:
        final={**common,'state':'NOT_SENT','reason':'Adapter je potvrdio da zahtev nije poslat; nema automatskog ponavljanja.'}
    except Exception:
        return public(await asyncio.to_thread(read,supa,uid,mid,aid))
    await asyncio.to_thread(word.matter,supa,uid,mid);word.require(uid)
    await log_action(RESULT,user_id=uid,resource_type='matter_test_draft',resource_id=mid+'/'+aid,metadata=final)
    return public(await asyncio.to_thread(read,supa,uid,mid,aid))
