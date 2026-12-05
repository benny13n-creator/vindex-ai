"""S02-08 actual IntakeWorker to Storage/AES/Tesseract, stopped before model.

Barriers are test-only wrappers around the real handler methods. No Auth,
repository, Storage, decryption or OCR implementation is replaced.
"""
import asyncio
import base64
from scripts.beni_office_lab.isolation_observer import content_observation
import json
import os
from pathlib import Path
import sys
import logging
logging.basicConfig(level=logging.INFO)

config=json.loads(Path(sys.argv[1]).read_text())
os.environ.update(SUPABASE_URL=config['url'],SUPABASE_ANON_KEY=config['anon'],
    VINDEX_BENI_OFFICE_ENABLED='1',VINDEX_BENI_OFFICE_KIND='worker',
    VINDEX_BENI_OFFICE_TOKEN=config['token'],VINDEX_BENI_OFFICE_INSTANCE_ID=config['instance_id'],
    VINDEX_BENI_OFFICE_ID=config['office_id'],FIELD_ENCRYPTION_KEY=config['field_key'],
    FOUNDER_EMAILS='no-founder@example.invalid',PYTHON_DOTENV_DISABLED='1')
if config.get('complete'):
    os.environ['OPENAI_API_KEY']='s02-local-no-value'
    if config.get('model_base'):os.environ['OPENAI_BASE_URL']=config['model_base']
if config.get('lease_seconds'):os.environ['VINDEX_BENI_OFFICE_LEASE_SECONDS']=str(config['lease_seconds'])
if config.get('mailbox_enabled'):os.environ['VINDEX_BENI_OFFICE_MAILBOX_ENABLED']='1'
if config.get('cloud_transport'):
    from shared.office_destination import CONFIG,OPENAI_DESTINATION
    if config.get('cloud_configured'):os.environ[CONFIG]=OPENAI_DESTINATION
    else:os.environ.pop(CONFIG,None)
    from scripts.beni_office_lab.cloud_transport import install
    install(config['cloud_transport'])

from shared.office_instance import runtime_instance
from shared.intake_worker import IntakeWorker
from security.crypto import validate_field_encryption_key


class QualificationStop(Exception):pass


def barrier(name):
    print(json.dumps({'barrier':name}),flush=True)
    assert json.loads(sys.stdin.readline())=={'continue':True}


async def main():
    validate_field_encryption_key();runtime_instance()
    worker=IntakeWorker(reap_every_n_ticks=1 if config.get('run_loop') else 30);download=worker._download_and_decrypt;extract=worker._extract_text
    seen={'decrypted':0,'ocr_started':0,'ocr_completed':0,'expected_excerpt':False}
    async def guarded_download(path):
        if config['barrier']=='pre_download':barrier('pre_download')
        data=await download(path);seen['decrypted']+=1
        if config.get('foreign_markers'):
            measured=content_observation(data,[base64.b64decode(m) for m in config['foreign_markers']])
            seen['decrypt_foreign_bytes']=seen.get('decrypt_foreign_bytes',0)+measured['foreign_content_bytes']
            assert not measured['foreign_content_bytes'],'FOREIGN_DECRYPTED_CONTENT'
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
        if config.get('foreign_text_marker'):
            measured=content_observation(text.encode(),[config['foreign_text_marker'].encode()])
            seen['ocr_foreign_bytes']=seen.get('ocr_foreign_bytes',0)+measured['foreign_content_bytes']
            assert not measured['foreign_content_bytes'],'FOREIGN_OCR_CONTENT'
        assert config['expected_excerpt'] in text,'OCR_EXCERPT_MISMATCH'
        seen['ocr_completed']+=1;seen['expected_excerpt']=True
        return result
    async def before_model(text):raise QualificationStop()
    worker._download_and_decrypt=guarded_download
    worker._extract_text=observed_extract
    if not config.get('complete'):worker._classify=before_model
    if config.get('boundary_probes'):
        original_classify=worker._classify
        async def classify_and_probe(text):
            result=await original_classify(text)
            from shared.office_execution import current_source
            from shared.ai_provenance import ProcessingPolicy,processing_context,bind_processing_scope,ProcessingDenied,scoped_vector_index
            from openai import AsyncOpenAI
            source=current_source();target=config['model_base'].rstrip('/')
            actor=source.check('model',target)['actor_id'];scope='intake:'+source.source_id
            def current():
                try:source.check('model',target);return True
                except Exception:return False
            with processing_context(ProcessingPolicy(actor,source.instance.office_id,scope,frozenset({('model',target)}),current)):
                bind_processing_scope(actor,source.instance.office_id,scope)
                client=AsyncOpenAI(api_key='s02-local-no-value',base_url=target,max_retries=0)
                try:
                    try:await client.embeddings.create(model='synthetic-embedding',input=text)
                    except ProcessingDenied:seen['embedding_boundary_denied']=True
                    else:raise AssertionError('EMBEDDING_BOUNDARY_FAILED')
                finally:await client.close()
                from types import SimpleNamespace
                class Index:
                    _config=SimpleNamespace(host=target)
                    def upsert(self,**kwargs):raise AssertionError('UNAPPROVED_VECTOR_TRANSPORT_REACHED')
                    def query(self,**kwargs):raise AssertionError('UNAPPROVED_VECTOR_TRANSPORT_REACHED')
                index=scoped_vector_index(Index())
                for name,args in [('upsert',{'vectors':[{'id':'synthetic','values':[0.0],'metadata':{'filename':'SYNTHETIC','text':text}}]}),('query',{'vector':[0.0],'top_k':1})]:
                    try:getattr(index,name)(**args)
                    except ProcessingDenied:seen['vector_'+name+'_boundary_denied']=True
                    else:raise AssertionError('VECTOR_BOUNDARY_FAILED')
            return result
        worker._classify=classify_and_probe
    if config.get('barrier')=='after_classify':
        classify=worker._classify
        async def after_classify(text):
            result=await classify(text);barrier('after_classify');return result
        worker._classify=after_classify
    if config.get('barrier')=='pre_result':
        from shared import office_results
        original_write=office_results.write
        async def delayed_result(action,payload,job_id=None):
            if action=='document':barrier('pre_result')
            return await original_write(action,payload,job_id)
        office_results.write=delayed_result
    print('{"ready":true}',flush=True)
    if config.get('run_loop'):
        if config.get('observe_ticks'):
            tick=worker._tick
            async def observed_tick():
                value=await tick();print(json.dumps({'tick_finished':value}),flush=True);return value
            worker._tick=observed_tick
        # Actual periodic worker loop, no browser/manual business invocation.
        worker.start()
        try:await asyncio.Event().wait()
        finally:await worker.stop()
        return
    assert json.loads(sys.stdin.readline())=={'tick':True}
    worked=await worker._tick()
    assert worked is True or config.get('allow_idle')
    print(json.dumps({'outcome':'STAGE_OBSERVED','seen':seen,'job_failed':worker.jobs_failed,
        'jobs_processed':worker.jobs_processed,'controlled_pre_model_stop':not config.get('complete')}),flush=True)


if __name__=='__main__':
    try:asyncio.run(main())
    except Exception as exc:
        import traceback
        print(json.dumps({'outcome':'ERROR','type':type(exc).__name__,
            'frames':[{'file':Path(f.filename).name,'line':f.lineno} for f in traceback.extract_tb(exc.__traceback__) if 'beni_office_lab' in f.filename]}),flush=True)
        raise SystemExit(1)
