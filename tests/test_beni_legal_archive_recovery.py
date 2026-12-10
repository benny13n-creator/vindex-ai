"""Independent synthetic issue inventory; actual SQLite and fresh killed processes."""
from contextlib import closing
from datetime import date
import json,os,sqlite3,subprocess,sys,time
from pathlib import Path
import pytest
from shared.beni_legal_coverage import Coverage,LegalCoverageLedger
from tests.beni_night.paths import session_root

# Frozen expectations authored independently of the byte-producing fixture below.
CATALOG={'day':'2030-03-15','issues':[
    {'id':'101','sha256':'906a4cebc47fd6db8363f2b253b6c9cd344e8b3770b58af8812afc39382a9830'},
    {'id':'102','sha256':'dc3d0c38a9a9920fd37f5acabd7fc6c9127e4b648ca76e5d54c2f1f120a2ea07'},
]}
DAY=date(2030,3,15)


def inputs(folder):
    folder.mkdir()
    (folder/'expected.json').write_text(json.dumps(CATALOG))
    (folder/'101.txt').write_bytes(b'SYNTHETIC issue 101. New review requirement version 1.')
    (folder/'102.txt').write_bytes(b'SYNTHETIC issue 102. Supplement source version 1.')


def command(folder,*extra):
    return [sys.executable,'-X','utf8','-m','tests.beni_night.s11_recovery_worker',str(folder),*extra]


def resumed(folder):
    return json.loads(subprocess.check_output(command(folder),text=True,encoding='utf-8',timeout=20))


def test_two_issues_same_day_resume_only_missing_issue_after_killed_process(tmp_path):
    folder=tmp_path/'archive';inputs(folder)
    with (folder/'worker.log').open('wb') as log:
        first=subprocess.Popen(command(folder,'--pause-first'),stdout=log,stderr=log)
        try:
            until=time.monotonic()+15
            while not (folder/'first-committed.json').exists():
                assert first.poll() is None,(folder/'worker.log').read_text()
                assert time.monotonic()<until,'FIRST_ARCHIVE_COMMIT_NOT_OBSERVED'
                time.sleep(.05)
            marker=json.loads((folder/'first-committed.json').read_text())
            assert marker['source_id']=='101'
            ledger=LegalCoverageLedger(folder/'ledger.sqlite')
            assert ledger.coverage(DAY,DAY)==Coverage(None,((DAY,DAY),))
            with closing(sqlite3.connect(folder/'ledger.sqlite')) as observer:
                assert observer.execute('SELECT source_id FROM public_law_notice').fetchall()==[('101',)]
            first.kill();first.wait(timeout=5)
        finally:
            if first.poll() is None:first.kill();first.wait(timeout=5)
    after=resumed(folder);replay=resumed(folder)
    assert after['pid']!=marker['pid'] and after['requested']==['102']
    assert after['status']=='COMPLETE' and after['source_ids']==['101','102']
    assert after['through']=='2030-03-15' and after['gaps']==[]
    assert replay['requested']==[] and replay['source_ids']==after['source_ids']
    with closing(sqlite3.connect(folder/'transport.sqlite')) as witness:
        assert witness.execute('SELECT source_id FROM calls ORDER BY rowid').fetchall()==[('101',),('102',)]
    assert after['network']['unexpected_outbound_attempts']==replay['network']['unexpected_outbound_attempts']==0
    output=session_root()/'evidence'/os.environ.get('BENI_NIGHT_PROOF_LABEL','archive-recovery')
    output.mkdir(parents=True,exist_ok=True)
    (output/'archive-restart.json').write_text(json.dumps({'expected':CATALOG,'first_committed':marker,
        'before_kill':{'source_ids':['101'],'through':None,'gap':'2030-03-15'},
        'after_restart':after,'after_replay':replay,'status':'PASS'},indent=2)+'\n')


def test_absent_inventory_is_incomplete_not_an_empty_day(tmp_path):
    folder=tmp_path/'missing';inputs(folder);(folder/'expected.json').write_text('null')
    result=resumed(folder)
    assert result['status']=='INCOMPLETE_NO_INVENTORY' and result['requested']==[]
    assert LegalCoverageLedger(folder/'ledger.sqlite').coverage(DAY,DAY)==Coverage(None,((DAY,DAY),))
    assert not (folder/'transport.sqlite').exists()


def test_equal_count_wrong_source_cannot_close_day(tmp_path):
    folder=tmp_path/'wrong';inputs(folder)
    (folder/'102.txt').write_bytes(b'SYNTHETIC replacement with the same item count, wrong identity.')
    result=subprocess.run(command(folder),capture_output=True,text=True,encoding='utf-8',timeout=20)
    assert result.returncode!=0 and 'ARCHIVE_SOURCE_FINGERPRINT_MISMATCH' in result.stderr
    assert LegalCoverageLedger(folder/'ledger.sqlite').coverage(DAY,DAY)==Coverage(None,((DAY,DAY),))
