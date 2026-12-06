"""Opt-in synthetic hearing origin; existing hearing/audit writers only.

The durable human decision precedes the row insert. Its stable target ID lets
an explicit retry reconcile a lost insert acknowledgement, without schema DDL.
An intent without a hearing is not a completed hearing.
"""
import hashlib,re
from uuid import uuid5,NAMESPACE_URL
from fastapi import HTTPException
from shared.rok_source_approval import fingerprint,SourceUnconfirmed

ACTION='rociste_predlog_odluka'

def source_revision(doc,uid,pid):
    text=doc.get('tekst_sadrzaj')
    if not isinstance(text,str) or not text.strip() or not re.fullmatch('[0-9a-f]{64}',doc.get('content_sha256') or ''):
        raise SourceUnconfirmed('HEARING_DOCUMENT_REVISION_UNCONFIRMED')
    return {'id':str(doc['id']),'owner_id':uid,'matter_id':pid,'content_sha256':doc['content_sha256'],
            'text_sha256':hashlib.sha256(text.encode()).hexdigest(),'updated_at':str(doc.get('updated_at') or '')}

def proposals(uid,pid,docs,today):
    from shared.rociste_iz_teksta import nadji_rocista,sud_iz_teksta,broj_iz_teksta
    if len(docs)>=500:raise SourceUnconfirmed('HEARING_DOCUMENT_SET_TRUNCATED')
    out=[]
    for doc in docs:
        if not (doc.get('tekst_sadrzaj') or '').strip():continue
        src=source_revision(doc,uid,pid);text=doc['tekst_sadrzaj']
        for index,event in enumerate(nadji_rocista(text)):
            if event['datum']<today:continue
            fields={'datum':event['datum'].isoformat(),'vreme':event['vreme'],'sud':sud_iz_teksta(text),
                    'sudnica':event['sudnica'],'broj_predmeta_suda':broj_iz_teksta(text)}
            binding={'version':1,'owner_id':uid,'matter_id':pid,'source':src,'citat':event['citat'],'occurrence':index,'event':fields}
            key=fingerprint(binding);target=str(uuid5(NAMESPACE_URL,'vindex/hearing/'+uid+'/'+pid+'/'+key))
            out.append({**fields,'kljuc':key,'predlog_ref':key,'target_id':target,'_binding':binding,
                        'izvori':[{'dokument_id':src['id'],'naziv':doc.get('naziv_fajla') or 'Dokument','citat':event['citat'],'revision_sha256':fingerprint(src)}]})
    return out

def decisions(supa,uid,rid):
    rows=supa.table('audit_immutable').select('user_id,metadata').eq('action',ACTION).eq('resource_type','rociste').eq('resource_id',rid).eq('user_id',uid).execute().data or []
    from shared.rok_ispravka import _metadata
    return [_metadata(row).get('hearing_source_binding_v1') for row in rows]

def binding_current(supa,uid,pid,binding):
    doc=supa.table('predmet_dokumenti').select('*').eq('id',binding['source']['id']).eq('user_id',uid).eq('predmet_id',pid).maybe_single().execute().data
    if not doc:raise SourceUnconfirmed('HEARING_DOCUMENT_UNAVAILABLE')
    return source_revision(doc,uid,pid)==binding['source']

def current(supa,uid,row):
    values=decisions(supa,uid,str(row['id']))
    if not values:return True  # legacy/manual canonical state; no origin claim
    if any(not isinstance(b,dict) or b!=values[0] for b in values):return False
    binding=values[0]
    if binding.get('owner_id')!=uid or binding.get('matter_id')!=row.get('predmet_id'):return False
    for key,value in binding['event'].items():
        actual=row.get(key)
        if key=='vreme':actual=str(actual or '')[:5];value=str(value or '')[:5]
        if str(actual or '')!=str(value or ''):return False
    return binding_current(supa,uid,row['predmet_id'],binding)

def resolve(supa,uid,pid,key,ref,today):
    case=supa.table('predmeti').select('id,brisanje_zapoceto').eq('id',pid).eq('user_id',uid).maybe_single().execute().data
    if not case or case.get('brisanje_zapoceto'):raise HTTPException(404,'Predmet nije dostupan.')
    rejected=supa.table('audit_immutable').select('resource_id').eq('action','rociste_predlog_odbacen').eq('resource_type','rociste_predlog').eq('user_id',uid).eq('resource_id',pid+'|'+str(key)).execute().data
    if rejected:raise HTTPException(409,'Ovaj predlog je odbačen; nema nove odluke.')
    docs=supa.table('predmet_dokumenti').select('*').eq('predmet_id',pid).eq('user_id',uid).limit(500).execute().data or []
    selected=next((p for p in proposals(uid,pid,docs,today) if p['kljuc']==key and p['predlog_ref']==ref),None)
    if selected is None:raise HTTPException(409,'Predlog ili revizija izvora su promenjeni. Potreban je nov pregled.')
    return selected
