"""Manual live draft workflow on the canonical append-only audit.

A durable attempt permits one create. A durable provider ID permits only read.
A lost create response with no known ID stays UNKNOWN; it never creates again.
No in-memory lock, send operation, mailbox poll or automatic retry exists.
"""
import asyncio
import json
from email import policy
from email.parser import BytesParser
from fastapi import HTTPException
from shared import matter_output_docx as word, matter_output_eml as eml
from shared import matter_gmail_transport as gmail
from shared.matter_draft_adapter import mime_contract

CLAIM='matter_gmail_draft_attempt'
CREATED='matter_gmail_draft_created'
RESULT='matter_gmail_draft_result'
RESOURCE='matter_gmail_draft'
ACTIONS=(CLAIM,CREATED,RESULT)

def strict_contract(raw,account):
    """Exact visible recipient/body/attachment contract, allowing provider From only."""
    message=BytesParser(policy=policy.default).parsebytes(raw)
    if message.defects or any(len(message.get_all(k,[]))!=1 for k in ('To','Subject','Message-ID')):
        raise HTTPException(409,'MIME zaglavlja poruke nisu jednoznačna.')
    if any(k.lower() in ('cc','bcc','sender') or k.lower().startswith('resent-') for k,v in message.items()):
        raise HTTPException(409,'Poruka ima neprikazane primaoce ili pošiljaoca.')
    if len(message.get_all('From',[]))>1:
        raise HTTPException(409,'Pošiljalac poruke nije jednoznačan.')
    if message.get('From') is not None:
        addresses=getattr(message['From'],'addresses',())
        if len(addresses)!=1 or addresses[0].addr_spec.casefold()!=account:
            raise HTTPException(409,'Pošiljalac poruke ne odgovara odobrenom Gmail nalogu.')
    leaves=[part for part in message.walk() if not part.is_multipart()]
    body=message.get_body(preferencelist=('plain',))
    if (len(leaves)!=2 or body is None or body.get_content_type()!='text/plain'
            or any(part.defects for part in leaves)):
        raise HTTPException(409,'Poruka ima neprikazan MIME deo.')
    return {**mime_contract(raw),'message_id':str(message['Message-ID'])}

def read(supa,uid,mid,aid):
    word.require(uid)
    response=supa.table('audit_immutable').select('action,metadata',count='exact').eq('user_id',uid)\
        .eq('resource_type',RESOURCE).eq('resource_id',mid+'/'+aid).in_('action',list(ACTIONS)).limit(4).execute()
    if not isinstance(response.data,list) or type(response.count) is not int or response.count!=len(response.data) or response.count>3:
        raise HTTPException(503,'Potpun status Gmail nacrta nije dostupan.')
    records={}
    for row in response.data:
        meta=row.get('metadata');action=row.get('action')
        if isinstance(meta,str):
            if len(meta.encode())>4096:raise HTTPException(503,'Status Gmail nacrta nije potvrđen.')
            try:meta=json.loads(meta)
            except ValueError:raise HTTPException(503,'Status Gmail nacrta nije potvrđen.') from None
        if (action not in ACTIONS or action in records or not isinstance(meta,dict)
                or meta.get('eml_id')!=aid or meta.get('matter_id')!=mid):
            raise HTTPException(503,'Status Gmail nacrta nije jednoznačno potvrđen.')
        records[action]=meta
    return records

def public(records):
    final=records.get(RESULT);created=records.get(CREATED)
    return {'state':'CONFIRMED_GMAIL_DRAFT' if final else 'READBACK_PENDING' if created
                     else 'OUTCOME_UNKNOWN' if CLAIM in records else 'NOT_REQUESTED',
        'draft_id':(final or created or {}).get('draft_id'),'live_gmail':True,'sent':False,
        'automatic_retry_allowed':False,'can_verify_existing':bool(created and not final),
        'readback_verified':bool(final),
        'reason':'Nacrt je napravljen i ponovo pročitan; ništa nije poslato.' if final else
            'Poznat nacrt čeka proveru; dozvoljeno je samo ponovno čitanje.' if created else
            'Ishod nije poznat. Ne pravite ponovo isti nacrt; potrebna je provera postojećeg pokušaja.' if records else
            'Pregledajte poruku i izričito potvrdite pravljenje Gmail nacrta.'}

def database_ready(supa,uid,mid):
    word.require(uid)
    try:
        ready=supa.rpc('matter_gmail_draft_ready',{'p_actor':uid,'p_matter':mid}).execute().data
    except Exception:
        raise HTTPException(503,'Trajna zaštita Gmail pokušaja nije potvrđena.') from None
    if ready is not True:
        raise HTTPException(503,'Trajna zaštita Gmail pokušaja nije potvrđena.')

def binding(client):
    g=client.grant
    return word.digest({'purpose':gmail.PURPOSE,'owner':g.owner,'grant':g.grant_id,
                        'account_email':g.email,'account_sub':g.subject})

def common(client,meta,raw,mid,aid):
    return {'schema':1,'matter_id':mid,'eml_id':aid,'eml_sha256':word.sha(raw),
        'attachment_sha256':meta['attachment_sha256'],'grant_id':client.grant.grant_id,
        'account_binding':binding(client)}

def validate(records,expected,contract):
    keys=set(expected)
    for action,meta in records.items():
        extras=set() if action==CLAIM else {'draft_id'} if action==CREATED else {'draft_id','state','verified_contract_sha256'}
        if set(meta)!=keys|extras or any(meta.get(k)!=v for k,v in expected.items()):
            raise HTTPException(409,'Pokušaj pripada drugoj poruci ili Gmail grantu; nema novog pravljenja.')
        if action!=CLAIM and (not isinstance(meta.get('draft_id'),str) or gmail.ID.fullmatch(meta['draft_id']) is None):
            raise HTTPException(503,'Identitet Gmail nacrta nije potvrđen.')
    if (CREATED in records or RESULT in records) and CLAIM not in records:
        raise HTTPException(503,'Poreklo Gmail pokušaja nije potvrđeno.')
    if RESULT in records and (CREATED not in records or records[CREATED]['draft_id']!=records[RESULT]['draft_id']
            or records[RESULT]['state']!='CONFIRMED_GMAIL_DRAFT'
            or records[RESULT]['verified_contract_sha256']!=word.digest(contract)):
        raise HTTPException(503,'Provera Gmail nacrta nije potvrđena.')

async def context(supa,uid,mid,aid):
    word.require(uid)
    client=gmail.get_client(uid)
    await asyncio.to_thread(database_ready,supa,uid,mid)
    meta,raw=await eml.download(supa,uid,mid,aid)
    contract=strict_contract(raw,client.grant.email)
    if contract['attachment_sha256']!=meta['attachment_sha256']:
        raise HTTPException(409,'Prilog nije potvrđen.')
    records=await asyncio.to_thread(read,supa,uid,mid,aid)
    expected=common(client,meta,raw,mid,aid)
    validate(records,expected,contract)
    return client,expected,raw,contract,records

async def status(supa,uid,mid,aid):
    client,expected,raw,contract,records=await context(supa,uid,mid,aid)
    await asyncio.to_thread(word.matter,supa,uid,mid)
    client.guard()
    return {**public(records),'preview':contract}

async def append(action,supa,uid,mid,aid,metadata):
    from shared.audit_immutable import log_action
    try:
        acknowledged=await log_action(action,user_id=uid,resource_type=RESOURCE,resource_id=mid+'/'+aid,metadata=metadata)
    except Exception:
        acknowledged=None
    return acknowledged,await asyncio.to_thread(read,supa,uid,mid,aid)

async def finish(supa,uid,mid,aid,client,records):
    # Recheck scope, office/source and current artifact integrity at every last
    # response boundary, including replay/UNKNOWN. No provider retry is needed.
    await eml.download(supa,uid,mid,aid)
    client.guard()
    return public(records)

async def prepare(supa,uid,mid,aid):
    client,expected,raw,contract,records=await context(supa,uid,mid,aid)
    if RESULT in records or (CLAIM in records and CREATED not in records):
        return await finish(supa,uid,mid,aid,client,records)
    # Authentication/identity/scope failure occurs before a create claim and
    # before any draft request. Token refresh cannot issue a draft.
    try:
        await asyncio.to_thread(client.authenticate)
    except gmail.GmailUnavailable:
        raise HTTPException(503,'Gmail prijava, identitet ili dozvola nisu potvrđeni. Nacrt nije zatražen.') from None
    await eml.download(supa,uid,mid,aid)
    client.guard()
    if not records:
        acknowledged,records=await append(CLAIM,supa,uid,mid,aid,expected)
        validate(records,expected,contract)
        if not acknowledged:
            # Even if the claim committed, this request cannot rely on the ack.
            # It did not call create; nobody may infer a safe new create.
            if records:return await finish(supa,uid,mid,aid,client,records)
            raise HTTPException(503,'Upis pokušaja nije potvrđen; proverite status pre ponavljanja.')
        if records.get(CLAIM)!=expected:
            raise HTTPException(503,'Trajni pokušaj nije potvrđen.')
        await eml.download(supa,uid,mid,aid)
        try:
            identity=await asyncio.to_thread(client.create_draft,raw)
        except gmail.GmailUnavailable:
            return await finish(supa,uid,mid,aid,client,await asyncio.to_thread(read,supa,uid,mid,aid))
        # Keep the returned ID even if access changed during the provider call.
        # This is technical evidence of an already attempted external effect,
        # not permission to perform a new read or publish a business result.
        _,records=await append(CREATED,supa,uid,mid,aid,{**expected,'draft_id':identity})
        validate(records,expected,contract)
        if CREATED not in records:
            return await finish(supa,uid,mid,aid,client,records)
    identity=records[CREATED]['draft_id']
    await eml.download(supa,uid,mid,aid)
    client.guard()
    try:
        actual=await asyncio.to_thread(client.read_draft,identity)
    except gmail.GmailUnavailable:
        return await finish(supa,uid,mid,aid,client,records)
    try:verified=strict_contract(actual,client.grant.email)==contract
    except HTTPException:verified=False
    if not verified:
        # Never overwrite the provider's draft or create another on mismatch.
        return {**await finish(supa,uid,mid,aid,client,records),'reason':'Sadržaj Gmail nacrta nije potvrđen; nema novog pravljenja ili slanja.'}
    await eml.download(supa,uid,mid,aid)
    client.guard()
    _,records=await append(RESULT,supa,uid,mid,aid,{**expected,'draft_id':identity,
        'state':'CONFIRMED_GMAIL_DRAFT','verified_contract_sha256':word.digest(contract)})
    validate(records,expected,contract)
    return await finish(supa,uid,mid,aid,client,records)
