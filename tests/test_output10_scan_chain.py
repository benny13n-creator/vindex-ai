"""Acceptance oracle negatives only; this is not a real-service execution."""
import copy,json
from pathlib import Path
import pytest
from scripts.output10_lab import service_contract as c

def valid():
    identity={'execution_sha':'a'*40,'tree':'b'*40}
    p={'status':'PASS','source':identity,'steps':{k:'PASS' for k in c.STEPS},
       'archive_scope':'COMPLETE_CASE_VERIFIED','invoice_id':'one','invoice_number':'1',
       'external_browser_requests':0,'unexpected_outbound':0,
       'gmail_client':'PRODUCTION_TRANSPORT_WITH_LOCAL_GOOGLE_HTTP_DOUBLE','gmail_replay_after_api_restart':True,
       'real_google_requests':0,'google_mock_counts':{'creates':1,'reads':1,'sends':0},
       'ordinary_id':'two','ordinary_number':'2','recurring_id':'three','recurring_number':'3'}
    o={'invoices':1,'linked_entries':2,'id':'one','number':'1','gross':'2400.90','status':'izdata',
       'gmail_attempts':1,'gmail_created':1,'gmail_verified':1,
       'ordinary':{'count':1,'id':'two','number':'2','gross':'2400.90','status':'nacrt'},
       'ordinary_links':2,'ordinary_audits':1,'broken_billing_links':0,
       'recurring':{'count':1,'id':'three','number':'3','gross':'0.16','status':'nacrt'},
       'recurring_date':'2030-02-28','recurring_audits':1}
    return p,o,identity

def test_preseeded_four_outputs_do_not_qualify_fresh_scan_chain():
    p,o,i=valid()
    with pytest.raises(ValueError,match='INGRESS_REQUIRED'):c.verdict(p,o,i)

def ingress_fixture(p,o):
    """Synthetic predicate input only, never a DB/browser/worker fixture."""
    root=Path(__file__).resolve().parents[1]
    spec=json.loads((root/'tests/fixtures/output10/scan_service_expected.json').read_text(encoding='utf-8'))
    e=json.loads((root/'tests/fixtures/output10/expected.json').read_text(encoding='utf-8'))
    before={k:[] for k in ('intake_jobs','intake_documents','a_drafts')}
    owner=e['owner_x'];p.update(owner=owner);p['steps']['scan_to_saved_draft']='PASS'
    inputs=[{**x,'job':'job-'+str(n),'document':'doc-'+str(n)} for n,x in enumerate(spec['inputs'])]
    p['ingress']={'before':copy.deepcopy(before),'inputs':inputs,'duplicate_same_job':True,'invalid_no_job':True,'foreign_denied':True,
      'draft_id':'new-draft','revision':2,'model':spec['model']}
    o.update(ingress_before=before,
      intake_jobs=[{'id':x['job'],'owner':owner,'matter':e['matter_a'],'hash':x['sha256'],'status':'completed','linked':True} for x in inputs],
      intake_documents=[{'id':x['document'],'job':x['job'],'owner':owner,'matter':e['matter_a']} for x in inputs],
      case_fields=spec['fields'],field_decisions=[{'id':'decision','job':'job-0','matter':e['matter_a'],'actor':owner}],
      a_drafts=[{'id':'new-draft','revision':2,'text':e['text_revision_2'],'source_snapshot':{'documents':['doc-0','doc-1']}}],
      ingress_witness=[{'kind':'WORKER_START'},{'kind':'LOCAL_REPLY_MODEL'},
        {'kind':'REAL_EXTRACT','source_sha256':inputs[0]['sha256'],'ocr_used':True,'characters':200,'pages':2}])

def test_fresh_chain_correlates_independent_inputs_db_and_browser():
    p,o,i=valid();ingress_fixture(p,o)
    assert c.verdict(p,o,i)['ingress']['status']=='PASS_REAL_INGRESS_DECLARED_DOUBLES'

@pytest.mark.parametrize('fault',['preseed','hash','missing_job','extra_job','wrong_matter','wrong_owner','no_ocr','no_worker',
 'two_models','missing_source','different_draft','wrong_revision','fields','duplicate_input','negative_not_run','foreign_not_run','missing_step'])
def test_bad_or_missing_link_never_qualifies(fault):
    p,o,i=valid();ingress_fixture(p,o)
    if fault=='preseed':o['ingress_before']['intake_jobs']=[{'id':'precreated'}]
    elif fault=='hash':p['ingress']['inputs'][0]['sha256']='0'*64
    elif fault=='missing_job':o['intake_jobs'].pop()
    elif fault=='extra_job':o['intake_jobs'].append(copy.deepcopy(o['intake_jobs'][0]))
    elif fault=='wrong_matter':o['intake_documents'][0]['matter']='foreign'
    elif fault=='wrong_owner':o['intake_jobs'][0]['owner']='foreign'
    elif fault=='no_ocr':o['ingress_witness'][-1]['ocr_used']=False
    elif fault=='no_worker':o['ingress_witness']=o['ingress_witness'][1:]
    elif fault=='two_models':o['ingress_witness'].append({'kind':'LOCAL_REPLY_MODEL'})
    elif fault=='missing_source':o['a_drafts'][0]['source_snapshot']={}
    elif fault=='different_draft':o['a_drafts'][0]['id']='different'
    elif fault=='wrong_revision':o['a_drafts'][0]['revision']=3
    elif fault=='fields':o['case_fields']={**o['case_fields'],'vrednost_spora':'20000.00'}
    elif fault=='duplicate_input':p['ingress']['inputs'][1]['job']=p['ingress']['inputs'][0]['job']
    elif fault=='negative_not_run':p['ingress']['invalid_no_job']=False
    elif fault=='foreign_not_run':p['ingress']['foreign_denied']=False
    elif fault=='missing_step':p['steps']['scan_to_saved_draft']='NOT_RUN'
    with pytest.raises(ValueError):c.verdict(p,o,i)

@pytest.mark.parametrize('fault',[None,'same_cluster','missing_acceptance','skipped_ingress','wrong_tree','not_clean','left_volume','wrong_order'])
def test_pair_requires_two_executed_receipts_with_fresh_clusters_and_cleanup(tmp_path,fault):
    import hashlib
    from scripts.output10_lab.service_ingress_contract import pair
    identity={'execution_sha':'a'*40,'tree':'b'*40}
    for n in (1,2):
        values={f'acceptance-c{n}.json':{'source':identity,'status':'PASS_REAL_SERVICES_DECLARED_SCOPE','ingress':{'status':'PASS_REAL_INGRESS_DECLARED_DOUBLES'}},
          f'postgres-c{n}.json':{'version':'17.6','system_identifier':str(100+n)},
          f'cleanup-c{n}.json':{'ok':True,'project':'synthetic-lab-c'+str(n),'remaining':{'container':[],'network':[],'volume':[]}}}
        for name,value in values.items():(tmp_path/name).write_text(json.dumps(value))
    order={'c1_cleanup_before_c2_prepare':True,'cleanup_sha256':hashlib.sha256((tmp_path/'cleanup-c1.json').read_bytes()).hexdigest()}
    (tmp_path/'cycle-order.json').write_text(json.dumps(order))
    def edit(name,key,value):
        p=tmp_path/name;d=json.loads(p.read_text());d[key]=value;p.write_text(json.dumps(d))
    if fault=='same_cluster':edit('postgres-c2.json','system_identifier','101')
    elif fault=='missing_acceptance':(tmp_path/'acceptance-c2.json').unlink()
    elif fault=='skipped_ingress':edit('acceptance-c2.json','ingress',{'status':'SKIPPED'})
    elif fault=='wrong_tree':edit('acceptance-c2.json','source',{'execution_sha':'a'*40,'tree':'c'*40})
    elif fault=='not_clean':edit('cleanup-c2.json','ok',False)
    elif fault=='left_volume':edit('cleanup-c2.json','remaining',{'container':[],'network':[],'volume':['owned-leftover']})
    elif fault=='wrong_order':edit('cycle-order.json','c1_cleanup_before_c2_prepare',False)
    if fault:
        with pytest.raises((ValueError,FileNotFoundError)):pair(tmp_path,identity)
    else:assert pair(tmp_path,identity)['status']=='PASS_TWO_FRESH_CYCLE_RECEIPTS'

def test_ingress_envelope_does_not_admit_sending_or_arbitrary_writes():
    from scripts.output10_lab.service_app import allowed
    for path in ('/billing/faktura/00000000-0010-4000-8000-000000000001/email','/api/gmail/send','/api/agents/run-parallel'):
        assert allowed('POST',path) is False
    assert allowed('POST','/api/agents/run')
    assert allowed('POST','/api/smart-intake/documents')

@pytest.mark.parametrize('fault',[None,'missing','duplicate','not_uuid','language'])
def test_receipt_replay_preserves_original_identity_without_chromium_file_body(fault):
    from scripts.output10_lab.service_ingress import receipt_fields
    key='00000000-0010-4000-8000-000000000101'
    items=[('receipt_ids',key),('ocr_language','eng'),('check_original_duplicates','true')]
    if fault=='missing':items=items[1:]
    elif fault=='duplicate':items.append(('receipt_ids',key))
    elif fault=='not_uuid':items[0]=('receipt_ids','not-a-uuid')
    elif fault=='language':items[1]=('ocr_language','unconfirmed')
    body=b''
    for name,value in items:
        body+=('--boundary\r\nContent-Disposition: form-data; name="'+name+'"\r\n\r\n'+value+'\r\n').encode()
    body+=b'--boundary--\r\n'
    if fault:
        with pytest.raises(AssertionError):receipt_fields(body,'multipart/form-data; boundary=boundary')
    else:
        assert receipt_fields(body,'multipart/form-data; boundary=boundary')==dict(items)
