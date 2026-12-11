"""Preflight import check, before any database files/processes are created."""
import socket
def deny(*args,**kwargs):raise RuntimeError('S13_PREFLIGHT_NETWORK_DENIED')
socket.socket.connect=deny
socket.socket.connect_ex=deny
socket.getaddrinfo=deny
from routers import billing,billing_reports,zadaci,drafting  # noqa:F401,E402
from postgrest import SyncPostgrestClient  # noqa:F401,E402
import psycopg  # noqa:F401,E402
import uvicorn  # noqa:F401,E402
import jwt  # noqa:F401,E402
print('S13_DEPENDENCIES_IMPORT_OFFLINE_OK')
