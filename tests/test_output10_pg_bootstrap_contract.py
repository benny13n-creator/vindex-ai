"""No native startup failure may masquerade as SKIP in a qualified LAB."""
import inspect
import subprocess
import pytest
from tests import test_wave10_test_db_bootstrap as target

def test_root_invocation_drops_to_existing_postgres_without_changing_arguments(monkeypatch):
    import os,shlex,shutil,sys
    from types import SimpleNamespace
    monkeypatch.setattr(target,'sys',SimpleNamespace(platform='linux',executable=sys.executable))
    monkeypatch.setattr(target,'os',SimpleNamespace(geteuid=lambda:0,environ=os.environ))
    monkeypatch.setattr(target,'_os_postgres_account',lambda:SimpleNamespace(pw_uid=991,pw_gid=991))
    monkeypatch.setattr(target,'shutil',SimpleNamespace(which=lambda name:'/usr/bin/su' if name=='su' else None))
    seen=[]
    monkeypatch.setattr(target,'subprocess',SimpleNamespace(run=lambda argv,**kw:(seen.append((argv,kw)) or subprocess.CompletedProcess(argv,0,'',''))))
    arg='host=synthetic.invalid password=not-a-secret; $(must-not-run)'
    target.pokreni('verify',arg)
    command,options=seen[0]
    assert command[:5]==['/usr/bin/su','postgres','-s','/bin/sh','-c']
    assert shlex.split(command[5])==[sys.executable,str(target.SKRIPTA),'verify',arg]

@pytest.mark.parametrize('fault',['missing_user','root_target','missing_su'])
def test_root_prerequisite_failure_stops_before_subprocess(monkeypatch,fault):
    import os,shutil,sys
    from types import SimpleNamespace
    monkeypatch.setattr(target,'sys',SimpleNamespace(platform='linux',executable=sys.executable))
    monkeypatch.setattr(target,'os',SimpleNamespace(geteuid=lambda:0,environ=os.environ))
    def account():
        if fault=='missing_user':raise KeyError('postgres')
        return SimpleNamespace(pw_uid=0 if fault=='root_target' else 991,pw_gid=991)
    monkeypatch.setattr(target,'_os_postgres_account',account)
    monkeypatch.setattr(target,'shutil',SimpleNamespace(which=lambda name:None if fault=='missing_su' else '/usr/bin/su'))
    monkeypatch.setattr(target,'subprocess',SimpleNamespace(run=lambda *a,**kw:pytest.fail('root subprocess must not start')))
    with pytest.raises(pytest.fail.Exception,match='PG root prerequisite'):
        target.pokreni('up','--port','55434')

def test_available_cluster_start_failure_is_failure_with_diagnostic(monkeypatch,tmp_path_factory):
    monkeypatch.setattr(target,'pokreni',lambda *a,**k:subprocess.CompletedProcess(a,1,'SYNTHETIC START FAILED','SYNTHETIC detail'))
    monkeypatch.setattr(target.tdb,'port_slusa',lambda *a,**k:False)
    fn=target.test_klaster.__wrapped__
    generator=fn(tmp_path_factory) if inspect.signature(fn).parameters else fn()
    try:next(generator)
    except BaseException as exc:
        assert isinstance(exc,pytest.fail.Exception),type(exc).__name__
        assert 'SYNTHETIC START FAILED' in str(exc) and 'SYNTHETIC detail' in str(exc)
    else:pytest.fail('Startup failure was accepted')

