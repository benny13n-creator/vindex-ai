"""Existing legacy IntakeWorker loop in an owned process; no second queue."""
import asyncio,json,os,signal
from pathlib import Path
from tests.s09_legacy_transports import install
def boot():
    install()
    from shared.intake_worker import IntakeWorker
    from shared.ocr_language import selected
    return IntakeWorker,selected
try:
    IntakeWorker,selected=boot()
except BaseException as exc:
    import traceback
    frames=[{'file':Path(f.filename).name,'line':f.lineno,'function':f.name} for f in traceback.extract_tb(exc.__traceback__)]
    print('S09_WORKER_FAILURE '+json.dumps({'phase':'boot','type':type(exc).__name__,'frames':frames}),flush=True)
    raise SystemExit(1)

async def main():
    worker=IntakeWorker(worker_id='s09-legacy-'+str(os.getpid()),poll_interval_s=.05,stale_after_s=5,reap_every_n_ticks=1)
    original=worker._process
    async def process(job):
        barrier=os.environ.get('S09_CLAIM_BARRIER')
        if barrier:
            p=Path(barrier);p.write_text(json.dumps({'job_id':job['id'],'pid':os.getpid()}))
            while True:await asyncio.sleep(.05)
        with selected('eng'):return await original(job)
    worker._process=process
    loop=asyncio.get_running_loop()
    for sig in (signal.SIGTERM,signal.SIGINT):loop.add_signal_handler(sig,worker._shutdown.set)
    await worker._run()
if __name__=='__main__':
    try:asyncio.run(main())
    except BaseException as exc:
        import traceback
        frames=[{'file':Path(f.filename).name,'line':f.lineno,'function':f.name} for f in traceback.extract_tb(exc.__traceback__)]
        print('S09_WORKER_FAILURE '+json.dumps({'phase':'loop','type':type(exc).__name__,'frames':frames}),flush=True)
        raise SystemExit(1)
