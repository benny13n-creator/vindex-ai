"""Synthetic document-kind and date separation; no legal deadline rule."""
import pytest
from shared.intake_classify import classify_heuristic
from shared.rociste_iz_teksta import nadji_rocista
from shared.intake_extract import extract_deadline
from tests.test_osb002_solo_tok import solo, A, _otpremi, _radnik


@pytest.mark.parametrize('text',[
    'SUDSKI POZIV\nRočište 15.03.2030. u 10:30, sala 2. Tužba se dostavlja u prilogu.',
    'СУДСКИ ПОЗИВ\nРочиште 15.03.2030. у 10:30, сала 2. Тужба је у прилогу.',
    'SUDSKI\nPOZIV\nRociste 15.03.2030. Tuzba u prilogu.',
])
def test_summons_mentioning_lawsuit_is_review_not_forced_lawsuit(text):
    assert classify_heuristic(text)==('other',0.0)


def test_clean_lawsuit_preserves_existing_kind():
    assert classify_heuristic('TUŽBA\nTužilac Ana Test protiv Bore Test')==('lawsuit',.85)


def test_explicit_hearing_time_and_room_from_same_sentence():
    result=nadji_rocista('SUDSKI POZIV\nRočište 15.03.2030. u 10:30, sala 2.')
    assert len(result)==1
    assert result[0]['datum'].isoformat()=='2030-03-15'
    assert result[0]['vreme']=='10:30' and result[0]['sudnica']=='2'


def test_relative_receipt_deadline_is_never_a_calendar_date():
    value,confidence=extract_deadline('Dokument 01.02.2026. Dopuna u roku od 8 dana od prijema. Ročište 15.03.2030. u 10:30.')
    assert value is None or ('8' in value and '2026' not in value and '2030' not in value)


def test_source_bound_review_keeps_delivery_unknown_and_dates_separate():
    from shared.intake_review_context import review_context
    text='Dokument 01.02.2026. SUDSKI POZIV\nRočište 15.03.2030. u 10:30, sala 2. Dopuna u roku od 8 dana od prijema.'
    ctx=review_context(text,{'source_id':'synthetic-source','original_sha256':'a'*64},[text])
    assert ctx['document_kind']=='court_summons' and ctx['requires_review']
    assert ctx['hearing_proposals'][0]['date']=='2030-03-15'
    assert ctx['hearing_proposals'][0]['time']=='10:30' and ctx['hearing_proposals'][0]['room']=='2'
    assert ctx['hearing_proposals'][0]['pages']==[1]
    assert ctx['delivery_date_confirmed'] is False
    assert ctx['relative_deadlines']
    assert all(r['calendar_date'] is None and r['confirmed_receipt_date'] is None for r in ctx['relative_deadlines'])
    assert all(r['trigger']=='receipt' for r in ctx['relative_deadlines'])


def test_ordinary_intake_worker_saves_bound_context_and_status_api_reopens_it(solo,monkeypatch):
    import fitz
    import hashlib
    from unittest.mock import AsyncMock
    import shared.intake_classify as classifier
    client,db=solo
    monkeypatch.setenv('VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED','1')
    forbidden=AsyncMock(side_effect=AssertionError('SUMMONS_MUST_NOT_REACH_CLASSIFIER_MODEL'))
    monkeypatch.setattr(classifier,'classify_llm',forbidden)
    import shared.intake_extract as extractor
    free_text=AsyncMock(return_value={'plaintiff':('Ana Test',.6),'defendant':('Bora Test',.6)})
    monkeypatch.setattr(extractor,'extract_free_text_entities',free_text)
    text='SUDSKI POZIV\nOSNOVNI SUD U BEOGRADU\nP 123/26\nRociste 15.03.2030. u 10:30, sala 2.\nDopuna u roku od 8 dana od prijema.\nDatum dostave nije poznat.\nSYNTHETIC SOURCE ONLY.'
    with fitz.open() as pdf:
        pdf.new_page().insert_text((40,60),text);raw=pdf.tobytes()
    response=_otpremi(client,raw,ime='synthetic-summons.pdf')
    assert response.status_code==202
    jid=response.json()['rezultati'][0]['job_id']
    assert _radnik() is True
    rows=[d for d in db.tabele['intake_documents'] if d['intake_job_id']==jid]
    assert len(rows)==1 and rows[0]['document_type']=='other'
    ctx=rows[0]['source_review']
    assert ctx['source_id']==jid and ctx['original_sha256']==hashlib.sha256(raw).hexdigest()
    assert ctx['provenance']['original_sha256']==hashlib.sha256(raw).hexdigest()
    assert ctx['hearing_proposals'][0]['date']=='2030-03-15'
    assert all(r['calendar_date'] is None for r in ctx['relative_deadlines'])
    assert forbidden.await_count==0
    assert free_text.await_count==1  # one explicit local processor double
    for _ in range(2):
        r=client.get('/api/smart-intake/jobs/'+jid,headers=A)
        assert r.status_code==200,r.text
        assert r.json()['dokument']['pregled_izvora']=={k:v for k,v in ctx.items() if k!='provenance'}
    assert next(j for j in db.tabele['intake_jobs'] if j['id']==jid)['content_sha256']==hashlib.sha256(raw).hexdigest()
    assert _radnik() is False
    assert len([d for d in db.tabele['intake_documents'] if d['intake_job_id']==jid])==1
    assert free_text.await_count==1 and db.naplate==[] and db.vektori==[]
