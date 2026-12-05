"""Bounded private subprocess protocol, including Windows pipe handles."""
from queue import Queue,Empty
from threading import Thread


def readline(process,timeout=20):
    q=Queue(maxsize=1)
    Thread(target=lambda:q.put(process.stdout.readline()),daemon=True).start()
    try:value=q.get(timeout=timeout)
    except Empty:raise TimeoutError('OWNED_PROCESS_PROTOCOL_TIMEOUT') from None
    if not value:raise RuntimeError('OWNED_PROCESS_PROTOCOL_CLOSED')
    return value
