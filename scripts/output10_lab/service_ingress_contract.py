"""Fail-closed correlation of independent ingress manifest, PG and browser.
Pure validation; cannot seed a result, query DB or dispatch an external action.
"""
import hashlib,json,re
from pathlib import Path
from scripts.output10_lab.source import ROOT

def validate(proof,observer):
    def need(ok,code):
        if not ok:raise ValueError('OUTPUT10_INGRESS_'+code)
    p=proof.get('ingress');need(isinstance(p,dict),'REQUIRED')
    spec=json.loads((ROOT/'tests/fixtures/output10/scan_service_expected.json').read_text(encoding='utf-8'))
    expected=json.loads((ROOT/'tests/fixtures/output10/expected.json').read_text(encoding='utf-8'))
    before=observer.get('ingress_before',{})
    need(all(before.get(k)==[] for k in ('intake_jobs','intake_documents','a_drafts')),'PRESEEDED')
    need(all(p.get('before',{}).get(k)==before[k] for k in ('intake_jobs','intake_documents','a_drafts')),'BEFORE_MISMATCH')
    inputs=p.get('inputs',[]);need(len(inputs)==len(spec['inputs'])==2,'INPUT_COUNT')
    need([x.get('key') for x in inputs]==[x['key'] for x in spec['inputs']],'INPUT_ORDER')
    need(len({x.get('job') for x in inputs})==len({x.get('document') for x in inputs})==2,'DUPLICATED_IDENTITIES')
    jobs=observer.get('intake_jobs',[]);docs=observer.get('intake_documents',[])
    need(len(jobs)==len(docs)==2,'DURABLE_COUNT')
    owner=proof.get('owner');matter=expected['matter_a']
    for frozen in spec['inputs']:
        item=next((x for x in inputs if x.get('key')==frozen['key']),{})
        need(all(item.get(k)==frozen[k] for k in ('path','sha256','bytes','display_name')),'FROZEN_INPUT_CHANGED')
        raw=(ROOT/frozen['path']).read_bytes()
        need(hashlib.sha256(raw).hexdigest()==frozen['sha256'] and len(raw)==frozen['bytes'],'SOURCE_CHANGED')
        job=next((x for x in jobs if x['id']==item.get('job')),{});doc=next((x for x in docs if x['id']==item.get('document')), {})
        need(job.get('owner')==owner and job.get('matter')==matter and job.get('hash')==frozen['sha256']
             and job.get('status')=='completed' and job.get('linked') is True,'JOB_NOT_COMMITTED')
        need(doc.get('job')==item.get('job') and doc.get('owner')==owner and doc.get('matter')==matter,'DOCUMENT_LINK')
    decisions=observer.get('field_decisions',[])
    need(len(decisions)==1 and decisions[0].get('job')==inputs[0]['job'] and decisions[0].get('actor')==owner
         and decisions[0].get('matter')==matter and observer.get('case_fields')==spec['fields'],'FIELDS_OR_DECISION')
    need(p.get('duplicate_same_job') is True and p.get('invalid_no_job') is True and p.get('foreign_denied') is True,'NEGATIVE_INPUT_NOT_EXECUTED')
    drafts=observer.get('a_drafts',[]);need(len(drafts)==1,'DRAFT_COUNT')
    d=drafts[0];need(d.get('id')==p.get('draft_id') and d.get('revision')==p.get('revision')==2
       and d.get('text')==expected['text_revision_2'],'DRAFT_REVISION')
    snapshot=json.dumps(d.get('source_snapshot'),sort_keys=True)
    need(all(x['document'] in snapshot for x in inputs),'DRAFT_SOURCE_LINK')
    witness=observer.get('ingress_witness',[])
    scan_hash=spec['inputs'][0]['sha256']
    need(any(x.get('kind')=='REAL_EXTRACT' and x.get('source_sha256')==scan_hash and x.get('ocr_used') is True
             and x.get('characters',0)>100 and x.get('pages',0)>=2 for x in witness),'REAL_OCR_NOT_EXECUTED')
    need(sum(x.get('kind')=='LOCAL_REPLY_MODEL' for x in witness)==1
         and any(x.get('kind')=='WORKER_START' for x in witness),'WORKER_OR_MODEL_WITNESS')
    need(p.get('model')==spec['model'],'MODEL_BOUNDARY')
    return {'status':'PASS_REAL_INGRESS_DECLARED_DOUBLES','model':spec['model'],'inputs':2,'ocr':'REAL_LOCAL'}

def pair(folder,identity):
    """Require actual receipts for BOTH fresh cycles; no status-only success."""
    folder=Path(folder);clusters=[];projects=[]
    def need(ok,code):
        if not ok:raise ValueError('OUTPUT10_PAIR_'+code)
    for index in (1,2):
        accepted=json.loads((folder/f'acceptance-c{index}.json').read_text())
        cleanup=json.loads((folder/f'cleanup-c{index}.json').read_text())
        pg=json.loads((folder/f'postgres-c{index}.json').read_text())
        need(accepted.get('source')==identity and accepted.get('status')=='PASS_REAL_SERVICES_DECLARED_SCOPE'
             and accepted.get('ingress',{}).get('status')=='PASS_REAL_INGRESS_DECLARED_DOUBLES','ACCEPTANCE_NOT_EXECUTED')
        need(cleanup.get('ok') is True and set(cleanup.get('remaining',{}))=={'container','network','volume'}
             and not any(cleanup['remaining'].values()) and cleanup.get('project','').endswith('-lab-c'+str(index)),'CLEANUP_REQUIRED')
        need(isinstance(pg.get('system_identifier'),str) and re.fullmatch('[0-9]+',pg['system_identifier'])
             and str(pg.get('version','')).split('.')[0]=='17','PG_IDENTITY_REQUIRED')
        clusters.append(pg['system_identifier']);projects.append(cleanup['project'])
    need(len(set(clusters))==len(set(projects))==2,'STATE_REUSE_REFUSED')
    order=json.loads((folder/'cycle-order.json').read_text())
    need(order.get('c1_cleanup_before_c2_prepare') is True
         and order.get('cleanup_sha256')==hashlib.sha256((folder/'cleanup-c1.json').read_bytes()).hexdigest(),'ORDER_REQUIRED')
    return {'status':'PASS_TWO_FRESH_CYCLE_RECEIPTS','clusters':clusters,'projects':projects}
