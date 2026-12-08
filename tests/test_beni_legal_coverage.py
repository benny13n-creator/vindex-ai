from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date
import sqlite3
from urllib.error import URLError

import pytest

from shared.beni_legal_coverage import ArchiveInventory, Coverage, LegalCoverageLedger
from shared.beni_legal_feed import read_law_feed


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
    ledger = LegalCoverageLedger(tmp_path / "law.sqlite")
    manifest = inventory(2, "a")
    assert ledger.accept_archive_day(manifest, xml(day(2), "a"))
    assert ledger.coverage(day(2), day(2)).through == day(2)
    assert ledger.observe(xml(day(2), "unlisted")) == 1
    assert ledger.coverage(day(2), day(2)) == Coverage(None, ((day(2), day(2)),))
    assert not ledger.accept_archive_day(manifest, xml(day(2), "a"))
    with pytest.raises(ValueError, match="different archive inventory"):
        ledger.accept_archive_day(inventory(2, "a", "unlisted"), xml(day(2), "a", "unlisted"))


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
