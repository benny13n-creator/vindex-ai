import asyncio,copy
from tests.test_osb002_solo_tok import solo
from tests.beni_night.support import reaper_filters

def test_real_reaper_keeps_office_rows_and_retries_only_eligible_legacy_job(solo,monkeypatch):
    _,db=solo;reaper_filters(monkeypatch)
    from shared.intake_queue import reap_stale_jobs
    rows=[dict(id='legacy-stale',status='extracting',claimed_at='2000-01-01T00:00:00+00:00',storage_path='uid-A/source',attempts=0,max_attempts=2),dict(id='office-stale',status='extracting',claimed_at='2000-01-01T00:00:00+00:00',storage_path='beni-office/instance/source',attempts=0,max_attempts=2)]
    db.tabele['intake_jobs']=copy.deepcopy(rows)
    assert asyncio.run(reap_stale_jobs(300))==1
    assert db.tabele['intake_jobs'][0]['attempts']==1
    assert db.tabele['intake_jobs'][1]==rows[1]
