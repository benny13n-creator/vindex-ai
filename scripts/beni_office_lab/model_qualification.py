"""S02-09 actual existing handler, local model, fenced DB results and logs."""
import base64
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4
from scripts.beni_office_lab.content_proxy import witness
from scripts.beni_office_lab.model_witness import model_witness
from scripts.beni_office_lab.payload_qualification import setup_source
from scripts.beni_office_lab.ipc import readline
from scripts.beni_office_lab.resource_service import jwt_key


def qualify(c,db,rows,anon,secret,admin_key):
    keys={label:secrets.token_bytes(32) for label in rows};proof={};children=[]
    try:
        with TemporaryDirectory(prefix='s02-model-',dir='/tmp') as temp,witness() as (origin,snapshot,_),model_witness() as (target,received,settings),model_witness() as (wrong_target,wrong_received,_):
            for label,mode in [('A','positive'),('B','positive'),('A','wrong_target'),('A','default_target'),('A','invalid'),('A','redirect'),('A','rejected')]:
                row=rows[label];settings['mode']=mode if mode in ('invalid','redirect','rejected') else 'normal'
                settings['redirect_target']=wrong_target+'/chat/completions'
                jid,mandate,excerpt,wire_bytes=setup_source(c,row,label,keys[label],origin,admin_key,{'model':target,'result_write':origin})
                actual=wrong_target if mode=='wrong_target' else (None if mode=='default_target' else target)
                cfg={'url':origin,'anon':anon,'token':jwt_key(secret,row['worker']['role']),
                    'instance_id':row['instance_id'],'office_id':row['office_id'],
                    'field_key':base64.urlsafe_b64encode(keys[label]).decode(),'barrier':'positive','expected_excerpt':excerpt,
                    'complete':True,'model_base':actual,'boundary_probes':mode=='positive'}
                path=Path(temp)/(str(uuid4())+'.json');path.write_text(json.dumps(cfg));path.chmod(0o600)
                env={k:os.environ[k] for k in ('PATH','PYTHONPATH','PYTHONUNBUFFERED','TIKTOKEN_CACHE_DIR') if k in os.environ}
                log=open(Path(temp)/(str(uuid4())+'.log'),'w+')
                p=subprocess.Popen([sys.executable,'-u','-m','scripts.beni_office_lab.payload_probe',str(path)],env=env,
                    stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=log,text=True)
                children.append((p,log));assert json.loads(readline(p,60))=={'ready':True}
                before=len(received);foreign_before=len(wrong_received)
                p.stdin.write('{"tick":true}\n');p.stdin.flush()
                result=json.loads(readline(p,90));p.wait(timeout=15)
                if result.get('outcome')=='ERROR':print('S02_PROBE_FAILURE '+json.dumps(result),flush=True)
                assert p.returncode==0 and result['outcome']=='STAGE_OBSERVED','MODEL_PROCESS_FAILED'
                own=received[before:];foreign=wrong_received[foreign_before:]
                assert not foreign,'UNAPPROVED_MODEL_RECEIVED_CONTENT'
                log.flush();log.seek(0);log_text=log.read()
                # Positive safe logs are required; an empty log is not a
                # privacy oracle. No body, output sentinel or source title.
                assert 'OFFICE_' in log_text or '[RESP_FW' in log_text,'MODEL_LOG_OBSERVER_EMPTY'
                assert not any(marker in log_text for marker in ['SINTETICKI TEST','SYNTHETIC-'+label+'.png','LEAK_SENTINEL_PRIVATE_MODEL_OUTPUT','P 1234/2026','314159','271828'])
                state=c.execute('SELECT status,attempts FROM intake_jobs WHERE id=%s',(jid,)).fetchone()
                counts={table:c.execute('SELECT count(*) FROM '+table+' WHERE intake_job_id=%s',(jid,)).fetchone()[0]
                    for table in ('intake_documents','intake_review_queue','intake_processing_outcomes')}
                if mode=='positive':
                    assert result['jobs_processed']==1 and result['job_failed']==0,'MODEL_POSITIVE_NOT_COMPLETED'
                    assert all(result['seen'].get(k) is True for k in ('embedding_boundary_denied','vector_upsert_boundary_denied','vector_query_boundary_denied'))
                    # The frozen short image excerpt must retain the existing
                    # short-OCR warning as well as uncertain classification.
                    # These are two distinct reviews, not duplicate results.
                    reasons=[r[0] for r in c.execute('SELECT reason FROM intake_review_queue WHERE intake_job_id=%s ORDER BY reason',(jid,)).fetchall()]
                    print('S02_PHASE_RESULT '+json.dumps({'criterion':'S02-09_RESULT_READBACK','state':state[0],'counts':counts,'review_reasons':reasons}),flush=True)
                    assert state==('awaiting_review',0) and counts=={'intake_documents':1,'intake_review_queue':2,'intake_processing_outcomes':1}
                    assert reasons==['classification_uncertain','ocr_failed']
                    assert len(own)==2,'MODEL_REQUEST_COUNT'
                    for request in own:
                        text=request['body']['messages'][1]['content']
                        # Explicit distinct numeric source markers avoid the
                        # Latin/Cyrillic visual homographs in A/B OCR. This
                        # asserts the source boundary, not OCR transliteration.
                        marker='314159' if label=='A' else '271828'
                        other='271828' if label=='A' else '314159'
                        assert marker in text and other not in text
                    values=c.execute('SELECT value FROM extracted_entities e JOIN intake_documents d ON d.id=e.document_id WHERE d.intake_job_id=%s AND entity_type=\'case_number\'',(jid,)).fetchall()
                    assert values and '1234/2026' in values[0][0]
                else:
                    assert state==('failed',1) and all(v==0 for v in counts.values())
                    assert len(own)==(1 if mode in ('invalid','redirect','rejected') else 0),'DENIED_MODEL_REQUEST_COUNT'
                proof[label+'/'+mode]={'model_requests':len(own),'unapproved_requests':len(foreign),
                    'state':state[0],'counts':counts,'log_content_matches':0,'safe_log_observed':True,
                    'embedding_vector_boundary':{k:v for k,v in result['seen'].items() if 'boundary' in k}}
    finally:
        for p,log in children:
            if p.poll() is None:p.terminate()
            p.wait(timeout=15);log.close()
    return {'criterion':'S02-09','outcome':'PASS','instances':proof,'model':'local measurable OpenAI protocol double; not legal/model quality',
        'embedding_vector':'NOT_CALLED by pre-review intake; no finalize/index activation',
        'network':'existing Docker internal network; only loopback model destinations allowed',
        'cloud_configuration':'NOT_VERIFIED','cleanup':True}
