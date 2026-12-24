"""Worker/finalizer language continuity through normal HTTP; Auth/DB/Storage and extractor doubles."""
import hashlib
from uuid import uuid4

import pytest
from tests.test_osb002_solo_tok import solo,A,_novi_predmet,_radnik
from tests.test_night01_ocr_admission import storage_metadata,upload

VALUES={'case_number':'P 123/26','court':'Osnovni sud u Beogradu',
        'plaintiff':'Ana Test','defendant':'Bora Test','amount':'18.000,50 dinara'}
LATIN='SYNTHETIC\nBroj predmeta: P 123/26\nOsnovni sud u Beogradu\nTuzilac: Ana Test\nTuzeni: Bora Test\nIznos: 18.000,50 dinara.'
LEGACY='SYNTHETIC\nBroj predmeta: П 123/26\nОсновни суд у Београду\nTuzilac: Ana Test\nTuzeni: Bora Test\nIznos: 18.000,50 dinara.'

def exercise(solo,monkeypatch,extractor_probe=None,finalize_policy=True,invalid_policy=False):
    from pathlib import Path
    import asyncio
    import uploaded_doc.extractor as extraction
    import shared.intake_extract as entities
    from shared.ocr_language import current,active,OCRLanguageUnconfirmed
    from routers.multi_agent import _kontekst_predmeta,_bez_lazne_evidencije,_sa_granicom
    from shared.client_reply_composition import compose_client_reply_messages
    monkeypatch.setenv('VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED','1')
    client,db=solo;_,mid=_novi_predmet(client,db)
    calls=[]
    def extract(path):
        language=current();calls.append(language)
        if extractor_probe is not None:return extractor_probe(path)
        if active() and language is None:raise OCRLanguageUnconfirmed('OCR_SOURCE_LANGUAGE_UNCONFIRMED')
        text=LATIN if language=='eng' else LEGACY
        return text,False,True,[text],.99
    async def literal(text):
        return {k:(v,.9) for k,v in VALUES.items() if k in ('court','plaintiff','defendant') and v in text}
    monkeypatch.setattr(extraction,'extract',extract)
    monkeypatch.setattr(entities,'extract_free_text_entities',literal)
    root=Path(__file__).resolve().parents[1];raw=(root/'tests/night01_b4/fields.pdf').read_bytes()
    receipt=upload(client,raw,str(uuid4()),'eng');assert receipt.status_code==202
    jid=receipt.json()['rezultati'][0]['job_id'];assert _radnik()
    document=next(x for x in db.tabele['intake_documents'] if x['intake_job_id']==jid)
    for row in [x for x in db.tabele['extracted_entities'] if x['document_id']==document['id'] and x['entity_type'] in VALUES]:
        r=client.post('/api/smart-intake/entities/'+row['id']+'/correct',json={'corrected_value':VALUES[row['entity_type']]},headers=A)
        assert r.status_code==200
    state=client.get('/api/smart-intake/jobs/'+jid,headers=A).json()
    if state['job']['status']=='awaiting_review':
        assert client.post('/api/smart-intake/jobs/'+jid+'/review/resolve',headers=A).status_code==200
    if not finalize_policy:
        monkeypatch.setenv('VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED','0')
        next(x for x in db.tabele['intake_jobs'] if x['id']==jid).pop('ocr_language',None)
    if invalid_policy is not False:
        next(x for x in db.tabele['intake_jobs'] if x['id']==jid)['ocr_language']=invalid_policy
    response=client.post('/api/smart-intake/jobs/'+jid+'/finalize',json={'predmet_id':mid},headers=A)
    if invalid_policy is not False:
        assert response.status_code==200 and response.json()['prikacivanje']=='NIJE_PRIKACENO'
        assert not db.tabele['predmet_dokumenti'] and not db.tabele['staging_memory']
        assert current() is None
        return
    assert response.status_code==200 and response.json()['prikacivanje']=='POTPUNO'
    context,verified,sources=asyncio.run(_kontekst_predmeta(db,'uid-A',mid,zahtev='SYNTHETIC priprema',n06_snimak=True,pomocni_kontekst=False))
    assert verified and sources['_n06_source_snapshot']['korekcije_pouzdano_proverene']
    _,prompt,_=compose_client_reply_messages(matter_context=context,client_message='SYNTHETIC',lawyer_task='SYNTHETIC',
        neutralize_evidence_label=_bez_lazne_evidencije,apply_authority_boundary=_sa_granicom)
    saved=next(x for x in db.tabele['predmet_dokumenti'] if x.get('source_intake_job_id')==jid)
    original=client.get('/api/smart-intake/jobs/'+jid+'/original',headers=A)
    assert original.status_code==200
    proof={'languages':calls,'source_hash_same':hashlib.sha256(original.content).hexdigest()==hashlib.sha256(raw).hexdigest(),
        'saved_matches_worker':saved['tekst_sadrzaj']==LATIN,'prompt_case':VALUES['case_number'] in prompt,'prompt_court':VALUES['court'] in prompt}
    print('FINALIZER_CONTEXT_PROJECTION',proof)
    if finalize_policy:
        assert proof['languages']==['eng','eng'],proof
        assert proof['source_hash_same'] and proof['saved_matches_worker'] and proof['prompt_case'] and proof['prompt_court'],proof
    else:
        assert proof['languages']==['eng',None] and proof['source_hash_same'],proof
        assert saved['tekst_sadrzaj']==LEGACY
    assert current() is None,'request must not leak language to next task'
    return proof

def test_confirmed_language_survives_worker_finalize_and_n06(solo,storage_metadata,monkeypatch):
    exercise(solo,monkeypatch)

def test_off_legacy_finalization_keeps_prior_policy_without_new_column(solo,storage_metadata,monkeypatch):
    exercise(solo,monkeypatch,finalize_policy=False)

@pytest.mark.parametrize('language',[None,'unconfirmed-not-allowed'])
def test_missing_or_invalid_durable_policy_cannot_finalize_a_scan(solo,storage_metadata,monkeypatch,language):
    exercise(solo,monkeypatch,invalid_policy=language)

