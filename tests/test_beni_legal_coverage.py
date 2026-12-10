from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from urllib.error import URLError

import pytest

from shared.beni_legal_coverage import ArchiveInventory, Coverage, LegalCoverageLedger
from shared.beni_legal_feed import FeedResult, LawNotice, read_law_feed


def xml(day, *ids):
    rows = "".join(
        f"<item><guid>{i}</guid><title>Notice {i}</title>"
        f"<link>https://www.pravno-informacioni-sistem.rs/eli/{i}</link>"
        f"<pubDate>{day}</pubDate></item>" for i in ids
    )
    return read_law_feed(lambda: f"<rss><channel>{rows}</channel></rss>".encode())


def day(n):
    return date(2026, 12, n)


def inventory(n, *ids):
    result = xml(day(n), *ids)
    return ArchiveInventory(day(n), f"synthetic-archive/{n}",
                            frozenset(x.snapshot_hash for x in result.notices))


def no_source():
    raise URLError("synthetic interruption")


def test_outage_gap_survives_restart_and_verified_backfill_closes_it(tmp_path):
    path = tmp_path / "law.sqlite"
    ledger = LegalCoverageLedger(path)
    assert ledger.accept_archive_day(inventory(1, "a"), xml(day(1), "a"))
    assert ledger.observe(read_law_feed(no_source)) == 0
    assert ledger.observe(xml(day(3), "c")) == 1
    assert ledger.accept_archive_day(inventory(3, "c"), xml(day(3), "c"))
    assert ledger.coverage(day(1), day(3)) == Coverage(day(1), ((day(2), day(2)),))
    del ledger
    resumed = LegalCoverageLedger(path)
    assert resumed.coverage(day(1), day(3)) == Coverage(day(1), ((day(2), day(2)),))
    assert resumed.accept_archive_day(inventory(2, "b"), xml(day(2), "b"))
    assert resumed.coverage(day(1), day(3)) == Coverage(day(3), ())
    assert resumed.observe(xml(day(2), "b")) == 0


def test_empty_rss_never_certifies_an_empty_day(tmp_path):
    ledger = LegalCoverageLedger(tmp_path / "law.sqlite")
    assert ledger.observe(xml(day(2))) == 0
    assert ledger.coverage(day(2), day(2)) == Coverage(None, ((day(2), day(2)),))
    assert ledger.accept_archive_day(inventory(2), xml(day(2)))
    assert ledger.coverage(day(2), day(2)) == Coverage(day(2), ())


def test_archive_does_not_advance_for_wrong_date_partial_or_missing_item(tmp_path):
    ledger = LegalCoverageLedger(tmp_path / "law.sqlite")
    manifest = inventory(2, "a", "b")
    assert not ledger.accept_archive_day(manifest, xml(day(2), "a"))
    assert not ledger.accept_archive_day(manifest, xml(day(3), "a", "b"))
    partial = xml("nepoznat", "a", "b")
    assert not ledger.accept_archive_day(manifest, partial)
    assert ledger.coverage(day(2), day(2)).through is None


def test_extra_notice_reopens_previously_covered_day(tmp_path):
    path = tmp_path / "law.sqlite"
    ledger = LegalCoverageLedger(path)
    manifest = inventory(2, "a")
    assert ledger.accept_archive_day(manifest, xml(day(2), "a"))
    assert ledger.coverage(day(2), day(2)).through == day(2)
    assert ledger.observe(xml(day(2), "unlisted")) == 1
    assert ledger.coverage(day(2), day(2)) == Coverage(None, ((day(2), day(2)),))
    assert not ledger.accept_archive_day(manifest, xml(day(2), "a"))
    # Conflict is now committed rather than raised and rolled back; the gap remains.
    assert ledger.accept_archive_day(inventory(2, "a", "unlisted"), xml(day(2), "a", "unlisted")) is False
    assert LegalCoverageLedger(path).coverage(day(2), day(2)) == Coverage(None, ((day(2), day(2)),))


def test_write_failure_has_no_partial_publication_or_false_coverage(tmp_path):
    path = tmp_path / "law.sqlite"
    ledger = LegalCoverageLedger(path)
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute(
            "CREATE TRIGGER fail_write BEFORE INSERT ON public_law_archive_item "
            "BEGIN SELECT RAISE(ABORT, 'synthetic write failure'); END"
        )
    with pytest.raises(sqlite3.IntegrityError, match="synthetic write failure"):
        ledger.accept_archive_day(inventory(2, "a"), xml(day(2), "a"))
    assert ledger.coverage(day(2), day(2)).through is None
    assert ledger.observe(xml(day(2), "a")) == 1  # source insert also rolled back


def test_replay_and_parallel_workers_keep_one_publication_per_fingerprint(tmp_path):
    path = tmp_path / "law.sqlite"
    ledger = LegalCoverageLedger(path)
    result = xml(day(2), "a", "b")
    with ThreadPoolExecutor(2) as workers:
        writes = list(workers.map(lambda _: LegalCoverageLedger(path).observe(result), range(2)))
    assert sorted(writes) == [0, 2]
    manifest = inventory(2, "a", "b")
    assert ledger.accept_archive_day(manifest, result)
    assert ledger.accept_archive_day(manifest, result)
    assert ledger.coverage(day(2), day(2)).gaps == ()


def test_reports_multiple_inclusive_gaps_and_rejects_reversed_window(tmp_path):
    ledger = LegalCoverageLedger(tmp_path / "law.sqlite")
    assert ledger.accept_archive_day(inventory(3), xml(day(3)))
    assert ledger.accept_archive_day(inventory(5), xml(day(5)))
    assert ledger.coverage(day(1), day(7)) == Coverage(
        None, ((day(1), day(2)), (day(4), day(4)), (day(6), day(7))))
    with pytest.raises(ValueError, match="must not precede"):
        ledger.coverage(day(7), day(1))


def archive_only(labels, evidence):
    # Frozen synthetic identities; neither expectations nor inventory use the RSS parser.
    fingerprints = {label: hashlib.sha256(('SYNTHETIC ' + label).encode()).hexdigest()
                    for label in labels}
    result = FeedResult('ok' if labels else 'empty', tuple(
        LawNotice(label, 'https://www.pravno-informacioni-sistem.rs/synthetic/' + label,
                  day(2), 'SYNTHETIC ' + label, fingerprints[label]) for label in labels), len(labels))
    return ArchiveInventory(day(2), evidence, frozenset(fingerprints.values())), result


def archive_state_in_new_process(path):
    script = """
import json, os, sqlite3, sys
from contextlib import closing
from pathlib import Path
from datetime import date
sys.path.insert(0, sys.argv[2])
from tests.beni_night import offline
from shared.beni_legal_coverage import LegalCoverageLedger
ledger = LegalCoverageLedger(Path(sys.argv[1]))
coverage = ledger.coverage(date(2026, 12, 1), date(2026, 12, 3))
with closing(sqlite3.connect(sys.argv[1])) as db:
    conflicts = db.execute('SELECT evidence_id, fingerprints, reason FROM public_law_archive_conflict').fetchall()
print(json.dumps(dict(pid=os.getpid(), through=str(coverage.through),
    gaps=[[str(a), str(b)] for a, b in coverage.gaps], conflicts=conflicts,
    network=offline.snapshot())))
"""
    return json.loads(subprocess.check_output(
        [sys.executable, '-c', script, str(path), str(Path(__file__).resolve().parents[1])],
        text=True, encoding='utf-8', timeout=30))


@pytest.mark.parametrize(('initial', 'changed'), [
    (('A',), ('A', 'B')), (('A', 'B'), ('A',)), (('A',), ('B',)), (('A',), ()),
], ids=['expanded', 'reduced', 'replacement', 'withdrawn-to-empty'])
def test_archive_only_change_opens_persistent_gap_without_replacing_history(tmp_path, initial, changed):
    path = tmp_path / 'archive-change.sqlite'
    ledger = LegalCoverageLedger(path)
    for n in (1, 3):
        assert ledger.accept_archive_day(inventory(n), xml(day(n)))
    prior, prior_body = archive_only(initial, 'synthetic/prior')
    incoming, body = archive_only(changed, 'synthetic/changed')
    assert ledger.accept_archive_day(prior, prior_body)
    assert ledger.coverage(day(1), day(3)) == Coverage(day(3), ())
    # Deliberately no observe(): the archive delivery itself must invalidate coverage.
    assert ledger.accept_archive_day(incoming, body) is False
    expected = Coverage(day(1), ((day(2), day(2)),))
    assert ledger.coverage(day(1), day(3)) == expected
    # Neither replaying the old certificate nor the changed candidate resolves a conflict.
    assert ledger.accept_archive_day(prior, prior_body) is False
    assert ledger.accept_archive_day(incoming, body) is False
    with closing(sqlite3.connect(path)) as db:
        assert db.execute('SELECT evidence_id FROM public_law_archive_day WHERE day = ?',
                          (day(2).toordinal(),)).fetchone() == ('synthetic/prior',)
        assert {r[0] for r in db.execute('SELECT fingerprint FROM public_law_archive_item WHERE day = ?',
                                       (day(2).toordinal(),))} == prior.fingerprints
        assert {r[0] for r in db.execute('SELECT source_id FROM public_law_notice')} == set(initial) | set(changed)
    restarted = archive_state_in_new_process(path)
    assert restarted['pid'] != os.getpid()
    assert restarted['through'] == '2026-12-01'
    assert restarted['gaps'] == [['2026-12-02', '2026-12-02']]
    assert restarted['conflicts'] == [['synthetic/changed', json.dumps(sorted(incoming.fingerprints)),
                                       'archive_inventory_changed']]
    assert restarted['network']['unexpected_outbound_attempts'] == 0
    assert restarted['network']['external_connections_permitted'] == 0


def test_changed_archive_inventory_with_unavailable_body_does_not_keep_old_confirmation(tmp_path):
    path = tmp_path / 'incomplete.sqlite'
    ledger = LegalCoverageLedger(path)
    prior, body = archive_only(('A',), 'synthetic/prior')
    changed, _ = archive_only(('A', 'B'), 'synthetic/changed')
    assert ledger.accept_archive_day(prior, body)
    assert ledger.accept_archive_day(changed, FeedResult('unavailable', reason='source_unavailable')) is False
    assert LegalCoverageLedger(path).coverage(day(2), day(2)) == Coverage(None, ((day(2), day(2)),))
    with closing(sqlite3.connect(path)) as db:
        assert db.execute('SELECT source_id FROM public_law_notice').fetchall() == [('A',)]


def test_archive_conflict_write_failure_is_atomic_and_safe_to_retry(tmp_path):
    path = tmp_path / 'conflict-failure.sqlite'
    ledger = LegalCoverageLedger(path)
    prior, prior_body = archive_only(('A',), 'synthetic/prior')
    incoming, body = archive_only(('A', 'B'), 'synthetic/changed')
    assert ledger.accept_archive_day(prior, prior_body)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TRIGGER fail_conflict BEFORE INSERT ON public_law_archive_conflict "
                   "BEGIN SELECT RAISE(ABORT, 'synthetic conflict write failure'); END")
    with pytest.raises(sqlite3.IntegrityError, match='synthetic conflict write failure'):
        ledger.accept_archive_day(incoming, body)
    with closing(sqlite3.connect(path)) as db, db:
        assert db.execute('SELECT source_id FROM public_law_notice').fetchall() == [('A',)]
        assert db.execute('SELECT * FROM public_law_archive_conflict').fetchall() == []
        db.execute('DROP TRIGGER fail_conflict')
    assert ledger.accept_archive_day(incoming, body) is False
    assert LegalCoverageLedger(path).coverage(day(2), day(2)).through is None


def test_replaying_unchanged_archive_keeps_coverage_without_a_conflict(tmp_path):
    path = tmp_path / 'same.sqlite'
    ledger = LegalCoverageLedger(path)
    original, body = archive_only(('A', 'B'), 'synthetic/prior')
    replay, _ = archive_only(('A', 'B'), 'synthetic/replay')
    assert ledger.accept_archive_day(original, body)
    assert ledger.accept_archive_day(replay, body)
    assert LegalCoverageLedger(path).coverage(day(2), day(2)) == Coverage(day(2), ())
    with closing(sqlite3.connect(path)) as db:
        assert db.execute('SELECT COUNT(*) FROM public_law_archive_conflict').fetchone()[0] == 0


def test_existing_development_ledger_retains_all_prior_rows_when_conflict_table_is_added(tmp_path):
    path = tmp_path / 'existing.sqlite'
    ledger = LegalCoverageLedger(path)
    original, body = archive_only(('A',), 'synthetic/prior')
    assert ledger.accept_archive_day(original, body)
    tables = ('public_law_notice', 'public_law_archive_day', 'public_law_archive_item')
    with closing(sqlite3.connect(path)) as db, db:
        # An empty additive table can be omitted to reproduce the predecessor schema.
        db.execute('DROP TABLE public_law_archive_conflict')
        before = {table: db.execute('SELECT * FROM ' + table).fetchall() for table in tables}
    restarted = LegalCoverageLedger(path)
    assert restarted.coverage(day(2), day(2)) == Coverage(day(2), ())
    with closing(sqlite3.connect(path)) as db:
        assert {table: db.execute('SELECT * FROM ' + table).fetchall() for table in tables} == before
    incoming, changed = archive_only(('B',), 'synthetic/changed')
    assert restarted.accept_archive_day(incoming, changed) is False
    assert LegalCoverageLedger(path).coverage(day(2), day(2)).through is None


def test_concurrent_archive_change_replay_records_one_conflict_and_keeps_the_gap(tmp_path):
    path = tmp_path / 'concurrent.sqlite'
    ledger = LegalCoverageLedger(path)
    prior, prior_body = archive_only(('A',), 'synthetic/prior')
    incoming, changed = archive_only(('A', 'B'), 'synthetic/changed')
    assert ledger.accept_archive_day(prior, prior_body)
    with ThreadPoolExecutor(2) as workers:
        outcomes = list(workers.map(
            lambda _: LegalCoverageLedger(path).accept_archive_day(incoming, changed), range(2)))
    assert outcomes == [False, False]
    assert LegalCoverageLedger(path).coverage(day(2), day(2)).through is None
    with closing(sqlite3.connect(path)) as db:
        assert db.execute('SELECT COUNT(*) FROM public_law_archive_conflict').fetchone()[0] == 1
        assert db.execute('SELECT COUNT(*) FROM public_law_notice').fetchone()[0] == 2
