"""Prepare only the edit step through existing synthetic intake and N06 routes."""
import json
from tests.beni_night.s10_fixture import setup
from tests.beni_night.s10_revision_fixture import install
from tests.test_osb002_solo_tok import A

NOTE='Advokatska napomena ostaje.'


def prepared(lab,monkeypatch,folder):
    revision_calls=install(monkeypatch)
    state=setup(lab,monkeypatch,folder)
    assert state['engine'].step(state['conn'],'o1')=='COMPLETED'
    state['drain']()
    sid=json.loads(state['store'].get(state['conn'],'o1')['data'])['staging_id']
    k=state['client'];initial=k.get('/api/staging/'+sid,headers=A).json()
    assert initial['rev']==1 and initial['tekst'].count('18.000')==1
    assert 'Prilog B' not in initial['tekst']
    saved=k.patch('/api/staging/'+sid+'/tekst',headers=A,json={
        'tekst':initial['tekst']+'\n'+NOTE,'rev':initial['rev'],'sha256':initial['sha256']})
    assert saved.status_code==200,saved.text
    base=k.get('/api/staging/'+sid,headers=A).json()
    assert base['id']==sid and base['rev']==2 and base['tekst']==initial['tekst']+'\n'+NOTE
    return {**state,'sid':sid,'base':base,'revision_calls':revision_calls}
