"""S13 launcher safety/manifest controls; no adoption of an existing database."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.s13_finance_lab import runner
from scripts.s13_finance_lab.owned import OwnedPostgres,exact_child
from scripts.s13_finance_lab.schema import FILES,manifest


def test_missing_postgres_stops_before_output_or_database_write(monkeypatch,tmp_path,capsys):
    monkeypatch.setattr(runner,'pronadji_pg_bin',lambda:None)
    monkeypatch.setattr(runner,'identity',lambda:{'clean':True})
    monkeypatch.setattr(runner.importlib.util,'find_spec',lambda _:object())
    if hasattr(runner.ctypes,'windll'):monkeypatch.setattr(runner.ctypes.windll.shell32,'IsUserAnAdmin',lambda:False)
    monkeypatch.setattr(runner.os,'geteuid',lambda:1000,raising=False)
    destination=tmp_path/'not-created'
    assert runner.run(destination)==2
    assert not destination.exists()
    result=json.loads(capsys.readouterr().out)
    assert result['code']=='S13_POSTGRES_TOOLS_REQUIRED' and result['database_writes']=='NOT_STARTED'


def test_missing_dependency_stops_before_any_tool_or_output(monkeypatch,tmp_path,capsys):
    monkeypatch.setattr(runner.importlib.util,'find_spec',lambda _:None)
    if hasattr(runner.ctypes,'windll'):monkeypatch.setattr(runner.ctypes.windll.shell32,'IsUserAnAdmin',lambda:False)
    monkeypatch.setattr(runner.os,'geteuid',lambda:1000,raising=False)
    destination=tmp_path/'not-created'
    assert runner.run(destination)==2 and not destination.exists()
    assert json.loads(capsys.readouterr().out)['code']=='S13_MISSING_DEPENDENCY_PSYCOPG'


@pytest.mark.parametrize('mutation',['other_parent','self_parent'])
def test_ownership_path_refuses_escape(tmp_path,mutation):
    parent=tmp_path/'owned';parent.mkdir()
    path=tmp_path/'other' if mutation=='other_parent' else parent
    with pytest.raises(ValueError,match='S13_OWNERSHIP_PATH_REFUSED'):exact_child(path,parent)


def test_changed_owner_marker_prevents_stop_and_delete(monkeypatch,tmp_path):
    pg=OwnedPostgres(tmp_path,tmp_path,'a'*32)
    pg.home.mkdir();(pg.home/'owner.json').write_text(json.dumps({**pg.owner,'run_id':'foreign'}))
    sentinel=pg.home/'keep';sentinel.write_text('must remain')
    def forbidden(*args,**kwargs):raise AssertionError('MUST_NOT_CALL_PG_CTL')
    monkeypatch.setattr(pg,'command',forbidden)
    with pytest.raises(ValueError,match='S13_OWNERSHIP_MARKER_REFUSED'):pg.cleanup()
    assert sentinel.read_text()=='must remain'


def test_cleanup_only_exact_owned_child_and_keeps_evidence(monkeypatch,tmp_path):
    runtime=tmp_path/'runtime';runtime.mkdir()
    evidence=tmp_path/'manifest.json';evidence.write_text('keep evidence')
    sibling=runtime/'foreign';sibling.mkdir();(sibling/'keep').write_text('keep foreign')
    pg=OwnedPostgres(runtime,tmp_path,'b'*32)
    pg.home.mkdir();(pg.home/'owner.json').write_text(json.dumps(pg.owner))
    monkeypatch.setattr(pg,'command',lambda *a,**k:subprocess.CompletedProcess([],3,''))
    result=pg.cleanup()
    assert result['removed'] and not pg.home.exists()
    assert evidence.read_text()=='keep evidence' and (sibling/'keep').read_text()=='keep foreign'


def test_running_owned_server_never_deleted(monkeypatch,tmp_path):
    pg=OwnedPostgres(tmp_path,tmp_path,'c'*32);pg.home.mkdir()
    (pg.home/'owner.json').write_text(json.dumps(pg.owner))
    monkeypatch.setattr(pg,'command',lambda *a,**k:subprocess.CompletedProcess([],0,''))
    with pytest.raises(ValueError,match='S13_SERVER_STILL_RUNNING_NO_DELETE'):pg.cleanup()
    assert pg.home.exists()


def test_unknown_shutdown_result_never_deletes_owned_cluster(monkeypatch,tmp_path):
    pg=OwnedPostgres(tmp_path,tmp_path,'d'*32);pg.home.mkdir();pg.initialized=True
    (pg.home/'owner.json').write_text(json.dumps(pg.owner))
    monkeypatch.setattr(pg,'command',lambda *a,**k:subprocess.CompletedProcess([],1,''))
    with pytest.raises(ValueError,match='STOP_UNCONFIRMED'):pg.cleanup()
    assert pg.home.exists()


def test_output_inside_source_refused():
    with pytest.raises(ValueError,match='S13_OUTPUT_INSIDE_SOURCE_REFUSED'):runner.output_path(runner.ROOT/'new-run')


def test_raw_canonical_schema_manifest_has_no_business_replacement():
    items=manifest()
    assert [x['path'] for x in items]==FILES
    assert len({x['path'] for x in items})==len(items)
    assert all(x['bytes']>0 and len(x['sha256'])==64 for x in items)
    assert next(x for x in items if x['path']=='migrations/003_billing.sql')['kind']=='CANONICAL_RAW_FILE'
    assert next(x for x in items if x['path']=='migrations/134_v2_mutation_idempotency.sql')['kind']=='CANONICAL_RAW_FILE'


def test_clean_child_environment_excludes_database_and_provider_secrets(monkeypatch):
    for key in ('DATABASE_URL','PGHOST','PGPASSWORD','SUPABASE_JWT_SECRET','OPENAI_BASE_URL','VINDEX_TEST_PG_DSN'):
        monkeypatch.setenv(key,'DO_NOT_PROPAGATE')
    env=runner.clean_env()
    assert all(env.get(key)!='DO_NOT_PROPAGATE' for key in ('DATABASE_URL','PGHOST','PGPASSWORD','SUPABASE_JWT_SECRET','OPENAI_BASE_URL','VINDEX_TEST_PG_DSN'))
    assert env['PYTHON_DOTENV_DISABLED']=='1'


def test_filename_entrypoint_reaches_preflight_without_creating_database(tmp_path):
    destination=tmp_path/'never-created'
    result=subprocess.run([sys.executable,'scripts/test_db.py','s13','--preflight-only','--output',str(destination)],
        cwd=runner.ROOT,env=runner.clean_env(),
        capture_output=True,text=True,timeout=30)
    assert result.returncode in (0,2), result.stderr
    state=json.loads(result.stdout)
    assert state['status'] in ('READY_PREFLIGHT','BLOCKED') and state['database_writes']=='NOT_STARTED'
    assert not destination.exists()


@pytest.mark.parametrize('change',[{'host':'example.invalid'},{'user':'postgres'},{'dbname':'existing'}, {'role':'postgres'}])
def test_transport_refuses_unidentified_target_or_role_before_connection(monkeypatch,change):
    from scripts.s13_finance_lab import pg_transport as transport
    monkeypatch.setattr(transport.psycopg,'connect',lambda **kw:pytest.fail('must not connect'))
    db={'host':'127.0.0.1','user':'s13_lab_runtime','dbname':'postgres'}
    role=change.get('role','authenticated')
    with pytest.raises(ValueError):transport.Client({**db,**{k:v for k,v in change.items() if k!='role'}},role=role)


def test_transport_refuses_unscoped_table_identifier_and_update(monkeypatch):
    from scripts.s13_finance_lab import pg_transport as transport
    monkeypatch.setattr(transport.psycopg,'connect',lambda **kw:pytest.fail('must not connect'))
    client=transport.Client({'host':'127.0.0.1','user':'s13_lab_runtime','dbname':'postgres'})
    with pytest.raises(ValueError,match='TABLE_OUTSIDE_SCOPE'):client.table('auth.users')
    with pytest.raises(ValueError,match='IDENTIFIER'):client.table('predmeti').select('id; DROP TABLE predmeti').execute()
    with pytest.raises(ValueError,match='UNFILTERED_UPDATE'):client.table('predmeti').update({'naziv':'x'}).execute()


def test_child_command_uses_actual_interpreter_and_same_installed_packages(tmp_path):
    config=tmp_path/'app.json'
    command=runner.app_command(config)
    assert command[0]==getattr(sys,'_base_executable',sys.executable)
    assert json.loads(command[-2])==sys.path and command[-1]==str(config)
