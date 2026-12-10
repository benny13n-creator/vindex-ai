# -*- coding: utf-8 -*-
"""
Program Intake Sprint 001 (2026-08-04) — regression tests for Pipeline A
(api.py::predmet_upload_auto_analyze) now preserving the original uploaded
file in Supabase Storage.

Before this fix: the endpoint wrote raw bytes to a tempfile purely so OCR
could read them, deleted it in a finally block, and stored a
"session/{session_id}" label in predmet_dokumenti.storage_path that never
pointed to any real object — the original document (scanned image, signed
PDF) was unrecoverable once the request completed. This is a direct
instance of the mission's explicitly forbidden "dokument može nestati"
(document can disappear) condition.

Covers:
1. A successful upload now encrypts the raw bytes (reusing routers/
   smart_intake.py::_encrypt, the same AES-GCM pattern as the Klijenti
   Trezor) and uploads them to the intake-dokumenti bucket; storage_path
   in the predmet_dokumenti insert reflects the real, dereferencable key.
2. Storage rejection or an ambiguous timeout aborts with 503 before OCR,
   indexing, document-row insertion or billing. Only this request's unique
   storage key is eligible for compensating cleanup. Cleanup failure must
   preserve the original failure response (security correction from PR #84).
3. The real ASGI route retains the existing sanitized global 5xx response.

Mirrors tests/test_sentinel_reliability_fixes.py's api.py auth-mocking and
upload-pipeline mocking pattern.
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import asyncio
import io
import types
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from starlette.datastructures import Headers
from starlette.requests import Request as StarletteRequest
from fastapi import UploadFile

import api


@pytest.fixture
def anyio_backend():
    return "asyncio"


def _fake_user(uid: str = "user-0000-0000-0000-000000000001", email: str = "advokat@vindex.rs"):
    return types.SimpleNamespace(id=uid, email=email)


def _chain(data):
    c = MagicMock()
    for m in ["select", "eq", "insert", "execute", "single", "order", "limit", "is_", "gte", "or_"]:
        setattr(c, m, MagicMock(return_value=c))
    r = MagicMock()
    r.data = data
    c.execute = MagicMock(return_value=r)
    return c


def _fake_request():
    scope = {
        "type": "http", "method": "POST", "headers": [], "query_string": b"",
        "path": "/api/predmeti/pred-1/upload", "app": MagicMock(), "state": MagicMock(),
    }
    return StarletteRequest(scope=scope)


def _upload_file(filename: str, content_type: str, content: bytes = b"fake bytes for test") -> UploadFile:
    return UploadFile(filename=filename, file=io.BytesIO(content), headers=Headers({"content-type": content_type}))


async def _fake_permission_dependency(user=None):
    return user


def _fake_openai_client():
    """The endpoint runs 3 parallel GPT-4o/-mini calls (auto-procena,
    hronologija, metapodaci) via a local `from openai import OpenAI as _OAI`
    import — patch the openai.OpenAI class itself so that local import binds
    to this fake. Each call only needs .choices[0].message.content."""
    resp = MagicMock()
    resp.choices = [MagicMock(message=MagicMock(content="{}"))]
    client = MagicMock()
    client.chat.completions.create = MagicMock(return_value=resp)
    return MagicMock(return_value=client)


def _supa_upload_succeeds(predmet_id: str = "pred-1", inserted_rows: list = None,
                          inserted_events: list = None):
    """predmeti ownership check succeeds; predmet_dokumenti SELECT (redni_broj
    lookup) succeeds empty; predmet_dokumenti INSERT captured for inspection;
    storage.from_(...).upload(...) returns the pinned SDK acknowledgement."""
    if inserted_rows is None:
        inserted_rows = []

    def _table(name):
        if name == "events" and inserted_events is not None:
            c = MagicMock()
            def _capture_event(payload):
                inserted_events.append(payload)
                result = MagicMock()
                result.data = [dict(payload)]
                c.execute.return_value = result
                return c
            c.insert = MagicMock(side_effect=_capture_event)
            return c
        if name == "predmeti":
            c = MagicMock()
            c.select.return_value = c
            c.eq.return_value = c
            c.single.return_value = c
            r = MagicMock(); r.data = {"id": predmet_id, "naziv": "Test predmet", "tip": "opsti"}
            c.execute = MagicMock(return_value=r)
            return c
        if name == "predmet_dokumenti":
            c = MagicMock()
            c.select.return_value = c
            c.eq.return_value = c
            c.order.return_value = c
            c.limit.return_value = c
            sel_r = MagicMock(); sel_r.data = []
            c.execute = MagicMock(return_value=sel_r)

            def _capture_insert(payload):
                inserted_rows.append(payload)
                insert_chain = MagicMock()
                r = MagicMock(); r.data = [dict(payload, id="dok-1")]
                insert_chain.execute = MagicMock(return_value=r)
                return insert_chain
            c.insert = MagicMock(side_effect=_capture_insert)
            return c
        return _chain([])

    supa = MagicMock()
    supa.table = MagicMock(side_effect=_table)
    from storage3.types import UploadResponse
    supa.storage.from_.return_value.upload.side_effect = lambda **kw: UploadResponse(
        path=kw["path"], Key="intake-dokumenti/" + kw["path"]
    )
    return supa


@pytest.mark.anyio
async def test_upload_stores_original_file_and_writes_real_storage_path():
    inserted_rows = []
    inserted_events = []
    supa = _supa_upload_succeeds(inserted_rows=inserted_rows, inserted_events=inserted_events)
    from shared.audit_immutable import log_action as actual_audit
    release_audit = asyncio.Event()
    audit_completed = []
    audit_started = []
    cleanup_index = MagicMock()
    cleanup_index.describe_index_stats.return_value = {"namespaces": {}}

    async def controlled_audit(*args, **kwargs):
        # Force the request's background audit to outlive the HTTP function.
        # Its DB double must stay installed until the audit actually finishes.
        action = args[0] if args else kwargs['action']
        audit_started.append(action)
        await release_audit.wait()
        result = await actual_audit(*args, **kwargs)
        audit_completed.append(action)
        return result

    with patch("api._require_auth", return_value=_fake_user("user-42")), \
         patch("api._get_supa", return_value=supa), \
         patch("shared.deps._get_supa", return_value=supa), \
         patch("shared.audit_immutable.log_action", new=controlled_audit), \
         patch("uploaded_doc.cleanup._get_pinecone_index", return_value=cleanup_index), \
         patch("api.PermissionService.require", return_value=_fake_permission_dependency), \
         patch("shared.kancelarija_utils.get_kancelarija_id", new=AsyncMock(return_value=None)), \
         patch("uploaded_doc.extractor.extract", return_value=("Sadržaj dokumenta.", False, False, None, None)), \
         patch("uploaded_doc.chunker.chunk_document",
               return_value=types.SimpleNamespace(total_chunks=1)), \
         patch("uploaded_doc.ingest.ingest_session", return_value=1), \
         patch("routers.smart_intake._encrypt", return_value=b"ENCRYPTED-BLOB") as mock_encrypt, \
         patch("openai.OpenAI", new=_fake_openai_client()), \
         patch("api.UsageService.consume", new=AsyncMock()):
        before_tasks = asyncio.all_tasks()
        result = await api.predmet_upload_auto_analyze(
            "pred-1", _fake_request(),
            _upload_file("tuzba.pdf", "application/pdf", content=b"original raw pdf bytes"),
            authorization="Bearer test-token",
        )
        assert audit_completed == []
        release_audit.set()
        await asyncio.gather(*(asyncio.all_tasks() - before_tasks))
        assert sorted(audit_completed) == sorted(audit_started)
        assert audit_completed.count('dokument_upload') == 1
        cleanup_index.describe_index_stats.assert_called_once()
        cleanup_index.delete.assert_not_called()

    assert result["original_preserved"] is True  # Final Beta Gate F7 disclosure field
    mock_encrypt.assert_called_once_with(b"original raw pdf bytes")
    supa.storage.from_.assert_called_once_with("intake-dokumenti")
    supa.storage.from_.return_value.upload.assert_called_once()
    upload_kwargs = supa.storage.from_.return_value.upload.call_args.kwargs
    assert upload_kwargs["file"] == b"ENCRYPTED-BLOB"

    assert len(inserted_rows) == 1
    storage_path = inserted_rows[0]["storage_path"]
    assert storage_path == upload_kwargs["path"]
    assert storage_path.startswith("user-42/pred-1/")
    assert storage_path.endswith(".pdf")
    assert not storage_path.startswith("session/")  # not the old non-dereferenceable label
    assert {event["event_type"] for event in inserted_events} == {
        "NewEvidenceRegistered", "DocumentAccepted",
    }
    assert len(inserted_events) == 2
    assert all(event["user_id"] == "user-42" and event["predmet_id"] == "pred-1"
               for event in inserted_events)


@pytest.mark.anyio
@pytest.mark.parametrize(
    "upload_error, cleanup_error",
    [
        (Exception("storage bucket unreachable"), None),
        (TimeoutError("upload outcome unknown"), None),
        (TimeoutError("upload outcome unknown"), Exception("cleanup unavailable")),
    ],
)
async def test_upload_fails_closed_when_original_storage_upload_fails(upload_error, cleanup_error):
    inserted_rows = []
    supa = _supa_upload_succeeds(inserted_rows=inserted_rows)
    supa.storage.from_.return_value.upload = MagicMock(side_effect=upload_error)
    supa.storage.from_.return_value.remove = MagicMock(side_effect=cleanup_error)

    with patch("api._require_auth", return_value=_fake_user("user-42")), \
         patch("api._get_supa", return_value=supa), \
         patch("api.PermissionService.require", return_value=_fake_permission_dependency), \
         patch("shared.kancelarija_utils.get_kancelarija_id", new=AsyncMock(return_value=None)), \
         patch("uploaded_doc.extractor.extract", return_value=("Sadržaj dokumenta.", False, False, None, None)) as mock_extract, \
         patch("uploaded_doc.chunker.chunk_document",
               return_value=types.SimpleNamespace(total_chunks=1)), \
         patch("uploaded_doc.ingest.ingest_session", return_value=1) as mock_ingest, \
         patch("routers.smart_intake._encrypt", return_value=b"ENCRYPTED-BLOB"), \
         patch("openai.OpenAI", new=_fake_openai_client()), \
         patch("api.UsageService.consume", new=AsyncMock()) as mock_consume:
        with pytest.raises(api.HTTPException) as exc:
            await api.predmet_upload_auto_analyze(
                "pred-1", _fake_request(),
                _upload_file("tuzba.pdf", "application/pdf"),
                authorization="Bearer test-token",
            )

    assert exc.value.status_code == 503
    assert "Čuvanje originalnog dokumenta nije potvrđeno" in exc.value.detail
    assert inserted_rows == []
    mock_extract.assert_not_called()
    mock_ingest.assert_not_called()
    mock_consume.assert_not_awaited()
    supa.storage.from_.return_value.upload.assert_called_once()
    supa.storage.from_.return_value.remove.assert_called_once()
    assert supa.storage.from_.return_value.remove.call_args.args == (
        [supa.storage.from_.return_value.upload.call_args.kwargs["path"]],
    )


@pytest.mark.anyio
async def test_storage_failure_returns_503_through_real_upload_route():
    """Actual ASGI route; auth/storage/model dependencies remain synthetic."""
    from httpx import ASGITransport, AsyncClient

    inserted_rows = []
    supa = _supa_upload_succeeds(inserted_rows=inserted_rows)
    supa.storage.from_.return_value.upload.side_effect = TimeoutError("synthetic timeout")
    with patch("api._require_auth", return_value=_fake_user("user-42")), \
         patch("api._get_supa", return_value=supa), \
         patch("api.PermissionService.require", return_value=_fake_permission_dependency), \
         patch("shared.kancelarija_utils.get_kancelarija_id", new=AsyncMock(return_value=None)), \
         patch("routers.smart_intake._encrypt", return_value=b"ENCRYPTED-BLOB"), \
         patch("uploaded_doc.extractor.extract") as extract, \
         patch("uploaded_doc.ingest.ingest_session") as ingest, \
         patch("api.UsageService.consume", new=AsyncMock()) as consume:
        async with AsyncClient(transport=ASGITransport(app=api.app), base_url="http://127.0.0.1") as client:
            response = await client.post(
                "/api/predmeti/pred-1/upload",
                headers={"Authorization": "Bearer test-token"},
                files={"file": ("synthetic.pdf", b"synthetic bytes", "application/pdf")},
            )
    assert response.status_code == 503, response.text
    # Existing global 5xx handler intentionally hides internal error details.
    assert response.json()["detail"] == "Interna greška servera. Pokušajte ponovo."
    assert inserted_rows == []
    extract.assert_not_called()
    ingest.assert_not_called()
    consume.assert_not_awaited()
