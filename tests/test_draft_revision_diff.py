"""Stored revision integrity, not model quality or production Auth."""
import hashlib
import pytest
from shared.draft_revisions import compare

def revision(n,text):return {'rev':n,'sha256':hashlib.sha256(text.encode()).hexdigest(),'tekst':text}

def test_real_diff_keeps_both_original_texts():
    a=revision(1,'Iznos je 18.000 dinara.\nAdvokatska napomena ostaje.');b=revision(2,'Iznos je 20.000 dinara.\nAdvokatska napomena ostaje.')
    result=compare([a,b],1,2)
    assert result['base']==a and result['target']==b
    assert '-Iznos je 18.000 dinara.' in result['diff'] and '+Iznos je 20.000 dinara.' in result['diff']
    assert ' Advokatska napomena ostaje.' in result['diff']
    assert result['approved'] is False and result['sent'] is False

@pytest.mark.parametrize('damage',['missing','changed','duplicate','invalid_rev','oversize'])
def test_unknown_history_fails_closed(damage):
    rows=[revision(1,'Sacuvani tekst'),revision(2,'Nova verzija')]
    if damage=='missing':rows.pop()
    if damage=='changed':rows[0]['tekst']='Promenjen tekst bez novog otiska'
    if damage=='duplicate':rows.append(revision(1,'Drugi tekst iste revizije'))
    if damage=='invalid_rev':rows[0]['rev']=True
    if damage=='oversize':rows[0]=revision(1,'x'*100001)
    with pytest.raises(ValueError):compare(rows,1,2)

def test_same_revision_returns_empty_diff():
    a=revision(1,'Isti tekst');r=compare([a],1,1)
    assert r['diff']=='' and r['base']==r['target']


@pytest.mark.parametrize('scope',['null','true','[1]','["00000000-0000-4000-8000-000000000701","bad"]',
    '["00000000-0000-4000-8000-000000000701"]'*2])
def test_unconfirmed_revision_scope_fails_closed(monkeypatch,scope):
    from shared.draft_revisions import available
    monkeypatch.setenv('VINDEX_BENI_DRAFT_REVISIONS_ENABLED','1')
    monkeypatch.setenv('VINDEX_BENI_DRAFT_REVISIONS_MATTERS',scope)
    assert available('00000000-0000-4000-8000-000000000701') is False


def test_revision_scope_cannot_override_off_or_expand_to_oversized_list(monkeypatch):
    import json
    from shared.draft_revisions import available
    pid='00000000-0000-4000-8000-000000000701'
    monkeypatch.setenv('VINDEX_BENI_DRAFT_REVISIONS_MATTERS',json.dumps([pid]))
    for flag in ('0','false','true',''):
        monkeypatch.setenv('VINDEX_BENI_DRAFT_REVISIONS_ENABLED',flag)
        assert available(pid) is False
    monkeypatch.setenv('VINDEX_BENI_DRAFT_REVISIONS_ENABLED','1')
    assert available(pid) is True
    monkeypatch.setenv('VINDEX_BENI_DRAFT_REVISIONS_MATTERS',json.dumps([pid]*51))
    assert available(pid) is False
