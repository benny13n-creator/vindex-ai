"""Known original page, not an OCR/model accuracy claim."""
from pathlib import Path
import hashlib
import fitz
import pytest

from shared.intake_provenance import evidence, locate_entities, entity_location
from tests.test_osb002_solo_tok import solo, A, B, _novi_predmet, _otpremi


def test_literal_court_is_on_page_two_but_wrong_high_confidence_number_is_not_located():
    raw=(Path(__file__).parent/'fixtures/night01/pages.pdf').read_bytes()
    with fitz.open(stream=raw,filetype='pdf') as pdf:
        pages=[p.get_text() for p in pdf]
    assert len(pages)==2
    assert 'Osnovni sud u Beogradu' not in pages[0]
    assert 'Osnovni sud u Beogradu' in pages[1] and 'P 123/26' in pages[1]
    entities=[{'entity_type':'court','value':'Osnovni sud u Beogradu','confidence':.99},
              {'entity_type':'case_number','value':'P 999/26','confidence':.99}]
    record=locate_entities(evidence({'id':'synthetic-source','mime_type':'application/pdf',
        'content_sha256':hashlib.sha256(raw).hexdigest()},raw,'\n'.join(pages),pages,False),entities,'\n'.join(pages),pages)
    assert entity_location(record,entities[0])['pages']==[2]
    wrong=entity_location(record,entities[1])
    assert wrong['pages']==[] and wrong['status']=='NOT_LOCATED'
    corrected={**entities[1],'corrected_value':'P 123/26'}
    assert entity_location(record,corrected)=={'status':'LAWYER_CORRECTED','pages':[]}


def test_actual_page_http_uses_same_original_and_current_access(solo):
    from shared.intake_provenance import render_original_page
    client,db=solo;_,pid=_novi_predmet(client,db)
    raw=(Path(__file__).parent/'fixtures/night01/pages.pdf').read_bytes()
    response=_otpremi(client,raw,ime='synthetic.pdf')
    jid=response.json()['rezultati'][0]['job_id']
    job=next(j for j in db.tabele['intake_jobs'] if j['id']==jid);job['predmet_id']=pid
    url='/api/smart-intake/jobs/'+jid+'/original'
    r=client.get(url+'/pages/2',headers=A)
    assert r.status_code==200 and r.content==render_original_page(raw,2)
    # Frozen, visually reviewed expected page, not generated from the response.
    gold=(Path(__file__).parent/'fixtures/night01/page2.png').read_bytes()
    assert fitz.Pixmap(r.content).samples==fitz.Pixmap(gold).samples
    assert r.headers['X-Vindex-Original-Page']=='2'
    assert r.headers['X-Vindex-Original-SHA256']==hashlib.sha256(raw).hexdigest()
    assert r.headers['X-Vindex-Preview-SHA256']==hashlib.sha256(r.content).hexdigest()
    assert 'no-store' in r.headers['cache-control']
    assert client.get(url,headers=A).content==raw
    assert client.get(url+'/pages/2',headers=B).status_code==404
    assert client.get(url+'/pages/3',headers=A).status_code==422
    case=next(p for p in db.tabele['predmeti'] if p['id']==pid);case['user_id']='uid-B'
    assert client.get(url+'/pages/2',headers=A).status_code==404


def test_revocation_during_render_prevents_png_delivery(solo,monkeypatch):
    from shared import intake_provenance as source
    client,db=solo;_,pid=_novi_predmet(client,db)
    raw=(Path(__file__).parent/'fixtures/night01/pages.pdf').read_bytes()
    jid=_otpremi(client,raw,ime='synthetic.pdf').json()['rezultati'][0]['job_id']
    next(j for j in db.tabele['intake_jobs'] if j['id']==jid)['predmet_id']=pid
    case=next(p for p in db.tabele['predmeti'] if p['id']==pid)
    render=source.render_original_page
    def revoke(raw,page):
        result=render(raw,page);case['user_id']='uid-B';return result
    monkeypatch.setattr(source,'render_original_page',revoke)
    r=client.get('/api/smart-intake/jobs/'+jid+'/original/pages/2',headers=A)
    assert r.status_code==404 and not r.content.startswith(b'\x89PNG')


@pytest.mark.parametrize('page',[0,3,2001,True])
def test_invalid_original_page_not_invented(page):
    from shared.intake_provenance import render_original_page
    raw=(Path(__file__).parent/'fixtures/night01/pages.pdf').read_bytes()
    with pytest.raises((ValueError,IndexError)):render_original_page(raw,page)


def test_large_page_refused_before_pixel_allocation():
    from shared.intake_provenance import render_original_page
    with fitz.open() as pdf:
        pdf.new_page(width=9000,height=9000);raw=pdf.tobytes()
    with pytest.raises(ValueError,match='ORIGINAL_VIEW_LIMIT'):render_original_page(raw,1)
