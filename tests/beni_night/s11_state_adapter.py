"""Disk-backed extension of the existing NS006 double, never a runtime repository.

Only the test adapter changes: canonical API, dispatch and Case Actions execute
unchanged. Each successful mutation/RPC saves rows in SQLite before returning.
This proves fresh-process readback, not PostgreSQL SQL/CAS/RLS semantics.
"""
from contextlib import closing
import copy
import json
import sqlite3
import threading

from tests import ns006_fake as fake


def rows(path):
    with closing(sqlite3.connect(path)) as connection:
        return {name: json.loads(body) for name, body in connection.execute(
            'SELECT name, body FROM fixture_rows ORDER BY name')}


def install(monkeypatch, path):
    base = fake.Baza6

    class Query(fake.Upit6):
        def execute(self):
            with self.b.disk_lock:
                result = super().execute()
                if self.radnja[0] != 'select':
                    self.b.persist()
                return result

    class DiskDatabase(base):
        def __init__(self, tables=None):
            self.disk_lock = threading.RLock()
            with closing(sqlite3.connect(path)) as connection, connection:
                connection.execute('CREATE TABLE IF NOT EXISTS fixture_rows '
                                   '(name TEXT PRIMARY KEY, body TEXT NOT NULL)')
            saved = rows(path)
            super().__init__(saved if saved else tables)
            self.persist()

        def persist(self):
            with self.disk_lock, closing(sqlite3.connect(path)) as connection, connection:
                connection.executemany('INSERT INTO fixture_rows VALUES (?, ?) '
                    'ON CONFLICT(name) DO UPDATE SET body=excluded.body',
                    [(name, json.dumps(body, sort_keys=True)) for name, body in self.tabele.items()])

        def table(self, name):
            return Query(self, name)

        from_ = table

        def rpc(self, *args, **kwargs):
            query = super().rpc(*args, **kwargs)
            execute = query.execute

            def committed():
                with self.disk_lock:
                    result = execute()
                    self.persist()
                    return result

            query.execute = committed
            return query

    monkeypatch.setattr(fake, 'Baza6', DiskDatabase)


def snapshot(path):
    tables = rows(path)
    return copy.deepcopy({name: tables.get(name, []) for name in (
        'zadaci', 'predmeti', 'case_actions', 'events', 'case_evolution_consequences',
        'predmet_delegiranja', 'kancelarije', 'kancelarija_clanovi', 'proactive_alerts')})


def install_clock(monkeypatch, iso):
    """Control existing outbox/consequence lease clocks in this DB double only."""
    from datetime import datetime, timezone
    from services import event_bus, case_evolution
    from tests import ns005_harness
    current = [datetime.fromisoformat(iso)]

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return current[0].astimezone(tz) if tz else current[0].replace(tzinfo=None)

    assert current[0].tzinfo == timezone.utc
    for module in (fake, ns005_harness, event_bus, case_evolution):
        monkeypatch.setattr(module, 'datetime', Clock)
    return current
