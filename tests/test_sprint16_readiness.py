import copy,uuid,pytest
from shared.beni import derive,SourceUnavailable

def source(state='WAITING_INPUT'):
    p={'id':str(uuid.uuid4()),'user_id':'uid-A','predmet_id':str(uuid.uuid4()),'quality_detail':{'preparation':{'rev':1,'state':state,'request':{},'questions':[{'field':'poruka_klijenta'}],'answers':[],'result_id':None}}}
    p['quality_detail']['preparation']['request']={'predmet_id':p['predmet_id'],'namena':'odgovor_klijentu'}
    return p

def test_missing_input_failure_and_model_completion_are_distinct():
    p=source();i=derive(p);assert len(i)==1 and i[0]['state']=='WAITING_INPUT' and not i[0]['legal_approval']
    m=p['quality_detail']['preparation'];m.update(state='ERROR');assert derive(p)[-1]['state']=='FAILED'
    m.update(state='READY_FOR_REVIEW',result_id=str(uuid.uuid4()),questions=[])
    assert derive(p)[0]['state']=='FAILED'

def test_current_saved_revision_stale_and_independent_unknown_delivery():
    p=source('READY_FOR_REVIEW');m=p['quality_detail']['preparation'];m.update(questions=[],result_id=str(uuid.uuid4()),rev=3)
    m['request']['namena']='pregled_sudskog_poziva'
    d={'id':m['result_id'],'predmet_id':p['predmet_id'],'rev':3,'status':'pending','court_notice':{'source_sha256':'source-1','dostava':{'izvor':None},'rok':{'krajnji_datum':None}}}
    before=copy.deepcopy(d);items=derive(p,d,'CURRENT')
    assert [(i['kind'],i['state']) for i in items]==[('review','READY_FOR_REVIEW'),('delivery','WAITING_INPUT')]
    assert items[0]['source']['result_revision']==3 and items[0]['action']['revision']==3
    assert derive(p,d,'UNKNOWN')[0]['state']=='STALE'
    assert d==before and d['court_notice']['rok']['krajnji_datum'] is None

def test_accepted_supplement_resolves_question_not_review():
    p=source('PROCESSING');m=p['quality_detail']['preparation'];m.update(questions=[],answers=[{'field':'poruka_klijenta'}],rev=2)
    items=derive(p);assert [(i['kind'],i['state'],i['active']) for i in items]==[('clarification','RESOLVED',False),('review','PROCESSING',True)]

def test_incomplete_or_wrong_matter_is_not_a_card():
    p=source();p['quality_detail']['preparation']['request']['predmet_id']=str(uuid.uuid4())
    with pytest.raises(SourceUnavailable):derive(p)
