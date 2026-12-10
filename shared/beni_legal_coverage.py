"""S11 SQLite development ledger for public law notices, not a production migration."""
from __future__ import annotations

import json
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from shared.beni_legal_feed import FeedResult, LawNotice

_HASH = re.compile(r"[a-f0-9]{64}")
_SCHEMA = """
CREATE TABLE IF NOT EXISTS public_law_notice (
    fingerprint TEXT PRIMARY KEY,
    source_id TEXT NOT NULL,
    source_url TEXT NOT NULL,
    day INTEGER NOT NULL,
    title TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS public_law_notice_by_day ON public_law_notice(day);
CREATE TABLE IF NOT EXISTS public_law_archive_day (
    day INTEGER PRIMARY KEY,
    evidence_id TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS public_law_archive_item (
    day INTEGER NOT NULL,
    fingerprint TEXT NOT NULL,
    PRIMARY KEY (day, fingerprint),
    FOREIGN KEY (day) REFERENCES public_law_archive_day(day),
    FOREIGN KEY (fingerprint) REFERENCES public_law_notice(fingerprint)
);
CREATE TABLE IF NOT EXISTS public_law_archive_conflict (
    day INTEGER NOT NULL,
    evidence_id TEXT NOT NULL,
    fingerprints TEXT NOT NULL,
    reason TEXT NOT NULL,
    PRIMARY KEY (day, evidence_id, fingerprints),
    FOREIGN KEY (day) REFERENCES public_law_archive_day(day)
);
"""


@dataclass(frozen=True)
class ArchiveInventory:
    """Expected set from an independently established archive day.

    This boundary checks set equality and persistence, not source authenticity.
    The archive adapter must establish provenance before constructing this value.
    """
    day: date
    evidence_id: str
    fingerprints: frozenset[str]


@dataclass(frozen=True)
class Coverage:
    through: date | None
    gaps: tuple[tuple[date, date], ...]


class LegalCoverageLedger:
    def __init__(self, path: Path) -> None:
        self._path = path
        with closing(self._connect()) as db, db:
            db.executescript(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self._path, timeout=5)
        db.execute("PRAGMA foreign_keys = ON")
        return db

    @staticmethod
    def _record(db: sqlite3.Connection, result: FeedResult) -> int:
        changed = 0
        for notice in result.notices:
            if not _HASH.fullmatch(notice.snapshot_hash):
                raise ValueError("Malformed notice fingerprint")
            row = (notice.snapshot_hash, notice.source_id, notice.source_url,
                   notice.published_on.toordinal(), notice.title)
            changed += db.execute(
                "INSERT INTO public_law_notice VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(fingerprint) DO NOTHING", row,
            ).rowcount
            existing = db.execute(
                "SELECT * FROM public_law_notice WHERE fingerprint = ?", (notice.snapshot_hash,)
            ).fetchone()
            if existing != row:
                raise ValueError("Conflicting data for the same notice fingerprint")
        return changed

    def observe(self, result: FeedResult) -> int:
        """Retain admitted notices (including partial RSS), but certify no dates."""
        if result.status not in ("ok", "partial"):
            return 0
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            return self._record(db, result)

    def archive_items(self, inventory: ArchiveInventory) -> tuple[LawNotice, ...]:
        """Read admitted members of an expected inventory for bounded recovery.

        This is cache readback, not a completeness certificate or an access grant
        to an official source. Missing members must still be obtained and verified.
        """
        if not inventory.evidence_id.strip() or any(not _HASH.fullmatch(h) for h in inventory.fingerprints):
            raise ValueError("An archive inventory must have valid evidence and fingerprints")
        with closing(self._connect()) as db:
            rows = db.execute("SELECT fingerprint, source_id, source_url, day, title "
                              "FROM public_law_notice WHERE day = ? ORDER BY fingerprint",
                              (inventory.day.toordinal(),)).fetchall()
        return tuple(LawNotice(sid, url, date.fromordinal(day), title, fingerprint)
                     for fingerprint, sid, url, day, title in rows if fingerprint in inventory.fingerprints)

    def accept_archive_day(self, inventory: ArchiveInventory, result: FeedResult) -> bool:
        """Atomically record one day whose complete inventory matches readback.

        Returns False for a missing/incomplete archive body or count/set mismatch.
        A changed inventory is retained as an unresolved conflict, even if its
        body is unavailable. Old evidence is preserved; replay cannot reconcile it.
        """
        if not inventory.evidence_id.strip() or any(not _HASH.fullmatch(h) for h in inventory.fingerprints):
            raise ValueError("An archive inventory must have valid evidence and fingerprints")
        body_matches = (result.status == ("ok" if inventory.fingerprints else "empty")
                        and not result.issues
                        and all(n.published_on == inventory.day for n in result.notices)
                        and {n.snapshot_hash for n in result.notices} == inventory.fingerprints)
        day = inventory.day.toordinal()
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute("SELECT evidence_id FROM public_law_archive_day WHERE day = ?", (day,)).fetchone()
            if prior:
                fingerprints = {r[0] for r in db.execute(
                    "SELECT fingerprint FROM public_law_archive_item WHERE day = ?", (day,)
                )}
                if fingerprints != inventory.fingerprints:
                    if body_matches:
                        self._record(db, result)
                    db.execute(
                        "INSERT INTO public_law_archive_conflict VALUES (?, ?, ?, ?) "
                        "ON CONFLICT(day, evidence_id, fingerprints) DO NOTHING",
                        (day, inventory.evidence_id, json.dumps(sorted(inventory.fingerprints)),
                         "archive_inventory_changed"),
                    )
                    return False
                if db.execute("SELECT 1 FROM public_law_archive_conflict WHERE day = ?", (day,)).fetchone():
                    return False
            if not body_matches:
                return False
            self._record(db, result)
            # Previously observed notices outside the declared inventory are evidence
            # of an unresolved discrepancy, not something to quietly drop.
            observed = {r[0] for r in db.execute(
                "SELECT fingerprint FROM public_law_notice WHERE day = ?", (day,)
            )}
            if observed != inventory.fingerprints:
                db.rollback()
                return False
            if prior:
                return True
            db.execute("INSERT INTO public_law_archive_day VALUES (?, ?)", (day, inventory.evidence_id))
            db.executemany("INSERT INTO public_law_archive_item VALUES (?, ?)",
                           ((day, h) for h in sorted(inventory.fingerprints)))
        return True

    def coverage(self, start: date, end: date) -> Coverage:
        """Return verified contiguous coverage and inclusive gap intervals."""
        if end < start:
            raise ValueError("Coverage end must not precede start")
        first, last = start.toordinal(), end.toordinal()
        with closing(self._connect()) as db:
            certified = db.execute(
                """SELECT d.day FROM public_law_archive_day d
                   WHERE d.day BETWEEN ? AND ? AND NOT EXISTS (
                      SELECT 1 FROM public_law_archive_conflict c WHERE c.day = d.day
                   ) AND NOT EXISTS (
                      SELECT 1 FROM public_law_notice n WHERE n.day = d.day
                      AND NOT EXISTS (
                        SELECT 1 FROM public_law_archive_item a
                        WHERE a.day = d.day AND a.fingerprint = n.fingerprint
                      )
                   ) ORDER BY d.day""",
                (first, last),
            ).fetchall()
        gaps: list[tuple[date, date]] = []
        next_day = first
        for day, in certified:
            if day > next_day:
                gaps.append((date.fromordinal(next_day), date.fromordinal(day - 1)))
            next_day = day + 1
        if next_day <= last:
            gaps.append((date.fromordinal(next_day), end))
        through = (gaps[0][0].toordinal() - 1) if gaps else last
        return Coverage(date.fromordinal(through) if through >= first else None, tuple(gaps))
