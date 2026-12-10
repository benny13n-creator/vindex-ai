"""S11 public legal feed admission. No case access, scheduling, storage or model calls."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import date
from email.utils import parsedate_to_datetime
from typing import Callable, Literal
from urllib.parse import urlsplit
from xml.etree.ElementTree import Element, ParseError

from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException

MAX_RSS_BYTES = 2 * 1024 * 1024
OFFICIAL_HOSTS = frozenset(("pravno-informacioni-sistem.rs", "www.pravno-informacioni-sistem.rs"))


@dataclass(frozen=True)
class LawNotice:
    source_id: str
    source_url: str
    published_on: date
    title: str
    snapshot_hash: str


@dataclass(frozen=True)
class FeedResult:
    status: Literal["ok", "empty", "unavailable", "invalid", "partial"]
    notices: tuple[LawNotice, ...] = ()
    seen: int = 0
    duplicates: int = 0
    issues: tuple[tuple[int, str], ...] = ()
    reason: str = ""


def _published(value: str) -> date:
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return date.fromisoformat(value)
    parsed = parsedate_to_datetime(value)
    if parsed.tzinfo is None:
        raise ValueError("Missing publication offset")
    # Keep the source's published calendar day, not the collector's clock.
    return parsed.date()


def _tag(value: str) -> str:
    return value.rsplit("}", 1)[-1]


def _fields(item: Element) -> dict[str, str]:
    fields: dict[str, str] = {}
    for child in item:
        key = _tag(child.tag)
        if key in {"title", "link", "guid", "pubDate", "description"}:
            if key in fields:
                raise ValueError("Ambiguous feed field")
            fields[key] = (child.text or "").strip()
    return fields


def read_law_feed(load: Callable[[], bytes]) -> FeedResult:
    """Classify one RSS snapshot; never claim completeness beyond that snapshot.

    A caller supplies a bounded public feed loader; this module cannot request
    URLs in feed items, access matters, or persist effects. A notice hash is a
    transport fingerprint, not a paragraph-version or legal-applicability proof.
    """
    try:
        raw = load()
    except OSError:
        return FeedResult("unavailable", reason="source_unavailable")
    if not isinstance(raw, bytes) or not raw or len(raw) > MAX_RSS_BYTES:
        return FeedResult("invalid", reason="invalid_feed_size")
    try:
        # Only the selected feed's UTF-8 contract is accepted; no DTD/entity expansion.
        xml = raw.decode("utf-8-sig", errors="strict")
        root = ElementTree.fromstring(xml, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    except DefusedXmlException:
        return FeedResult("invalid", reason="forbidden_xml_declaration")
    except (UnicodeError, ParseError):
        return FeedResult("invalid", reason="invalid_xml")
    channels = [c for c in root if _tag(c.tag) == "channel"]
    if _tag(root.tag) != "rss" or len(channels) != 1:
        return FeedResult("invalid", reason="unexpected_feed_shape")
    if any(_tag(item.tag) == "item" for item in root):
        return FeedResult("invalid", reason="unexpected_feed_shape")
    items = [item for item in channels[0] if _tag(item.tag) == "item"]
    if not items:
        return FeedResult("empty")
    unique: dict[str, LawNotice] = {}
    issues: list[tuple[int, str]] = []
    duplicates = 0
    for position, item in enumerate(items, 1):
        try:
            fields = _fields(item)
        except ValueError:
            issues.append((position, "ambiguous_fields"))
            continue
        title = fields.get("title", "")
        link = fields.get("link", "")
        if not title or not link:
            issues.append((position, "missing_title_or_link"))
            continue
        try:
            u = urlsplit(link)
            allowed = (u.scheme == "https" and u.hostname in OFFICIAL_HOSTS
                       and u.port in (None, 443) and u.username is None
                       and u.password is None and bool(u.path.strip("/")))
        except ValueError:
            allowed = False
        if not allowed:
            issues.append((position, "unapproved_source_link"))
            continue
        try:
            published = _published(fields.get("pubDate", ""))
        except (TypeError, ValueError, OverflowError):
            issues.append((position, "unverified_publication_date"))
            continue
        source_id = fields.get("guid") or link
        canonical = json.dumps(
            (source_id, link, published.isoformat(), title, fields.get("description", "")),
            ensure_ascii=False, separators=(",", ":"),
        ).encode("utf-8")
        snapshot_hash = hashlib.sha256(canonical).hexdigest()
        if snapshot_hash in unique:
            duplicates += 1
            continue
        unique[snapshot_hash] = LawNotice(source_id, link, published, title, snapshot_hash)
    return FeedResult("partial" if issues else "ok", tuple(unique.values()), len(items),
                      duplicates, tuple(issues))
