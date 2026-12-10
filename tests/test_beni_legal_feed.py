from datetime import date
from urllib.error import URLError

import pytest

from shared.beni_legal_feed import MAX_RSS_BYTES, read_law_feed


def notice(n, published="2026-12-07", *, suffix="", link=None, title=None):
    link = link or f"https://www.pravno-informacioni-sistem.rs/eli/{n}"
    title = title or f"Sintetička objava {n}"
    return f"""
      <item><guid>{n}</guid><title>{title}</title><link>{link}</link>
      <pubDate>{published}</pubDate><description>{suffix}</description></item>"""


def snapshot(*items):
    return ("<rss version='2.0'><channel>" + "".join(items) + "</channel></rss>").encode()


def test_sixty_one_and_replayed_deliveries_have_no_silent_fifty_item_limit():
    batch = [notice(i) for i in range(61)]
    result = read_law_feed(lambda: snapshot(*batch, batch[1], batch[5], batch[51]))
    assert (result.status, result.seen, result.duplicates, len(result.notices)) == ("ok", 64, 3, 61)
    assert len({x.snapshot_hash for x in result.notices}) == 61
    repeated = read_law_feed(lambda: snapshot(*reversed(batch)))
    assert {x.snapshot_hash for x in result.notices} == {x.snapshot_hash for x in repeated.notices}


def test_empty_is_distinct_from_outage_and_broken_payload():
    def outage():
        raise URLError("synthetic outage")
    failed = read_law_feed(outage)
    assert (failed.status, failed.reason, failed.seen) == ("unavailable", "source_unavailable", 0)
    empty = read_law_feed(lambda: snapshot())
    assert (empty.status, empty.reason, empty.seen, empty.notices) == ("empty", "", 0, ())
    for body in (b"<html>error</html>", b"<rss><channel>", b"<rss/>",
                 b"<rss><channel/><item/></rss>"):
        assert read_law_feed(lambda: body).status == "invalid"


def test_unknown_dates_are_reported_never_replaced_by_today():
    result = read_law_feed(lambda: snapshot(
        notice(0, ""), notice(1, "2026-02-30"), notice(2, "Mon, 07 Dec 2026 23:55:00 GMT")
    ))
    assert result.status == "partial"
    assert result.issues == ((1, "unverified_publication_date"), (2, "unverified_publication_date"))
    assert [n.published_on for n in result.notices] == [date(2026, 12, 7)]


def test_same_identity_with_changed_content_is_not_silently_deduplicated():
    result = read_law_feed(lambda: snapshot(notice(7, suffix="prva"), notice(7, suffix="ispravka")))
    assert len(result.notices) == 2
    a, b = result.notices
    assert a.source_id == b.source_id
    assert a.snapshot_hash != b.snapshot_hash


def test_unapproved_links_do_not_become_items():
    result = read_law_feed(lambda: snapshot(
        notice(0, link="https://pravno-informacioni-sistem.rs.example.test/eli/0"),
        notice(1, link="https://name@pravno-informacioni-sistem.rs/eli/1"),
        notice(2, link="http://pravno-informacioni-sistem.rs/eli/2"),
    ))
    assert result.status == "partial" and not result.notices
    assert all(reason == "unapproved_source_link" for _, reason in result.issues)


@pytest.mark.parametrize(("body", "reason"), [
    (b"<rss><channel>", "invalid_xml"),
    (b"<rss><channel>\xff</channel></rss>", "invalid_xml"),
    (b"<!DOCTYPE rss><rss><channel/></rss>", "forbidden_xml_declaration"),
    (b" " * (MAX_RSS_BYTES + 1), "invalid_feed_size"),
], ids=["malformed-xml", "malformed-utf8", "harmless-dtd", "over-2mib"])
def test_payload_limit_and_declaration_rejection(body, reason):
    result = read_law_feed(lambda: body)
    assert (result.status, result.reason) == ("invalid", reason)
    assert result.seen == 0 and result.notices == ()


def test_size_limit_precedes_strict_decoding_and_parser(monkeypatch):
    from shared import beni_legal_feed

    def unexpected_parser(*args, **kwargs):
        pytest.fail("Oversized input reached the XML parser")

    monkeypatch.setattr(beni_legal_feed.ElementTree, "fromstring", unexpected_parser)
    result = read_law_feed(lambda: b"\xff" * (MAX_RSS_BYTES + 1))
    assert (result.status, result.reason) == ("invalid", "invalid_feed_size")


def test_xml_namespaces_and_escaped_title_preserve_publication_content():
    raw = snapshot(notice(4, title="A &amp; B")).replace(b"<rss ", b"<rss xmlns='urn:sample' ")
    result = read_law_feed(lambda: raw)
    assert (result.status, result.seen, result.duplicates, result.issues) == ("ok", 1, 0, ())
    assert result.notices[0].title == "A & B"
    assert result.notices[0].published_on == date(2026, 12, 7)


def test_partial_items_are_accounted_for_without_hiding_the_rest():
    item = notice(2).replace("</title>", "</title><title>Konflikt</title>")
    same = notice(3)
    result = read_law_feed(lambda: snapshot(notice(1), item, same, same, notice(4, "nepoznat")))
    assert result.status == "partial"
    assert (result.seen, len(result.notices), result.duplicates, len(result.issues)) == (5, 2, 1, 2)
    assert result.seen == len(result.notices) + result.duplicates + len(result.issues)
    assert result.issues == ((2, "ambiguous_fields"), (5, "unverified_publication_date"))
