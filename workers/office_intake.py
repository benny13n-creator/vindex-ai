"""Explicit one-office entry point; no global API/agent/dispatcher startup.

Enabled only by private scoped configuration. The ordinary IntakeWorker owns
the loop; its office branch owns claim/reap/finish. No production activation
or broader S03 recovery is implied by this executable.
"""
import asyncio
import signal
import logging
from shared.office_instance import runtime_instance,OfficeDenied
from shared.intake_worker import IntakeWorker


# A dedicated content-free logger; do not enable SDK/HTTP/root body logging.
logger=logging.getLogger('vindex.office_runtime')
SHUTDOWN_DRAIN_SECONDS=20.0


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
        logger.info("OFFICE_STARTED")
        await stop.wait()
    finally:
        logger.info("OFFICE_DRAINING")
        await worker.stop(timeout_s=SHUTDOWN_DRAIN_SECONDS)
        logger.info("OFFICE_STOPPED")
        for sig,handler in previous.items():signal.signal(sig,handler)


def main():
    handler=logging.StreamHandler()
    handler.setFormatter(logging.Formatter('%(message)s'))
    logger.addHandler(handler);logger.setLevel(logging.INFO);logger.propagate=False
    try:asyncio.run(run())
    except Exception as exc:
        logger.error('OFFICE_START_FAILED type=%s',type(exc).__name__)
        return 1
    finally:
        logger.removeHandler(handler);handler.close()
    return 0


if __name__=='__main__':raise SystemExit(main())
