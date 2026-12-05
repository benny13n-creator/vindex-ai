"""Real scoped Storage, separate office AES keys and actual local OCR."""
import base64
from datetime import datetime,timedelta,timezone
import hashlib
import io
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import httpx
from PIL import Image,ImageDraw,ImageFont
from scripts.beni_office_lab.content_proxy import witness
from scripts.beni_office_lab.ipc import readline
from scripts.beni_office_lab.pg_rpc import PgRpc
from scripts.beni_office_lab.resource_service import jwt_key
from shared.office_mandates import OfficeMandates
from shared.office_instance import OfficeInstance
from shared.office_queue import OfficeQueue


def original(label,key):
    image=Image.new('RGB',(1600,450),'white');draw=ImageDraw.Draw(image)
    font=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',48)
    excerpt='P 1234/2026'
    marker='314159' if label=='A' else '271828'
    draw.multiline_text((70,55),'SINTETICKI TEST '+label+' '+marker+'\n'+excerpt+'\nRok nije potvrdjen. Dokument nije poslat.',font=font,fill='black',spacing=30)
    memory=io.BytesIO();image.save(memory,format='PNG');plain=memory.getvalue()
    nonce=secrets.token_bytes(12);encrypted=base64.urlsafe_b64encode(nonce+AESGCM(key).encrypt(nonce,plain,None))
    return plain,encrypted,excerpt


def setup_source(c,row,label,key,origin,admin_key,extra_destinations=None,expiry_seconds=1800):
    actor=row.get('member_id',row['actor_id']);jid=str(uuid4())
    plain,encrypted,excerpt=original(label,key)
    path='beni-office/'+row['instance_id']+'/'+str(uuid4())
    c.execute("INSERT INTO intake_jobs(id,content_sha256,storage_path,uploaded_by,kancelarija_id,predmet_id,original_filename,mime_type) VALUES(%s,%s,%s,%s,%s,%s,%s,'image/png')",
        (jid,hashlib.sha256(plain).hexdigest(),path,actor,row['office_id'],row['matter_id'],'SYNTHETIC-'+label+'.png'))
    client=PgRpc(row['control']['database'])
    client.rpc('beni_office_resource',{'action':'register','a':{'id':jid,'actor_id':actor,'matter_id':row['matter_id'],'classification':'SYNTHETIC'}}).execute()
    operations=['source_metadata','source_bytes','decrypt','ocr','result_read']
    targets={op:origin for op in operations};targets.update(decrypt='local:aes256gcm',ocr='local:tesseract');targets.update(extra_destinations or {})
    operations=list(targets)
    mandate=OfficeMandates(client).issue(id=str(uuid4()),actor_id=actor,matter_id=row['matter_id'],source_id=jid,purpose='document_preparation',classification='SYNTHETIC',policy={
        'operations':operations,'destinations':targets,'expires_at':(datetime.now(timezone.utc)+timedelta(seconds=expiry_seconds)).isoformat()})
    r=httpx.post('http://api-gw:8000/storage/v1/object/intake-dokumenti/'+path,
        headers={'apikey':admin_key,'Authorization':'Bearer '+admin_key,'Content-Type':'application/octet-stream'},content=encrypted,timeout=15)
    assert r.status_code in (200,201),'PAYLOAD_FIXTURE_UPLOAD_FAILED'
    OfficeQueue(OfficeInstance.bind(client,row['instance_id'],row['office_id'],'control')).admit(jid,mandate['id'],1,actor)
    return jid,mandate,excerpt,len(encrypted)


def qualify(c,db,rows,anon,secret,admin_key):
    keys={label:secrets.token_bytes(32) for label in rows}
    assert len(set(keys.values()))==len(rows)
    children=[];proof={}
    def message(p,timeout):
        value=json.loads(readline(p,timeout))
        if value.get('outcome')=='ERROR':
            print('S02_PROBE_FAILURE '+json.dumps(value),flush=True)
            raise RuntimeError('PAYLOAD_PROCESS_ERROR')
        return value
    try:
        with TemporaryDirectory(prefix='s02-payload-',dir='/tmp') as temp,witness() as (origin,snapshot,_):
            for label,phase in [('A','pre_download'),('A','pre_ocr'),('A','positive'),('B','positive'),('A','wrong_key')]:
                row=rows[label];jid,mandate,excerpt,wire_bytes=setup_source(c,row,label,keys[label],origin,admin_key)
                field_key=keys[label] if phase!='wrong_key' else secrets.token_bytes(32)
                cfg={'url':origin,'anon':anon,'token':jwt_key(secret,row['worker']['role']),
                    'instance_id':row['instance_id'],'office_id':row['office_id'],
                    'field_key':base64.urlsafe_b64encode(field_key).decode(),'barrier':phase,'expected_excerpt':excerpt}
                path=Path(temp)/(str(uuid4())+'.json');path.write_text(json.dumps(cfg));path.chmod(0o600)
                env={k:os.environ[k] for k in ('PATH','PYTHONPATH','PYTHONUNBUFFERED','TIKTOKEN_CACHE_DIR') if k in os.environ}
                p=subprocess.Popen([sys.executable,'-u','-m','scripts.beni_office_lab.payload_probe',str(path)],env=env,
                    stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
                children.append(p);assert message(p,60)=={'ready':True},'PAYLOAD_PROCESS_START'
                before=snapshot();p.stdin.write('{"tick":true}\n');p.stdin.flush()
                if phase in ('pre_download','pre_ocr'):
                    barrier=message(p,45);assert barrier=={'barrier':phase},'PAYLOAD_BARRIER_NOT_REACHED'
                    # This real committed control RPC completes BEFORE release.
                    revoked=OfficeMandates(PgRpc(row['control']['database'])).revoke(mandate['id'],1)
                    assert revoked['active'] is False and revoked['revision']==2
                    p.stdin.write('{"continue":true}\n');p.stdin.flush()
                result=message(p,60);p.wait(timeout=15)
                assert p.returncode==0 and result['outcome']=='STAGE_OBSERVED','PAYLOAD_STAGE_FAILED'
                after=snapshot();delta={k:after[k]-before[k] for k in before};seen=result['seen']
                if phase=='pre_download':
                    assert delta['object_reads']==0 and delta['content_bytes']==0 and seen['decrypted']==0 and seen['ocr_started']==0
                elif phase=='pre_ocr':
                    assert delta['object_reads']==1 and delta['content_bytes']==wire_bytes and seen['decrypted']==1 and seen['ocr_started']==0
                elif phase=='wrong_key':
                    assert delta['object_reads']==1 and seen['decrypted']==0 and seen['ocr_started']==0
                else:
                    assert delta['object_reads']==1 and delta['content_bytes']==wire_bytes and seen['decrypted']==1 and seen['ocr_completed']==1 and seen['expected_excerpt'] is True
                state=c.execute('SELECT status,attempts FROM intake_jobs WHERE id=%s',(jid,)).fetchone()
                assert state==('failed',1),'CONTROLLED_STAGE_STOP_NOT_VISIBLE'
                assert c.execute('SELECT count(*) FROM intake_documents WHERE intake_job_id=%s',(jid,)).fetchone()[0]==0
                proof[label+'/'+phase]={'storage':delta,'stages':seen,'state_after_controlled_stop':state[0],'model_requests':0}
    finally:
        for p in children:
            if p.poll() is None:p.terminate()
            p.wait(timeout=15)
    return {'criterion':'S02-08','outcome':'PASS','instances':proof,'distinct_office_keys':True,
        'path':'actual IntakeWorker._tick/_process; real Storage, AES256GCM, Tesseract',
        'positive_control':'expected synthetic excerpt from actual image OCR; controlled stop before model',
        'business_result':'NOT_CLAIMED_BEFORE_09','cloud_configuration':'NOT_VERIFIED','cleanup':True}
