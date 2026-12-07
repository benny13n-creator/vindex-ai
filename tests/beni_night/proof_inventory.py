import copy
import hashlib
from pathlib import Path
import pytest
from tests.s08_corpus import reconcile
from tests.test_s08_inventory import observed
from tests.beni_night.corpus import build_night

def test_night_inventory_contains_real_distinct_files_and_three_page_sources(tmp_path):
    import fitz
    m=build_night(tmp_path)
    assert reconcile(m['base'],observed(m['base']))
    for row in m['base']['events']+m['extra']:
        raw=Path(row['path']).read_bytes()
        assert len(raw)==row['byte_count']
        assert hashlib.sha256(raw).hexdigest()==row['raw_sha256']
    for row in m['extra'][:2]:
        with fitz.open(row['path']) as pdf:assert len(pdf)==row['physical_pages']==3
    assert len({r['raw_sha256'] for r in m['extra']})==4
    assert m['extra'][2]['byte_count']==0 and m['extra'][3]['byte_count']==25*1024*1024+1

@pytest.mark.parametrize('damage',['missing','duplicate','wrong_case','wrong_bytes'])
def test_night_inventory_rejects_control_damage(tmp_path,damage):
    m=build_night(tmp_path)['base'];rows=observed(m)
    if damage=='missing':rows.pop()
    if damage=='duplicate':rows[-1]=copy.deepcopy(rows[0])
    if damage=='wrong_case':rows[0]['matter']='TEST-02'
    if damage=='wrong_bytes':rows[0]['raw_sha256']='0'*64
    with pytest.raises(AssertionError):reconcile(m,rows)


def test_outbound_measurement_is_derived_and_catches_a_forged_external_observation():
    from tests.beni_night import offline
    before=offline.snapshot()
    assert before['external_connections_permitted']==0
    # Measurement self-test only; no real external socket is opened.
    offline.forwarded_tcp.append({'loopback':False,'success':False})  # even unconfirmed/nonblocking forwarding counts
    try:assert offline.snapshot()['external_connections_permitted']==1
    finally:offline.forwarded_tcp.pop()
    assert offline.snapshot()==before
