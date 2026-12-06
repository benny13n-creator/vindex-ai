"""Owned PostgreSQL using the existing inbox_store_qualification startup contract."""
from contextlib import contextmanager
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
from tempfile import TemporaryDirectory
import psycopg


@contextmanager
def cluster(parent,*,bootstrap_user='postgres'):
    if bootstrap_user not in ('postgres','s06_lab_bootstrap'):raise ValueError('Unknown owned LAB bootstrap identity')
    parent = Path(parent).resolve()
    parent.mkdir(parents=True, exist_ok=True)
    bindir = os.environ.get('PG_BINDIR')
    if not bindir:
        bindir = subprocess.check_output(['pg_config', '--bindir'], text=True).strip()
    def binary(name):
        found = shutil.which(str(Path(bindir, name)))
        if not found: raise RuntimeError('Missing disposable PostgreSQL program: ' + name)
        return found
    env = {k:v for k,v in os.environ.items() if not k.startswith('PG')}
    with TemporaryDirectory(prefix='beni-s02-pg-',dir=parent) as temp:
        temp = Path(temp).resolve()
        assert temp.parent == parent
        data = temp / 'data'
        password = secrets.token_urlsafe(36)
        pwfile = temp / 'auth'
        pwfile.write_text(password+'\n',encoding='utf-8');pwfile.chmod(0o600)
        with socket.socket() as probe:
            probe.bind(('127.0.0.1',0));port=probe.getsockname()[1]
        def run(name,args,check=True):
            # Windows postgres can inherit pg_ctl's pipe handles after pg_ctl exits.
            # Files keep communicate() from waiting on the living grandchild.
            with (temp/(name+'.log')).open('w',encoding='utf-8') as output:
                result = subprocess.run([binary(name),*args],env=env,stdout=output,stderr=subprocess.STDOUT,text=True,timeout=60)
            if check and result.returncode:
                (parent/'pg-start-failure.txt').write_text((temp/(name+'.log')).read_text(encoding='utf-8',errors='replace').replace(password,'[REDACTED]')[-2000:],encoding='utf-8')
                raise RuntimeError('Owned PostgreSQL '+name+' failed; see sanitized pg-start-failure.txt')
            return result
        run('initdb',['-D',str(data),'-U',bootstrap_user,'--auth-host=scram-sha-256','--auth-local=reject',
                      '--pwfile',str(pwfile),'--no-locale','--encoding=UTF8'])
        started=False
        try:
            run('pg_ctl',['-D',str(data),'-w','-l',str(temp/'postgres.log'),'-o',
                          f'-c listen_addresses=127.0.0.1 -c unix_socket_directories= -p {port}','start'])
            started=True
            config={'host':'127.0.0.1','port':port,'dbname':'postgres','user':bootstrap_user,'password':password,'connect_timeout':5}
            with psycopg.connect(**config,autocommit=True) as conn:
                actual=conn.execute("select current_setting('data_directory')").fetchone()[0]
                assert Path(actual).resolve()==data.resolve()
                yield conn,config,temp
        finally:
            if started: run('pg_ctl',['-D',str(data),'-m','fast','-w','stop'])
