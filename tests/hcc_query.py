"""HCC-only bounded execution-order witness; never replaces the real loader."""
from contextlib import contextmanager
from copy import deepcopy
import json
import os
from pathlib import Path
import threading
from types import SimpleNamespace

TABLES = ('predmeti', 'predmet_klijenti', 'predmet_beleske', 'predmet_istorija', 'rocista')
AUXILIARY = TABLES[1:]
ORDERS = (TABLES,) + tuple((first,) + tuple(t for t in AUXILIARY if t != first) + ('predmeti',) for first in AUXILIARY)


def make_supa(preds_by_id):
    """Only explicit synthetic rows, selected by this query's table/id/owner.

    This checks mock filters, not actual Auth or PostgreSQL/RLS. Every table()
    call owns a fresh query; no selection depends on call order or shared state.
    """
    rows = deepcopy(preds_by_id)
    for ident, row in rows.items():
        assert row['id'] == ident and isinstance(row['user_id'], str) and row['user_id']
    columns = dict(zip(TABLES, ('*', 'klijent_id,klijenti(ime,prezime,firma)',
                               'sadrzaj,created_at', 'pitanje,odgovor,created_at',
                               'datum,vreme,sud,status,napomena')))

    def table(name):
        assert name in TABLES, f'Unexpected HCC table: {name}'

        class Query:
            def __init__(self):
                self.filters = {}
                self.selected = None

            def select(self, value):
                assert value == columns[name], f'Unexpected HCC projection: {name}'
                self.selected = value
                return self

            def eq(self, key, value):
                expected = {'id', 'user_id'} if name == 'predmeti' else {'predmet_id', 'user_id'}
                if name == 'predmet_klijenti':
                    expected = {'predmet_id'}  # Actual loader has no owner filter here.
                assert key in expected and key not in self.filters, f'Unexpected HCC filter: {name}/{key}'
                self.filters[key] = value
                return self

            def order(self, key, desc=False):
                assert (name, key, desc) in {('predmet_beleske', 'created_at', True),
                                             ('predmet_istorija', 'created_at', True),
                                             ('rocista', 'datum', True)}
                return self

            def limit(self, value):
                assert (name, value) in {('predmeti', 1), ('predmet_beleske', 15),
                                         ('predmet_istorija', 10), ('rocista', 10)}
                return self

            def execute(self):
                assert self.selected is not None, 'Missing HCC projection'
                required = {'id', 'user_id'} if name == 'predmeti' else {'predmet_id', 'user_id'}
                if name == 'predmet_klijenti':
                    required = {'predmet_id'}
                assert set(self.filters) == required, f'Missing HCC filters: {name}'
                if name == 'predmeti':
                    row = rows.get(self.filters['id'])
                    return SimpleNamespace(data=[deepcopy(row)] if row and row['user_id'] == self.filters['user_id'] else [])
                # These four explicit fixtures are empty, including unknown IDs.
                return SimpleNamespace(data=[])

        return Query()

    return SimpleNamespace(table=table)


class OrderedQueries:
    """Wait only inside to_thread workers; always release gates during cleanup."""

    def __init__(self, delegate, order, faults=None):
        assert len(order) == len(TABLES) and set(order) == set(TABLES)
        self.delegate, self.order = delegate, order
        self.faults = faults or {}
        self.completed = {table: threading.Event() for table in order}
        self.observations = []
        self.lock = threading.Lock()  # Protect evidence only, never data selection.

    def table(self, name):
        assert name in TABLES, f'Unexpected HCC table: {name}'
        owner = self

        class Query:
            def __init__(self):
                self.operations = []

            def __getattr__(self, method):
                assert method in {'select', 'eq', 'is_', 'limit', 'order', 'maybe_single'}

                def record(*args, **kwargs):
                    self.operations.append((method, args, kwargs))
                    return self
                return record

            def execute(self):
                index = owner.order.index(name)
                row = {'table': name, 'operations': self.operations, 'thread': threading.get_ident()}
                try:
                    if index:
                        assert owner.completed[owner.order[index - 1]].wait(5), 'HCC_QUERY_BARRIER_TIMEOUT'
                    if name in owner.faults:
                        raise owner.faults[name]
                    query = owner.delegate.table(name)
                    for method, args, kwargs in self.operations:
                        query = getattr(query, method)(*args, **kwargs)
                    result = query.execute()
                    row['data'] = result.data
                    return result
                except BaseException as exc:
                    row['exception'] = type(exc).__name__
                    raise
                finally:
                    with owner.lock:
                        owner.observations.append(row)
                    owner.completed[name].set()

        return Query()

    @contextmanager
    def witness(self, scenario):
        try:
            yield self
        finally:
            for event in self.completed.values():
                event.set()
            output = os.environ.get('HCC_QUERY_EVIDENCE')
            record = {'scenario': scenario, 'requested_order': self.order, 'observations': self.observations}
            if output:
                with Path(output).open('a', encoding='utf-8') as stream:
                    stream.write(json.dumps(record, ensure_ascii=False) + '\n')

    def assert_completed(self):
        assert [r['table'] for r in self.observations] == list(self.order)
        assert not [r for r in self.observations if r.get('exception') == 'AssertionError']
