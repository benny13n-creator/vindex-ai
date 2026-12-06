"""Current matter authorization precedes listing/reading active N06 content."""
from tests.test_osb002_solo_tok import solo,A
from tests.test_s06_instruction import fixture
import pytest

def test_saved_reply_listing_does_not_reveal_a_transferred_matter(solo,monkeypatch):
    c,db,row,_,_=fixture(solo,monkeypatch)
    matter=row['predmet_id']
    assert c.get('/api/staging/predmet/'+matter,headers=A).status_code==200
    next(x for x in db.tabele['predmeti'] if x['id']==matter)['user_id']='uid-B'
    response=c.get('/api/staging/predmet/'+matter,headers=A)
    assert response.status_code==404
    assert 's06-instruction' not in response.text

@pytest.mark.parametrize('mode',['owner','tombstone'])
def test_denial_precedes_n06_content_fetch_for_all_read_and_edit_paths(solo,monkeypatch,mode):
    c,db,row,_,body=fixture(solo,monkeypatch)
    matter=next(x for x in db.tabele['predmeti'] if x['id']==row['predmet_id'])
    if mode=='owner':matter['user_id']='uid-B'
    else:matter['brisanje_zapoceto']='2026-12-06T00:00:00Z'
    original=db.table;selections=[]
    def table(name):
        query=original(name)
        select=query.select
        def selected(fields,*args,**kwargs):
            if name=='staging_memory':selections.append(fields)
            return select(fields,*args,**kwargs)
        query.select=selected
        return query
    monkeypatch.setattr(db,'table',table)
    url='/api/staging/'+row['id']
    responses=[c.get('/api/staging/predmet/'+row['predmet_id'],headers=A),c.get(url,headers=A),
        c.post(url+'/docx',headers=A),c.patch(url+'/tekst',headers=A,json={'tekst':'Forbidden','rev':1,'sha256':body['base_sha256']})]
    assert [x.status_code for x in responses]==[404]*4
    assert selections and all('tekst' not in x and 'quality_detail' not in x and 'naziv' not in x for x in selections)
    assert row['tekst'].startswith('Iznos je 18.000') and row['quality_detail']['n06_rev']==1
