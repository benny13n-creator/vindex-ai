"""S02-08 actual IntakeWorker to Storage/AES/Tesseract, stopped before model.

Barriers are test-only wrappers around the real handler methods. No Auth,
repository, Storage, decryption or OCR implementation is replaced.
"""
import asyncio
import json
import os
from pathlib import Path
import sys

config=json.loads(Path(sys.argv[1]).read_text())
os.environ.update(SUPABASE_URL=config['url'],SUPABASE_ANON_KEY=config['anon'],
    VINDEX_BENI_OFFICE_ENABLED='1',VINDEX_BENI_OFFICE_KIND='worker',
    VINDEX_BENI_OFFICE_TOKEN=config['token'],VINDEX_BENI_OFFICE_INSTANCE_ID=config['instance_id'],
    VINDEX_BENI_OFFICE_ID=config['office_id'],FIELD_ENCRYPTION_KEY=config['field_key'],
    FOUNDER_EMAILS='no-founder@example.invalid',PYTHON_DOTENV_DISABLED='1')
from shared.office_instance import runtime_instance
from shared.intake_worker import IntakeWorker
from security.crypto import validate_field_encryption_key


class QualificationStop(Exception):pass


def barrier(name):
    print(json.dumps({'barrier':name}),flush=True)
    assert json.loads(sys.stdin.readline())=={'continue':True}


async def main():
    validate_field_encryption_key();runtime_instance()
    worker=IntakeWorker();download=worker._download_and_decrypt;extract=worker._extract_text
    seen={'decrypted':0,'ocr_started':0,'ocr_completed':0,'expected_excerpt':False}
    async def guarded_download(path):
        if config['barrier']=='pre_download':barrier('pre_download')
        data=await download(path);seen['decrypted']+=1
        if config['barrier']=='pre_ocr':barrier('pre_ocr')
        return data
    def observed_extract(path):
        # The original method performs the fresh gate BEFORE extract() calls
        # Tesseract. Count actual engine invocation, not entry to this wrapper.
        from shared.office_execution import current_source
        current_source().check('ocr','local:tesseract')
        seen['ocr_started']+=1
        result=extract(path)
        assert result[2] is True,'ACTUAL_OCR_NOT_USED'
        text=' '.join(result[0].split())
        assert config['expected_excerpt'] in text,'OCR_EXCERPT_MISMATCH'
        seen['ocr_completed']+=1;seen['expected_excerpt']=True
        return result
    async def before_model(text):raise QualificationStop()
    worker._download_and_decrypt=guarded_download
    worker._extract_text=observed_extract
    worker._classify=before_model
    print('{"ready":true}',flush=True)
    assert json.loads(sys.stdin.readline())=={'tick':True}
    worked=await worker._tick()
    assert worked is True
    print(json.dumps({'outcome':'STAGE_OBSERVED','seen':seen,'job_failed':worker.jobs_failed,
        'model_requests':0,'business_result':'NOT_CLAIMED_BEFORE_09'}),flush=True)


if __name__=='__main__':
    try:asyncio.run(main())
    except Exception as exc:
        import traceback
        print(json.dumps({'outcome':'ERROR','type':type(exc).__name__,
            'frames':[{'file':Path(f.filename).name,'line':f.lineno} for f in traceback.extract_tb(exc.__traceback__) if 'beni_office_lab' in f.filename]}),flush=True)
        raise SystemExit(1)
