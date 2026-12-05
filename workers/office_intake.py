"""Explicit one-office entry point; no global API/agent/dispatcher startup.

Enabled only by private scoped configuration. The ordinary IntakeWorker owns
the loop; its office branch owns claim/reap/finish. No production activation
or broader S03 recovery is implied by this executable.
"""
import asyncio
import signal
from shared.office_instance import runtime_instance,OfficeDenied
from shared.intake_worker import IntakeWorker


async def run():
    instance=runtime_instance()
    if instance is None or instance.kind!='worker':raise OfficeDenied('OFFICE_WORKER_REQUIRED')
    stop=asyncio.Event();loop=asyncio.get_running_loop()
    previous={}
    for sig in (signal.SIGTERM,signal.SIGINT):
        previous[sig]=signal.getsignal(sig)
        signal.signal(sig,lambda *_:loop.call_soon_threadsafe(stop.set))
    worker=IntakeWorker()
    try:
        worker.start()
        await stop.wait()
    finally:
        await worker.stop()
        for sig,handler in previous.items():signal.signal(sig,handler)


if __name__=='__main__':asyncio.run(run())
