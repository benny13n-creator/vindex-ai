"""Owned native cluster; reuse canonical binary discovery and file-backed commands.

Never discovers/connects to a pre-existing database. No shared TEMP cluster or
Windows service is adopted. The only data removed is this invocation's child.
"""
import json
from pathlib import Path
import secrets
import shutil
import socket

import psycopg

from scripts.test_db import _exe, _pokreni


def exact_child(path, parent):
    path, parent = Path(path), Path(parent).resolve()
    if path.is_symlink() or path.resolve().parent != parent or path.resolve() == parent:
        raise ValueError('S13_OWNERSHIP_PATH_REFUSED')
    if getattr(path, 'is_junction', lambda:False)():
        raise ValueError('S13_OWNERSHIP_PATH_REFUSED')
    return path.resolve()


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


class OwnedPostgres:
    def __init__(self, runtime, bindir, run_id):
        self.runtime=Path(runtime).resolve(); self.home=self.runtime/'postgres'
        self.bin=Path(bindir); self.run_id=run_id; self.port=free_port()
        self.password=secrets.token_urlsafe(36)
        self.owner={'run_id':run_id,'kind':'S13_OWNED_POSTGRES','home':str(self.home)}
        self.initialized=False; self.proof=None; self.failure=None

    def check_owner(self):
        exact_child(self.home,self.runtime)
        if json.loads((self.home/'owner.json').read_text()) != self.owner:
            raise ValueError('S13_OWNERSHIP_MARKER_REFUSED')

    def command(self, binary, *args, check=True):
        result=_pokreni([str(self.bin/_exe(binary)), *map(str,args)], timeout=60)
        if check and result.returncode:
            self.failure={'tool':binary,'exit_code':result.returncode,
                'diagnostic':(result.stderr or result.stdout)[-4000:].replace(self.password,'[REDACTED]')}
            # Never include raw server errors, SQL, passwords or a DSN in evidence.
            raise RuntimeError('S13_POSTGRES_'+binary.upper()+'_FAILED_'+str(result.returncode))
        return result

    @property
    def db(self):
        return {'host':'127.0.0.1','port':self.port,'dbname':'postgres','user':'s13_lab_bootstrap',
                'password':self.password,'connect_timeout':5}

    def start(self):
        exact_child(self.home,self.runtime)
        self.home.mkdir(exist_ok=False)
        (self.home/'owner.json').write_text(json.dumps(self.owner),encoding='utf-8')
        pw=self.home/'password'; pw.write_text(self.password+'\n',encoding='utf-8'); pw.chmod(0o600)
        data=self.home/'data'
        try:
            self.command('initdb','-D',data,'-U','s13_lab_bootstrap','--auth-host=scram-sha-256',
                         '--auth-local=reject','--pwfile',pw,'--no-locale','--encoding=UTF8')
            self.initialized=True
        finally:
            pw.unlink(missing_ok=True)
        self.command('pg_ctl','-D',data,'-w','-l',self.home/'postgres.log','-o',
                     f'-c listen_addresses=127.0.0.1 -c unix_socket_directories= -p {self.port}','start')
        self.check_owner()
        # First connection is exclusively to the process just created with a
        # new secret. Read-only attestation precedes all schema/fixture writes.
        with psycopg.connect(**self.db,autocommit=True) as conn:
            actual=conn.execute("SELECT current_setting('data_directory'),current_setting('listen_addresses'),inet_server_port(),current_user,(SELECT system_identifier::text FROM pg_control_system())").fetchone()
            if (Path(actual[0]).resolve()!=data.resolve() or actual[1]!='127.0.0.1'
                    or actual[2]!=self.port or actual[3]!='s13_lab_bootstrap'):
                raise ValueError('S13_SERVER_IDENTITY_REFUSED')
            self.proof={'data_directory_owned':True,'loopback_only':True,'port':self.port,
                        'bootstrap_user':actual[3],'system_identifier':actual[4]}
        return self.proof

    def cleanup(self):
        if not self.home.exists():return {'removed':True,'server_stopped':True}
        self.check_owner()
        data=self.home/'data'
        if (data/'postmaster.pid').exists():
            self.command('pg_ctl','-D',data,'-m','fast','-w','stop')
        status=self.command('pg_ctl','-D',data,'status',check=False)
        if status.returncode==0 or (data/'postmaster.pid').exists():
            raise ValueError('S13_SERVER_STILL_RUNNING_NO_DELETE')
        if status.returncode not in ((3,) if self.initialized else (3,4)):
            raise ValueError('S13_SERVER_STOP_UNCONFIRMED_NO_DELETE')
        # The caller cannot redirect cleanup using a manifest path. The path
        # comes from this live object and its independently checked parent.
        self.check_owner(); shutil.rmtree(exact_child(self.home,self.runtime))
        return {'removed':not self.home.exists(),'server_stopped':True}
