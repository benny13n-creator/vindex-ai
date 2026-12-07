import copy,hashlib,json
from tests.beni_night.paths import session_root
from pathlib import Path
import pytest
from tests.beni_night.s09_corpus import build,reconcile
ROOT=session_root()

def test_freeze_500_real_mixed_files():
    m=build(ROOT/'runtime/s09/frozen')
    assert len(m['events'])==500 and m['distinct_hashes']>=480
    assert m['defined_pdf_pages']>200 and m['image_files']==100
    for row in m['events']:
        raw=Path(row['path']).read_bytes();assert len(raw)==row['byte_count'] and hashlib.sha256(raw).hexdigest()==row['sha256']
    assert {r['extension'] for r in m['events']}=={'pdf','docx','txt','png','jpg','zip'}
    assert len({r['byte_count'] for r in m['events']})>100
    (ROOT/'evidence/S09-manifest-summary.json').write_text(json.dumps({k:v for k,v in m.items() if k!='events'},indent=2)+'\n',encoding='utf-8')

@pytest.mark.parametrize('damage',['missing','duplicate','wrong_state','wrong_bytes'])
def test_independent_oracle_rejects_corruption(damage):
    m=json.loads((ROOT/'runtime/s09/frozen/manifest.json').read_text())['events']
    observed=[dict(input_id=r['input_id'],sha256=r['sha256'],outcome=r['expect'],job_id=r['input_id'] if r['expect']!='rejected' else None) for r in m]
    assert reconcile(m,observed)
    bad=copy.deepcopy(observed)
    if damage=='missing':bad.pop()
    if damage=='duplicate':bad[-1]=copy.deepcopy(bad[0])
    if damage=='wrong_state':bad[0]['outcome']='failed'
    if damage=='wrong_bytes':bad[0]['sha256']='0'*64
    with pytest.raises(AssertionError):reconcile(m,bad)


def test_duplicate_link_expectations_are_frozen_from_manifest_not_app_rows():
    from tests.beni_night.s09_corpus import link_expectations
    rows=[dict(owner_B='A',sha256='same',matter_B='TEST-01',expect='review'),dict(owner_B='A',sha256='same',matter_B='TEST-02',expect='review'),dict(owner_B='B',sha256='same',matter_B='TEST-01',expect='review'),dict(owner_B='A',sha256='other',matter_B=None,expect='review')]
    assert [r['link_expect_B'] for r in link_expectations(rows)]==['linked','review_duplicate','linked','none']
