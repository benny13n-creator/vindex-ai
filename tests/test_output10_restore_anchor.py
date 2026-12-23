"""Pure guard probes; real pg_dump/restore is a separate owned native run."""
import json
from pathlib import Path
import pytest
from scripts.output10_lab.restore_anchor import proposal

def values():
    d=json.loads((Path(__file__).parent/'fixtures/output10/restore_index_expected.json').read_text())
    return {'definition':d['canonical_definition'],'comment':d['original_comment']},{'definition':d['restored_cast_variant'],'comment':d['original_comment']}

def test_exact_known_cast_rewrite_restores_canonical_statement_not_new_marker():
    original,current=values();ddl,needed=proposal(original,current,'restore_'+'a'*32)
    assert needed and 'CREATE UNIQUE INDEX audit_output10_gmail_draft_once' in ddl
    assert 'COMMENT' not in ddl
    assert proposal(original,original,'restore_'+'a'*32)[1] is False

@pytest.mark.parametrize('fault',['target','original','comment','predicate','key','arbitrary_known_hash'])
def test_unknown_target_source_or_index_refused(fault):
    original,current=values();target='restore_'+'a'*32
    if fault=='target':target='postgres'
    elif fault=='original':original['comment']='modified'
    elif fault=='comment':current['comment']='modified'
    elif fault=='predicate':current['definition']=current['definition'].replace('matter_gmail_draft','different')
    elif fault=='key':current['definition']=current['definition'].replace('(user_id, action, resource_id)','(user_id, resource_id)')
    elif fault=='arbitrary_known_hash':current['definition']='CREATE UNIQUE INDEX arbitrary ON public.audit_immutable(user_id)'
    with pytest.raises(ValueError):proposal(original,current,target)
