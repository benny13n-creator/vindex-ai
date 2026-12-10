"""Fresh local process over persisted synthetic rows, with no network transport."""
import argparse
import json
import os
from pathlib import Path

from tests.beni_night import offline
from tests.beni_night.s11_state_adapter import install, install_clock, snapshot


def run(path, day, task_ids, disabled=False, clock_utc=None):
    from pytest import MonkeyPatch
    from tests import ns006_fake as fake
    from tests.test_s11_expected_supplement import tick, PA
    with MonkeyPatch.context() as patch:
        install(patch, path)
        patch.setenv('VINDEX_BENI_FOLLOWUP_ENABLED', '0' if disabled else '1')
        patch.setenv('VINDEX_BENI_FOLLOWUP_SYNTHETIC_TASK_IDS', json.dumps(task_ids))
        client, database = fake.pripremi(patch)
        try:
            if clock_utc:
                install_clock(patch, clock_utc)
            start = len(database.dnevnik)
            tick(patch, day)
            dispatch_io = database.dnevnik[start:]
            response = client.get('/api/case-actions/predmeti/' + PA, headers=fake.zaglavlje('A'))
            assert response.status_code == 200, response.text
            return {'pid': os.getpid(), 'state': snapshot(path), 'view': response.json(),
                    'network': offline.snapshot(), 'dispatch_io': dispatch_io}
        finally:
            client.close()
            fake.ocisti()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('path', type=Path)
    parser.add_argument('day')
    parser.add_argument('task_ids', nargs='+')
    parser.add_argument('--disabled', action='store_true')
    parser.add_argument('--clock-utc')
    arguments = parser.parse_args()
    print(json.dumps(run(arguments.path, arguments.day, arguments.task_ids,
                         arguments.disabled, arguments.clock_utc)))
