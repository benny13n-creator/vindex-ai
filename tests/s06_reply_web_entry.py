"""LAB-only foreground web entry, real Auth/routes/SQL, no agent startup."""
import os
assert os.environ.get('R13_CI_LAB')=='1'
assert os.environ.get('SUPABASE_URL')=='http://api-gw:8000'
assert os.environ.get('VINDEX_BENI_OFFICE_ENABLED')=='0'
from api import app
assert not app.dependency_overrides
app.router.on_startup=[f for f in app.router.on_startup if f.__name__ not in {'_warm_connections','_start_smart_intake_background_loops'}]
