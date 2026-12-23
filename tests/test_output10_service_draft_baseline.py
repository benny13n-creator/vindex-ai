"""Synthetic trace of the real browser's saved-draft assertion, not E2E.

Evaluate the actual guard from service_browser.py so a pre-ingress baseline
cannot make the newly produced A draft look like a replay mutation.
"""
import ast,copy
from pathlib import Path
import pytest

PATH=Path(__file__).resolve().parents[1]/'scripts/output10_lab/service_browser.py'

def guard():
    module=ast.parse(PATH.read_text(encoding='utf-8'))
    candidates=[n for n in ast.walk(module) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name)
      and n.func.id=='require' and len(n.args)>1 and isinstance(n.args[1],ast.Constant)
      and n.args[1].value=='OUTPUT10_SAVED_DRAFT_CHANGED']
    assert len(candidates)==1
    return candidates[0]

def evaluate(change=None):
    b={'id':'B','text':'B unchanged','revision':1}
    a={'id':'NEW-A-FROM-INGRESS','text':'saved A revision2','revision':2}
    before={'drafts':[b]};prepared={'drafts':[b,a]};after=copy.deepcopy(prepared)
    if change=='a_text':after['drafts'][1]['text']='unexpected'
    elif change=='a_id':after['drafts'][1]['id']='other'
    elif change=='a_revision':after['drafts'][1]['revision']=3
    elif change=='b_text':after['drafts'][0]['text']='unexpected'
    elif change=='missing_a':after['drafts'].pop()
    code=compile(ast.Expression(guard().args[0]),str(PATH),'eval')
    return eval(code,{'__builtins__':{}},{'before':before,'draft_baseline':prepared,'after':after})

def test_newly_produced_draft_is_not_a_replay_mutation():
    assert evaluate() is True

@pytest.mark.parametrize('change',['a_text','a_id','a_revision','b_text','missing_a'])
def test_actual_guard_still_rejects_real_mutation(change):
    assert evaluate(change) is False

def test_baseline_snapshot_is_after_ingress_and_before_word():
    tree=ast.parse(PATH.read_text(encoding='utf-8'))
    ingress=next(n.lineno for n in ast.walk(tree) if isinstance(n,ast.Assign)
      and any(isinstance(x,ast.Subscript) and isinstance(x.value,ast.Name) and x.value.id=='proof'
              and isinstance(x.slice,ast.Constant) and x.slice.value=='ingress' for x in n.targets))
    baseline=[n for n in ast.walk(tree) if isinstance(n,ast.Assign)
      and any(isinstance(x,ast.Name) and x.id=='draft_baseline' for x in n.targets)]
    assert len(baseline)==1
    snapshot=baseline[0]
    word=next(n.lineno for n in ast.walk(tree) if isinstance(n,ast.Assign)
      and isinstance(n.value,ast.Constant) and n.value.value=='WORD_CONTEXT')
    assert ingress<snapshot.lineno<word<guard().lineno
    assert any(isinstance(n,ast.Await) and isinstance(n.value,ast.Call) and isinstance(n.value.func,ast.Name)
               and n.value.func.id=='control' and n.value.args[0].value=='snapshot' for n in ast.walk(snapshot))
