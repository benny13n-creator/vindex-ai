"""Optional N06 continuation owned by the existing Office intake lease.

Only a server-registered synthetic client-message document and a confirmed
rule qualify. No second scheduler, serialized user session or cloud transport.
"""
import asyncio,hashlib,json,os,tempfile
from pathlib import Path
from uuid import UUID
from pydantic import BaseModel,ConfigDict,Field
from shared.office_instance import OfficeDenied
from shared.office_results import OfficeResultUnconfirmed

class Recipe(BaseModel):
    model_config=ConfigDict(extra='forbid')
    source_role:str=Field(pattern='^REGISTERED_SYNTHETIC_CLIENT_MESSAGE$')
    rule_id:UUID
    rule_version:int=Field(strict=True,ge=1)
    rule_sha256:str=Field(pattern='^[0-9a-f]{64}$')

def enabled():return os.environ.get('VINDEX_BENI_OFFICE_REPLY_ENABLED')=='1'

def configured(source_id):
    if not enabled():return None
    try:
        values=json.loads(os.environ.get('VINDEX_BENI_OFFICE_REPLY_RECIPES','{}'))
        if not isinstance(values,dict) or len(values)>50:raise ValueError()
        value=values.get(str(source_id))
        return Recipe.model_validate(value) if value is not None else None
    except Exception:raise OfficeDenied('S06_REPLY_RECIPE_UNCONFIRMED') from None

def args(source):
    return {'source_id':source.source_id,'mandate_id':source.mandate_id,'revision':source.revision,
            'lease_revision':source.lease_revision,'destination':source.instance.resource_origin}

def call(source,action,**extra):
    if not enabled():raise OfficeDenied('S06_REPLY_DISABLED')
    return source.instance.client.rpc('beni_office_reply',{'action':action,'a':{**args(source),**extra}}).execute().data

def admit(instance,source_id,mandate_id,revision,actor_id,recipe):
    return instance.client.rpc('beni_office_reply',{'action':'admit','a':{
        'source_id':source_id,'mandate_id':mandate_id,'revision':revision,'actor_id':actor_id,
        'rule_ref':{'id':str(recipe.rule_id),'version':recipe.rule_version,'sha256':recipe.rule_sha256}}}).execute().data

def sha(text):return hashlib.sha256(text.encode()).hexdigest()
def json_sha(value):return sha(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':')))

async def generate(source,text,task,snapshot):
    from shared.draft_instruction import local_endpoint
    from shared.client_reply_composition import compose_client_reply_messages
    from routers.multi_agent import _bez_lazne_evidencije,_sa_granicom
    from shared.office_model import call as model_call
    from openai import AsyncOpenAI
    import httpx
    endpoint=local_endpoint()
    system,message,provenance=compose_client_reply_messages(
        matter_context='Tacna serverska referenca predmeta i izvora: '+json.dumps(snapshot,ensure_ascii=False),
        client_message=text,lawyer_task=task,neutralize_evidence_label=_bez_lazne_evidencije,
        apply_authority_boundary=_sa_granicom,client_message_origin='REGISTERED_SYNTHETIC_DOCUMENT')
    async with AsyncOpenAI(base_url=endpoint,api_key='SYNTHETIC_LOCAL_ONLY',max_retries=0,
        http_client=httpx.AsyncClient(trust_env=False,follow_redirects=False,timeout=15)) as client:
        if str(client.base_url).rstrip('/')!=endpoint:raise OfficeDenied('S06_REPLY_ENDPOINT_UNCONFIRMED')
        response=await model_call(client,{'model':'gpt-4o-mini','messages':[{'role':'system','content':system},{'role':'user','content':message}],
            'max_tokens':400,'temperature':0})
    if response.choices[0].finish_reason!='stop':raise OfficeDenied('S06_REPLY_OUTPUT_INCOMPLETE')
    output=response.choices[0].message.content
    if not isinstance(output,str) or not output.strip() or len(output)>100000:raise OfficeDenied('S06_REPLY_OUTPUT_UNCONFIRMED')
    return output,sha(message),provenance

def payload(source,context,text,output,prompt_hash,provenance):
    snapshot=context['snapshot'];digest=sha(output);task=context['task']
    meta={'verzija':1,'rev':1,'tekst_sha256':digest,'odobrenje':None,
          'poruka_klijenta':{'poreklo':'REGISTERED_SYNTHETIC_DOCUMENT','email_potvrdjen':False,'tekst':text,'sha256':sha(text)},
          'zadatak_advokata':{'tekst':task,'sha256':sha(task)},'poruka_modelu_sha256':prompt_hash,
          'radni_paket':provenance,'izvori':snapshot,'izvori_sha256':json_sha(snapshot),
          'evidencija_izvora':{'ukljuceni':[{'oznaka':'Registrovani izvor','naziv':'Sintetička poruka klijenta','potpun':True,
              'office_source_id':source.source_id,'content_sha256':snapshot['office_content_sha256']}],
              'bez_teksta':[],'izostavljeni':[],'trazeni_nisu_dostavljeni':[]},
          'reference_koje_nisu_dostavljene':[],'office_profile':None}
    return {'user_id':context['actor_id'],'kancelarija_id':source.instance.office_id,'predmet_id':snapshot['predmet_id'],
            'tip':'odgovor_klijentu','naziv':'Nacrt odgovora klijentu','tekst':output,'status':'pending','confidence_score':0,
            'quality_detail':{'n06_client_reply':meta,'n06_rev':1,'n06_text_sha256':digest,'preparation_rule':context['rule_ref']}}

async def continue_reply(source,worker):
    if not enabled():return None
    context=await asyncio.to_thread(call,source,'begin')
    if not isinstance(context,dict):raise OfficeDenied('S06_REPLY_CONTEXT_UNCONFIRMED')
    if context.get('state') in ('NOT_REQUESTED','DONE','WAITING_INPUT','FAILED'):return context
    if context.get('state')!='IN_FLIGHT':raise OfficeDenied('S06_REPLY_OUTCOME_UNCONFIRMED')
    try:
        metadata=await asyncio.to_thread(source.metadata)
        raw=await worker._download_and_decrypt(metadata['storage_path'])
        if hashlib.sha256(raw).hexdigest()!=context['snapshot']['office_content_sha256']:raise OfficeDenied('S06_REPLY_SOURCE_CHANGED')
        suffix=worker._guess_suffix(metadata.get('original_filename'),metadata.get('mime_type'))
        with tempfile.TemporaryDirectory(prefix='s06-reply-') as directory:
            path=Path(directory)/('source'+suffix);path.write_bytes(raw)
            text,scanned,ocr_used,pages,confidence=await asyncio.to_thread(worker._extract_text,path)
        if scanned or not isinstance(text,str) or not text.strip() or len(text)>12000:
            raise OfficeDenied('S06_REPLY_SOURCE_REQUIRES_REVIEW')
        output,prompt_hash,provenance=await generate(source,text,context['task'],context['snapshot'])
        row=payload(source,context,text,output,prompt_hash,provenance)
        try:result=await asyncio.to_thread(call,source,'complete',payload=row)
        except Exception:
            # Publication and link share one SQL transaction. Never regenerate
            # to resolve its lost acknowledgement.
            result=await asyncio.to_thread(call,source,'status')
            if result.get('state')!='DONE':raise OfficeResultUnconfirmed('S06_REPLY_COMMIT_UNCONFIRMED') from None
        if result.get('state')!='DONE':raise OfficeResultUnconfirmed('S06_REPLY_COMMIT_UNCONFIRMED')
        return result
    except OfficeResultUnconfirmed:raise
    except Exception:
        try:await asyncio.to_thread(call,source,'unknown')
        except Exception:pass
        raise OfficeDenied('S06_REPLY_OUTCOME_UNCONFIRMED') from None

def readback(supa,actor,matter,source_id,staging_id=None):
    values={'source_id':source_id,'actor_id':actor,'matter_id':matter}
    if staging_id is not None:values['staging_id']=staging_id
    return supa.rpc('beni_office_reply_read',{'a':values}).execute().data

def public_status(instance,actor,source_id):
    if not enabled():return None
    return instance.client.rpc('beni_office_reply',{'action':'control_status','a':{'source_id':source_id,'actor_id':actor}}).execute().data
