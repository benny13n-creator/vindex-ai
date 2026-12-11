"""S12 source evidence through existing intake, worker, writers and authenticated API."""
import copy
import json
import hashlib
import re
from pathlib import Path

import pytest
from tests.test_osb002_solo_tok import A, B, solo, _radnik, _do_kraja_dogadjaja
from tests.test_n7_azuriranje_predmeta import lanac
from tests.beni_night.paths import session_root

INPUTS=Path(__file__).parent/'fixtures/beni_s12'


def frozen(name):
    return (INPUTS/name).read_bytes()


def receive(k,b,pid,name,delivery):
    reply=k.post('/api/smart-intake/documents',headers={**A,'Idempotency-Key':delivery},
        files=[('files',('zapisnik.txt' if name.startswith('minutes') else name,frozen(name),'text/plain'))])
    assert reply.status_code==202, reply.text
    row=reply.json()['rezultati'][0];assert row['ok'],reply.text
    jid=row['job_id']
    for _ in range(3):_radnik()
    job=next(j for j in b.tabele['intake_jobs'] if j['id']==jid)
    if job['status']=='awaiting_review':
        r=k.post('/api/smart-intake/jobs/'+jid+'/review/resolve',headers=A);assert r.status_code==200,r.text
    reply=k.post('/api/smart-intake/jobs/'+jid+'/finalize',headers=A,json={'predmet_id':pid})
    assert reply.status_code==200,reply.text
    _do_kraja_dogadjaja(b)
    docs=[d for d in b.tabele['predmet_dokumenti'] if d.get('source_intake_job_id')==jid and d['predmet_id']==pid]
    assert len(docs)==1
    doc=docs[0]
    return jid,doc


@pytest.fixture
def case(lanac,monkeypatch):
    k,b=lanac
    monkeypatch.setenv('VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED','1')
    import routers.evidence as ev
    def extract(name,text):
        # Controlled model response from actual submitted input, never expected.json.
        quotes=[line.strip() for line in text.splitlines() if line.strip() and not line.startswith('SYNTHETIC')]
        return {'tip_dokaza':'dopis','pravni_elementi':[], 'ai_tags':{},'kljucne_cinjenice':quotes}
    monkeypatch.setattr(ev,'_klasifikuj_dokument',extract)
    r=k.post('/api/predmeti',headers=A,json={'naziv':'SYNTHETIC P 7101/2026','tip':'Parnični','opis':'SYNTHETIC interni pregled; nije stvarni spis'})
    assert r.status_code==200,r.text
    pid=r.json()['predmet']['id']
    import routers.case_dna as cd
    async def genome(client, combined, n):
        # Explicit local model double: its input is the actual source/prompt, not the oracle.
        b.genome_pozivi.append(combined)
        dates=[]
        if '20. novembra 2030' in combined:
            dates.append({'opis':'Zapisnik navodi sastanak', 'datum':'2030-11-20','znacaj':'bitno','lokacija':'DOK-01'})
        if '18. novembra 2030' in combined:
            dates.append({'opis':'Tvrdnja stranke o sastanku', 'datum':'2030-11-18','znacaj':'bitno','lokacija':'DOK-02'})
        claims=re.findall(r'(CLAIM-\d+): ([^\n]+)',combined)
        minutes=next((ref for ref,text in claims if text.startswith('U zapisniku je naveden iznos 20.000')),None)
        party=next((ref for ref,text in claims if text.startswith('Tužilac tvrdi')),None)
        conflicts=[]
        if minutes and party:
            conflicts=[{'issue_label':'Sporni iznos','claim_refs':[minutes,party],
                'relation_type':'cinjenica_cinjenica','opis':'Zapisnik i stranka navode razlicite iznose.',
                'tezina':'vazna','lokacija_1':'DOK-01','lokacija_2':'DOK-02'}]
        return json.dumps({'pravna_teorija':{'pravni_identitet':'SYNTHETIC parnicni pregled','relevantni_zakoni':[]},
            'datumi_kljucni':dates,'kontradikcije':conflicts,'rokovi_kriticni':[],
            'nedostaje':[{'dokument':'Prilog B','hitnost':'vazno','opis':'Potreban je pregled izvornog priloga.'}]
                if 'Prilog B nije dostavljen.' in combined else []})
    monkeypatch.setattr(cd,'_pozovi_genome_api',genome)
    yield k,b,pid


def view(k,pid):
    r=k.get('/api/predmeti/'+pid+'/genome-v2',headers=A)
    assert r.status_code==200,r.text
    return r.json()


def assert_bound_claim(k,b,pid,jid,doc,claim,filename):
    from shared.vector_identity import verzija_dokumenta
    assert claim['dokument_id']==doc['id']
    location=claim['lokacija']
    assert location['dokument_id']==doc['id']
    assert location['nacin']=='egzaktan'
    preview=k.get(f'/api/predmeti/{pid}/dokumenti/{doc["id"]}/preview',headers=A)
    assert preview.status_code==200 and preview.json()['dostupan']
    text=preview.json()['tekst']
    assert text[location['start']:location['kraj']]==claim['vrednost']
    # strana_procena is deliberately NOT a physical page; TXT has a segment.
    assert 'strana' not in location and 'physical_page' not in location
    assert doc['content_sha256']==verzija_dokumenta(doc['tekst_sadrzaj'])
    assert doc['source_intake_job_id']==jid
    original=k.get('/api/smart-intake/jobs/'+jid+'/original',headers=A)
    assert original.status_code==200,original.text
    assert original.content==frozen(filename)
    job=next(j for j in b.tabele['intake_jobs'] if j['id']==jid)
    assert hashlib.sha256(original.content).hexdigest()==job['content_sha256']
    expected=json.loads(frozen('expected.json'))
    source=next(x for x in expected['inputs'] if x['file']==filename)
    assert job['content_sha256']==source['sha256']
    assert claim['poreklo']=='SOURCE_FACT'  # quote found, never a court finding
    return original.content


def test_source_claim_is_bound_to_saved_original_revision_and_segment(case):
    k,b,pid=case;jid,doc=receive(k,b,pid,'minutes_v1.txt','S12-MINUTES-1')
    data=view(k,pid)
    folder=session_root()/'evidence'/'s12-step1-source';folder.mkdir(parents=True,exist_ok=True)
    (folder/'observed.json').write_text(json.dumps({'job_id':jid,'document':doc,'evidence_response':data,'claims':b.tabele.get('predmet_dokazi',[])},ensure_ascii=False,indent=2,default=str),encoding='utf-8')
    claim=next(row for row in data['dokazi']['tvrdnje'] if '20.000 dinara' in row['vrednost'])
    assert_bound_claim(k,b,pid,jid,doc,claim,'minutes_v1.txt')
    # Independent checker must reject loss of the source identity or exact segment.
    for key,value in [('dokument_id','wrong-source'),('lokacija',{**claim['lokacija'],'start':0})]:
        wrong=copy.deepcopy(claim);wrong[key]=value
        with pytest.raises(AssertionError):assert_bound_claim(k,b,pid,jid,doc,wrong,'minutes_v1.txt')
    assert not b.tabele.get('billing_entries') and not b.tabele.get('fakture')
    assert k.get('/api/predmeti/'+pid+'/genome-v2',headers=B).status_code==404
    assert k.get('/api/smart-intake/jobs/'+jid+'/original',headers=B).status_code==404


def test_same_name_new_bytes_keeps_both_source_versions_and_originals(case):
    k,b,pid=case
    j1,d1=receive(k,b,pid,'minutes_v1.txt','S12-VERSION-1')
    old=copy.deepcopy(d1)
    j2,d2=receive(k,b,pid,'minutes_v2.txt','S12-VERSION-2')
    assert j1!=j2 and d1['id']!=d2['id']
    assert d1['naziv_fajla']==d2['naziv_fajla']=='zapisnik.txt'
    assert d1['content_sha256']!=d2['content_sha256']
    assert d1==old
    data=view(k,pid)
    for jid,doc,amount,name in [(j1,d1,'20.000','minutes_v1.txt'),(j2,d2,'22.000','minutes_v2.txt')]:
        claim=next(t for t in data['dokazi']['tvrdnje'] if t['dokument_id']==doc['id'] and amount in t['vrednost'])
        assert_bound_claim(k,b,pid,jid,doc,claim,name)


def test_party_claim_conflict_chronology_and_missing_proof_remain_for_review(case):
    k,b,pid=case
    j1,d1=receive(k,b,pid,'minutes_v1.txt','S12-CONFLICT-MINUTES')
    j2,d2=receive(k,b,pid,'party_claim.txt','S12-CONFLICT-PARTY')
    data=view(k,pid)
    claims=data['dokazi']['tvrdnje']
    folder=session_root()/'evidence'/'s12-step1-conflict';folder.mkdir(parents=True,exist_ok=True)
    (folder/'observed.json').write_text(json.dumps({'view':data,'documents':b.tabele['predmet_dokumenti'],
        'claims':b.tabele['predmet_dokazi'],'prompts':b.genome_pozivi},ensure_ascii=False,indent=2,default=str),encoding='utf-8')
    party=next(t for t in claims if t['vrednost'].startswith('Tužilac tvrdi'))
    minute=next(t for t in claims if t['vrednost'].startswith('U zapisniku je naveden iznos 20.000'))
    assert_bound_claim(k,b,pid,j2,d2,party,'party_claim.txt')
    assert_bound_claim(k,b,pid,j1,d1,minute,'minutes_v1.txt')
    assert '18.000' in party['vrednost'] and '20.000' in minute['vrednost']
    pending=data['kontradikcije']['za_pregled']
    assert len(pending)==1, data['kontradikcije']
    assert not data['kontradikcije']['aktivne'], 'AI suggestion is not lawyer confirmation'
    members={c['dokaz_id'] for c in b.tabele['predmet_contradiction_claims'] if c['contradiction_id']==pending[0]['id'] and not c.get('removed_at')}
    assert members=={party['id'],minute['id']}
    timeline=data['hronologija']['stavke']
    assert [(s['datum'],s['lokacija']['dokument_id']) for s in timeline]==[('2030-11-18',d2['id']),('2030-11-20',d1['id'])]
    assert all(s['poreklo']=='AI_ANALYSIS' for s in timeline)
    assert 'Prilog B' in json.dumps(data['nedostaje'],ensure_ascii=False)
    assert not b.tabele.get('billing_entries') and not b.tabele.get('fakture')
    assert view(k,pid)['dokazi']==data['dokazi'], 'reopen reads the same saved claims'
