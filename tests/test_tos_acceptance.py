"""Real ToS HTTP handlers; synthetic Auth and repository, NOT real PostgreSQL."""
import pytest
from fastapi import FastAPI, Header, HTTPException
from fastapi.testclient import TestClient
from tests.ns005_harness import Baza
from routers import tos


@pytest.fixture
def flow(monkeypatch):
    db = Baza({'tos_acceptances': []})
    db.jedinstveno['tos_acceptances'] = ('user_id', 'version')
    monkeypatch.setattr(tos, '_get_supa', lambda: db)
    app = FastAPI()
    app.include_router(tos.router)

    async def user(authorization: str = Header(None)):
        if authorization not in ('Bearer synthetic-A', 'Bearer synthetic-B'):
            raise HTTPException(401)
        return {'user_id': authorization[-1]}

    app.dependency_overrides[tos.get_current_user] = user
    return TestClient(app), db


H = {'Authorization': 'Bearer synthetic-A'}
V = '2026-07-05'  # actual displayed documentation, not derived from handler


def accept(c, version=V):
    return c.post('/api/tos/accept', headers=H, json={'version': version})


def test_displayed_version_and_confirmed_readback(flow):
    c, db = flow
    assert c.get('/api/tos/status', headers=H).json() == {'accepted': False, 'current_version': V}
    r = accept(c)
    assert r.status_code == 200 and r.json() == {'ok': True, 'accepted': True, 'current_version': V}
    assert [(x['user_id'], x['version']) for x in db.tabele['tos_acceptances']] == [('A', V)]
    assert c.get('/api/tos/status', headers=H).json()['accepted'] is True
    assert accept(c).status_code == 200 and len(db.tabele['tos_acceptances']) == 1
    assert c.get('/api/tos/status',headers={'Authorization':'Bearer synthetic-B'}).json()['accepted'] is False
    assert c.get('/api/tos/status',headers=H).headers['cache-control'] == 'no-store'


def test_read_failure_is_not_acceptance(flow):
    c, db = flow
    db.greske['tos_acceptances'] = RuntimeError('SYNTHETIC_UNAVAILABLE')
    assert c.get('/api/tos/status', headers=H).status_code == 503
    assert accept(c).status_code == 503
    assert db.tabele['tos_acceptances'] == []


def test_stale_version_and_no_session_never_write(flow, monkeypatch):
    c, db = flow
    assert accept(c, '2026-07-02').status_code == 409
    assert c.post('/api/tos/accept', json={'version': V}).status_code == 401
    assert c.post('/api/tos/accept', headers={'Authorization': 'Bearer expired'}, json={'version': V}).status_code == 401
    assert db.tabele['tos_acceptances'] == []
    assert accept(c).status_code == 200
    monkeypatch.setattr(tos, 'CURRENT_VERSION', V + '-SYNTHETIC-NEXT')
    assert c.get('/api/tos/status', headers=H).json()['accepted'] is False
    assert accept(c).status_code == 409
    assert accept(c, tos.CURRENT_VERSION).status_code == 200
    assert len(db.tabele['tos_acceptances']) == 2


def test_unconfirmed_insert_must_not_report_success(flow, monkeypatch):
    c, db = flow
    original = db.table

    def table(name):
        q = original(name)
        q.insert = lambda *a, **kw: type('NoWrite', (), {'execute': lambda self: None})()
        return q

    monkeypatch.setattr(db, 'table', table)
    assert accept(c).status_code == 503
    assert db.tabele['tos_acceptances'] == []


def test_missing_or_injected_version_never_writes(flow):
    c, db = flow
    for body in ({}, {'version':V,'user_id':'B'}, {'version':''}):
        assert c.post('/api/tos/accept',headers=H,json=body).status_code == 422
    assert db.tabele['tos_acceptances'] == []


def test_commit_then_response_lost_is_read_back_without_duplicate(flow, monkeypatch):
    c, db = flow
    original = db.table
    count = []

    def table(name):
        q = original(name)
        insert = q.insert

        def lost(*a, **kw):
            insert(*a, **kw)
            execute = q.execute

            def commit():
                execute()
                count.append(True)
                raise RuntimeError('SYNTHETIC_COMMIT_RESPONSE_LOST')

            q.execute = commit
            return q

        q.insert = lost
        return q

    monkeypatch.setattr(db, 'table', table)
    assert accept(c).status_code == 200
    assert accept(c).status_code == 200
    assert len(count) == 1 and len(db.tabele['tos_acceptances']) == 1
