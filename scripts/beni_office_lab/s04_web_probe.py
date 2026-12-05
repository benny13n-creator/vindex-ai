"""Owned foreground V2 read process; real handlers/Auth/DB, no agent startup.

This existing broad-key WEB identity is never a worker identity or forwarded
credential. Only unrelated warmup/global startup loops are excluded in this
UI read harness; separately scoped real Office processes prove execution.
"""
import os
assert os.environ.get('R13_CI_LAB')=='1'
assert os.environ.get('SUPABASE_URL')=='http://api-gw:8000'
assert os.environ.get('VINDEX_BENI_OFFICE_ENABLED')=='0'
from api import app
assert not app.dependency_overrides
excluded={'_warm_connections','_start_smart_intake_background_loops'}
app.router.on_startup=[f for f in app.router.on_startup if f.__name__ not in excluded]
import uvicorn
uvicorn.run(app,host='127.0.0.1',port=int(os.environ['S04_WEB_PORT']),access_log=False,log_level='error')
