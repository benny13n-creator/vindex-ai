"""Actual FastAPI lifecycle wiring, named external setup doubles only.

Not GoTrue/DB/worker or full service acceptance. This must execute make_app(),
not merely parse its AST or exercise diagnostic helpers in isolation.
"""
import json,sys
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from scripts.output10_lab import service_app as a


@pytest.mark.asyncio
async def test_actual_factory_registers_restore_on_supported_fastapi_lifecycle(tmp_path,monkeypatch):
    from scripts.output10_lab import google_http_double,transport_barrier,service_ingress,service_diagnostics
    monkeypatch.setenv('R13_OUTPUT10_ACCEPTANCE','1')
    monkeypatch.setenv('SUPABASE_URL','http://api-gw:8000')
    monkeypatch.setenv('VINDEX_MATTER_OUTPUTS_TEST_USER_ID','SYNTHETIC_PRIOR_VALUE')
    (tmp_path/'output10-private.json').write_text(json.dumps({'auth':'REAL_GOTRUE',
        'actors':[{'id':'00000000-0000-4000-8000-000000000001'}]}))
    outer=FastAPI();product=FastAPI();calls=[]
    monkeypatch.setattr(a.envelope,'CONTROL',tmp_path)
    monkeypatch.setattr(a.envelope,'make_app',lambda:outer)
    monkeypatch.setattr(a.envelope,'allowed_request',lambda *args:False)
    monkeypatch.setitem(sys.modules,'api',SimpleNamespace(app=product))
    monkeypatch.setattr(google_http_double,'install',lambda control:calls.append(('google',control)))
    monkeypatch.setattr(transport_barrier,'install',lambda control:calls.append(('barrier',control)))
    monkeypatch.setattr(service_ingress,'install',lambda app,control:calls.append(('ingress',app)))
    monkeypatch.setattr(service_diagnostics,'application_targets',lambda:())
    def diagnostics(app,control,targets):
        assert app is product and control==tmp_path and targets==()
        calls.append(('diagnostics',app))
        return lambda:calls.append(('restored',app))
    monkeypatch.setattr(service_diagnostics,'install',diagnostics)
    result=a.make_app()
    assert result is outer
    assert [x[0] for x in calls]==['google','barrier','ingress','diagnostics']
    async with result.router.lifespan_context(result):
        assert not any(x[0]=='restored' for x in calls)
    assert [x[0] for x in calls]==['google','barrier','ingress','diagnostics','restored']
    assert not product.dependency_overrides and not outer.dependency_overrides
