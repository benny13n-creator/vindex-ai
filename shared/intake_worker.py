# -*- coding: utf-8 -*-
"""
Vindex AI — shared/intake_worker.py

Smart Intake Engine — worker koji claim-uje/obrađuje/završava poslove iz
intake_jobs (shared/intake_queue.py, ADR-0002). Ovo NIJE "privremeni
worker" — founder je eksplicitno tražio da bude idempotentan, restart-safe,
graceful-shutdown, health-check friendly i metrics friendly od prvog dana.

Faza 1A _process(): decrypt+OCR → klasifikacija (shared/intake_classify.py)
→ ekstrakcija Confidence Graph-a (shared/intake_extract.py) → review queue
routing (< 90% confidence, ADR-0005) → processing_outcomes (founder-ov
eksplicitan zahtev za buduće podešavanje). Menjati samo _process(), nikad
petlju/shutdown/heartbeat/reap logiku oko njega — to bi bilo tačno ono
"malo odstupanje od ADR-a" koje je founder izričito zabranio.
"""
from __future__ import annotations

import asyncio
import base64
import logging
import os
import re
import socket
import tempfile
import time
import uuid
from pathlib import Path

from shared import intake_documents, intake_queue, intake_segments
from shared.ai_provenance import scoped_request_context
from shared.intake_segment import PageText, segment_document, uncertain_boundaries
from shared.mailbox_ingress import durable_mailbox_job

logger = logging.getLogger("vindex.intake_worker")
office_runtime_logger = logging.getLogger("vindex.office_runtime")


def _vlasnik_posla(job: dict) -> str | None:
    """N01: vlasnik posla iz serverski upisanog reda intake_jobs (`uploaded_by`,
    postavlja ga POST /upload iz verifikovanog JWT-a) — nikad iz klijentskog
    ulaza. Ako nije validan UUID: None + glasan log. Bez sintetičkog/servisnog
    korisnika: provenance bez vlasnika ostaje vidljivo neupisan, nikad pogrešno
    pripisan."""
    raw = job.get("uploaded_by")
    if raw:
        try:
            return str(uuid.UUID(str(raw)))
        except (ValueError, TypeError, AttributeError):
            pass
    logger.error(
        "[INTAKE_WORKER] job=%s nema validnog vlasnika (uploaded_by) — AI provenance ovog posla neće biti pripisan nikome.",
        str(job.get("id"))[:8],
    )
    return None


# NS2 B2b (F2) — entitet izvučen iz teksta koji je (ceo ili delom) pročitan OCR-om nikad ne prelazi prag automatskog
# prihvatanja. Izmereno (NS2 B2 recenzija): OCR pouzdanost je prosek po rečima, pa kratak, delom pogrešno pročitan tekst
# („Rok za zalbu 15 дапа од dostave“) ima 0,92; regex ekstrakcija mu ipak daje 0,95 (broj predmeta) / 0,95 (rok), pa je
# polje bilo `needs_review=false`, a finalize je rok upisivao u kalendar bez provere advokata. Plafon ispod
# AUTO_ACCEPT_THRESHOLD koristi postojeći mehanizam (review queue `low_confidence_extraction`, `needs_review` u
# GET /jobs, finalize ne upisuje rok bez ljudske potvrde) — bez nove kolone i bez novog praga. Važi za SVE OCR dokumente,
# ne samo kratke: isti prosek po rečima važi i za tekst > 100 znakova.
OCR_PLAFON_POUZDANOSTI_ENTITETA = round(intake_documents.AUTO_ACCEPT_THRESHOLD - 0.01, 2)


def _ocr_entiteti_na_pregled(entities: list[dict], ocr_used: bool) -> list[dict]:
    if not ocr_used:
        return entities
    return [{**e, "confidence": min(e["confidence"], OCR_PLAFON_POUZDANOSTI_ENTITETA)} for e in entities]


_DEFAULT_POLL_INTERVAL_S = 2.0
_DEFAULT_STALE_AFTER_S = 300
_DEFAULT_REAP_EVERY_N_TICKS = 30


class IntakeWorker:
    """Jedan worker proces. Više instanci (na više procesa/mašina) je
    bezbedno konkurentno zahvaljujući claim_intake_job() RPC-u (SELECT ...
    FOR UPDATE SKIP LOCKED) — nema potrebe za spoljnim leader-election-om."""

    def __init__(
        self,
        worker_id: str | None = None,
        poll_interval_s: float = _DEFAULT_POLL_INTERVAL_S,
        stale_after_s: int = _DEFAULT_STALE_AFTER_S,
        reap_every_n_ticks: int = _DEFAULT_REAP_EVERY_N_TICKS,
    ) -> None:
        self.worker_id = worker_id or f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:8]}"
        self.poll_interval_s = poll_interval_s
        self.stale_after_s = stale_after_s
        self.reap_every_n_ticks = reap_every_n_ticks

        self._shutdown = asyncio.Event()
        self._task: asyncio.Task | None = None
        self._tick_count = 0
        self.jobs_processed = 0
        self.jobs_failed = 0
        self._office_mode = os.environ.get("VINDEX_BENI_OFFICE_ENABLED") == "1"
        self._office_ticks = 0

    def start(self) -> None:
        """Pokreće petlju kao pozadinski asyncio task. Poziva se iz FastAPI
        startup hook-a — worker deli event loop sa HTTP serverom, nema
        zaseban proces u Fazi 0."""
        if self._task is not None:
            return
        self._shutdown.clear()
        self._task = asyncio.create_task(self._run())
        logger.info("[INTAKE_WORKER] %s pokrenut (poll=%.1fs, stale_after=%ds)", self.worker_id, self.poll_interval_s, self.stale_after_s)

    async def stop(self, timeout_s: float = 30.0) -> None:
        """Graceful shutdown — signalizira petlji da stane POSLE trenutnog
        tick-a (nikad usred obrade jednog posla), čeka do timeout_s da se
        task stvarno završi. Poziva se iz FastAPI shutdown hook-a."""
        self._shutdown.set()
        if self._task is not None:
            try:
                await asyncio.wait_for(self._task, timeout=timeout_s)
            except asyncio.TimeoutError:
                logger.warning("[INTAKE_WORKER] %s nije stao u %.0fs — otkazujem task.", self.worker_id, timeout_s)
                self._task.cancel()
            self._task = None
        logger.info("[INTAKE_WORKER] %s zaustavljen (processed=%d failed=%d)", self.worker_id, self.jobs_processed, self.jobs_failed)

    async def _run(self) -> None:
        while not self._shutdown.is_set():
            try:
                started = time.monotonic()
                did_work = await self._tick()
                if self._office_mode:
                    self._office_ticks += 1
                    if self._office_ticks == 1 or did_work or self._office_ticks % 30 == 0:
                        from shared.office_notices import enabled as notices_enabled
                        if notices_enabled():
                            from shared.office_notice_watch import pulse
                            from shared.office_instance import runtime_instance
                            await asyncio.to_thread(pulse,runtime_instance())
                        office_runtime_logger.info('OFFICE_TICK_OK ticks=%d work=%d processed=%d failed=%d elapsed_ms=%d',
                            self._office_ticks, did_work, self.jobs_processed, self.jobs_failed,
                            int((time.monotonic() - started) * 1000))
            except Exception as exc:
                if self._office_mode:
                    office_runtime_logger.warning('OFFICE_TICK_BLOCKED type=%s',type(exc).__name__)
                else:
                    logger.exception("[INTAKE_WORKER] %s neočekivana greška u tick-u — petlja nastavlja, ne obara worker.", self.worker_id)
                did_work = False

            if not did_work:
                try:
                    await asyncio.wait_for(self._shutdown.wait(), timeout=self.poll_interval_s)
                except asyncio.TimeoutError:
                    pass

    async def _tick(self) -> bool:
        """Jedan ciklus: povremeni reap → claim → process → complete/fail →
        heartbeat. Vraća True ako je posao obrađen (worker odmah pokušava
        sledeći claim bez čekanja poll_interval_s — adaptivno pollovanje)."""
        from shared.office_instance import runtime_instance
        instance=runtime_instance()
        if instance is not None:
            if instance.kind!='worker':return False
            return await self._tick_office(instance)
        self._tick_count += 1
        if self._tick_count % self.reap_every_n_ticks == 0:
            await intake_queue.reap_stale_jobs(self.stale_after_s)

        job = await intake_queue.claim_next_job("received", "preprocessing")
        if not job:
            await intake_queue.record_heartbeat(self.worker_id, self.jobs_processed, self.jobs_failed)
            return False

        job_id = job["id"]
        try:
            # N01 (2026-10-13): worker task je pokrenut iz startup hook-a, van
            # svakog HTTP zahteva, pa AI provenance nije imao user_id -> upis u
            # ai_forensics (user_id NOT NULL) padao je sa 23502. Identitet je
            # vlasnik posla kako ga je server upisao pri upload-u (uploaded_by),
            # vezan samo za trajanje obrade ovog posla.
            with scoped_request_context(user_id=_vlasnik_posla(job)):
                needs_review = await self._process(job)
            # Program Intake Sprint 004 (2026-08-05) -- ranije se OVDE
            # bezuslovno zvao mark_job_completed(), bez obzira da li je
            # _process() upravo napravio intake_review_queue red. Rezultat:
            # intake_jobs.status='completed' I intake_review_queue.
            # resolved_at=NULL istovremeno tvrde suprotne stvari o istom
            # poslu -- dva izvora istine koji se ne slazu (Sprint 004 Fork
            # A §6, potvrdjeno). Sada: nizak-confidence/OCR-neuspeh posao
            # ide na 'awaiting_review' (vec deklarisan u CHECK constraint-u
            # od migracije 073, ranije nikad pisan -- isti "dormant status"
            # nalaz kao Sprint 002 Fork B), sto finalize_intake_job-ov VEC
            # POSTOJECI status gate ('Posao jos nije obradjen') prirodno
            # iskoristi da blokira finalizaciju dok covek ne potvrdi --
            # bez ijedne nove linije koda u finalize-u samom.
            if needs_review:
                await intake_queue.mark_job_awaiting_review(job_id)
            else:
                await intake_queue.mark_job_completed(job_id)
            self.jobs_processed += 1
        except Exception as exc:
            self.jobs_failed += 1
            from uploaded_doc.extractor import DocumentSafetyLimitExceeded
            if isinstance(exc, DocumentSafetyLimitExceeded):
                # NS2b: bezbednosna granica ulaza je deterministička (isti fajl → isto odbijanje, bez dekodiranja), pa
                # se posao odmah završava kao trajno neuspešan — bez ponovnih pokušaja. Original ostaje sačuvan.
                pokusaja = job.get("attempts", 0)
                logger.warning("[INTAKE_WORKER] %s job=%s odbijen pre obrade (bezbednosna granica): %s",
                               self.worker_id, str(job_id)[:8], exc.reason)
                await intake_queue.mark_job_failed(
                    job_id, exc.poruka or "Fajl je odbijen — sadržaj prelazi bezbednosni limit obrade.",
                    pokusaja, pokusaja + 1,
                )
            else:
                logger.error("[INTAKE_WORKER] %s obrada neuspešna za job=%s: %s", self.worker_id, str(job_id)[:8], exc)
                await intake_queue.mark_job_failed(
                    job_id, str(exc)[:500],
                    job.get("attempts", 0), job.get("max_attempts", 5),
                )

        await intake_queue.record_heartbeat(self.worker_id, self.jobs_processed, self.jobs_failed)
        return True

    async def _tick_office(self,instance) -> bool:
        """Same payload handler, with one durable scoped execution owner.

        No global reaper, claim or heartbeat is used by this identity. A
        missing grant never sends a protected job through ordinary intake.
        """
        from shared.office_queue import OfficeQueue
        from shared.office_source import OfficeSource
        from shared.office_execution import execution
        queue=OfficeQueue(instance)
        self._tick_count+=1
        if self._tick_count % self.reap_every_n_ticks==0:
            await asyncio.to_thread(queue.reap)
        lease=await asyncio.to_thread(queue.claim)
        if lease is None:return False
        source=OfficeSource(instance,lease['source_id'],lease['mandate_id'],lease['revision'],lease_revision=lease['lease_revision'],mailbox=lease.get('mailbox_source',False))
        try:
            metadata=await asyncio.to_thread(source.metadata)
            job={**metadata,'id':source.source_id,'uploaded_by':lease['actor_id'],
                 'kancelarija_id':instance.office_id,'predmet_id':lease['matter_id'],
                 'beni_office_instance_id':instance.instance_id,'attempts':lease['attempts']}
            with execution(source),scoped_request_context(user_id=lease['actor_id']):
                needs_review=await self._process(job)
                from shared.office_reply import continue_reply
                reply=await continue_reply(source,self)
                needs_review=needs_review or bool(reply and reply.get('state')=='WAITING_INPUT')
            await asyncio.to_thread(queue.finish,lease,needs_review)
            self.jobs_processed+=1
        except Exception as exc:
            self.jobs_failed+=1
            # Error strings may contain content/provider credentials. This
            # slice has no automatic payload retry; later recovery is S03.
            logger.warning('OFFICE_WORKER_STOP type=%s',type(exc).__name__)
            from shared.office_results import OfficeResultUnconfirmed
            # Result persistence may have committed despite a lost response.
            # Durable bounded retry rechecks the result before any generation;
            # the existing UNKNOWN-provider trigger still forbids resending.
            await asyncio.to_thread(queue.fail,lease,'OFFICE_PROCESSING_STOPPED',isinstance(exc,OfficeResultUnconfirmed))
        return True

    @durable_mailbox_job
    async def _process(self, job: dict) -> bool:
        """Faza 1A: decrypt+OCR → klasifikacija → ekstrakcija → review
        routing → processing_outcomes. Idempotentnost: ako je reap+retry
        pozvao ovo dvaput za isti posao (prethodni pokušaj je pao POSLE
        upisa dokumenta ali PRE mark_job_completed), rani izlaz — ne piše
        drugi intake_documents/extracted_entities red za isti posao.

        Vraća True ako je posao poslat u Review Required (nizak confidence
        ili OCR neuspeh), False ako je pouzdano klasifikovan. Program
        Intake Sprint 004 (2026-08-05) -- ovaj povratni signal je _tick()-u
        potreban da bira izmedju mark_job_completed() i
        mark_job_awaiting_review() -- ranije je SVAKI uspesno obradjen
        posao (cak i nizak-confidence) zavrsavao na status='completed',
        dok je SEPARATAN intake_review_queue red istovremeno tvrdio da
        posao jos ceka covekovu potvrdu -- dva izvora istine koja se ne
        slazu, tacno "trece skriveno stanje" koje ovaj sprint zabranjuje."""
        from shared.email_ingress_context import ensure_email_allowed
        ensure_email_allowed()
        from shared.office_execution import current_source
        from shared.office_instance import OfficeDenied
        protected=job.get('beni_office_instance_id') or str(job.get('storage_path','')).startswith('beni-office/') or str(job.get('idempotency_key','')).startswith('office:')
        if protected and (current_source() is None or current_source().source_id!=job['id']):
            raise OfficeDenied('OFFICE_EXECUTION_UNCONFIRMED')
        job_id = job["id"]
        t_start = time.monotonic()

        # Program Intake Sprint 005 (2026-08-05) -- checked FIRST, and via a
        # plain list query (never .maybe_single()): a segmented job can have
        # 2+ intake_documents rows sharing this job_id, and
        # intake_documents.get_job_result()'s own .maybe_single() call would
        # raise on 2+ rows (postgrest's own ambiguity guard) if it ran first
        # on a resumed segmented job. If this job already has segment rows,
        # the OLD single-document idempotency check below never runs at all
        # -- resuming a segmented job is _process_segments()'s own job (it
        # reconciles against each segment's already-persisted status),
        # exactly the way delete_partial_document()/has_processing_outcome()
        # below reconcile a single-document job's own partial state.
        existing_segment_rows = await intake_segments.get_segments_for_job(job_id)

        if not existing_segment_rows:
            existing = await intake_documents.get_job_result(job_id)
            if existing["document"] is not None:
                if await intake_documents.has_processing_outcome(job_id):
                    logger.info("[INTAKE_WORKER] job=%s već potpuno obrađen (idempotentan retry) — preskačem.", job_id[:8])
                    # Program Intake Sprint 004: redak edge-case put (claim_next_job
                    # trazi status='received', pa se ovo obicno ne dostize dok je
                    # posao vec 'awaiting_review' -- ali ako je reaper vratio
                    # posao na 'received' pre nego sto je prethodni status upis
                    # stigao da se izvrsi, moramo ponovo proveriti da li
                    # nerazresen review i dalje postoji, ne slepo vratiti False.
                    return existing["review"] is not None
                # Program Intake Sprint 001 (2026-08-04) -- dokument POSTOJI ali
                # processing_outcome NE POSTOJI: prethodni pokušaj je pao negde
                # IZMEĐU create_document() i write_processing_outcome() (ta
                # linija je UVEK poslednja stvar koju _process() radi, u obe
                # grane ispod). Stari kod je ovo tretirao kao "već gotovo" i
                # tiho vraćao (bez exception-a) -- _tick() bi onda pozvao
                # mark_job_completed() na poslu bez ijednog entiteta, bez
                # review queue unosa, neraspoznatljivo od stvarnog uspeha,
                # bez loga, bez dead-letter traga. Tačno "upload prijavljuje
                # uspeh iako obrada nije bezbedno završena" -- Sprint 001
                # eksplicitno zabranjeno stanje za zatvaranje misije. Ispravka:
                # obriši nepotpuno stanje i obradi ponovo od nule -- tekst
                # dokumenta se ionako nigde ne perzistira između koraka, pa
                # "nastavak odakle je stao" bi ionako morao da ponovi OCR;
                # čisto ponavljanje je jednostavnije i podjednako jeftino.
                logger.warning(
                    "[INTAKE_WORKER] job=%s ima NEPOTPUN dokument (prethodni pokušaj pao usred obrade, processing_outcome nedostaje) — brišem i obrađujem ponovo od nule.",
                    job_id[:8],
                )
                await intake_documents.delete_partial_document(existing["document"]["id"], job_id)

        raw_bytes = await self._download_and_decrypt(job["storage_path"])
        from shared import intake_provenance
        provenance_on = intake_provenance.enabled()
        if provenance_on:intake_provenance.verify_original(job, raw_bytes)

        suffix = self._guess_suffix(None if provenance_on else job.get("original_filename"), job.get("mime_type"))
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp.write(raw_bytes)
            tmp_path = Path(tmp.name)
        necitljive: list[str] = []
        try:
            from contextlib import nullcontext
            from shared.ocr_language import selected
            language = (selected(job.get('ocr_language'), required=job.get('mime_type') in
                ('application/pdf','image/png','image/jpeg')) if provenance_on else nullcontext())
            with language:
                text, is_scanned, ocr_used, pages, ocr_confidence = await asyncio.to_thread(self._extract_text, tmp_path)
                if not is_scanned:
                    necitljive = await asyncio.to_thread(self._nepotpuno_procitano, tmp_path, pages, ocr_used, ocr_confidence, text)
        finally:
            try:
                tmp_path.unlink()
            except Exception:
                pass

        provenance_args = ({'source_provenance': intake_provenance.evidence(
            job, raw_bytes, text, pages, ocr_used, job.get('ocr_language'))} if provenance_on else {})

        if is_scanned:
            # Fail-soft (docs/ENGINEERING_PRINCIPLES.md) — OCR neuspeh NIJE
            # tranzijentna greška koju retry rešava (ista slika, isti
            # rezultat), pa se NE baca exception (što bi pokrenulo retry
            # petlju). Umesto toga: dokument se čuva sa document_type='other'
            # i confidence=0, review queue dobija jasan razlog, posao se
            # ipak završava normalno — advokat vidi "OCR nije uspeo" odmah,
            # ne posle 5 pokušaja i nekoliko minuta eksponencijalnog backoff-a.
            # N1 (2026-10-26): `ocr_used` je ono što je ekstraktor STVARNO uradio. Ranije je ovde stajalo True, pa je
            # nepročitan sken (OCR nije uspeo ili ga nema) posle pregleda u V2 pisao „tekst pročitan OCR-om“, a
            # metrika upotrebe OCR-a (shared/intake_accuracy.py) brojala neuspeh kao upotrebu (B3: nikad
            # ocr_used=True bez stvarnog OCR-a).
            document_id = await intake_documents.create_document(
                job_id, "other", 0.0, "heuristic", ocr_confidence=0.0, ocr_used=bool(ocr_used), **provenance_args,
            )
            await intake_documents.create_review_queue_entry(job_id, document_id, "ocr_failed", [])
            # Program Intake Sprint 002: raise_on_error=True -- ovo je
            # POSLEDNJI upis u obe grane ove funkcije, i has_processing_outcome()
            # ga koristi kao jedini pouzdan signal da je _process() stvarno
            # zavrsio (v. napomena na idempotentnost-proveri iznad). Ako OVAJ
            # upis padne (tranzijentna DB greska, ne sam OCR neuspeh koji je
            # vec fail-soft obradjen iznad), mora ici kroz isti retry put kao
            # svaka druga greska u ovoj funkciji, ne biti tiho progutan.
            await intake_documents.write_processing_outcome(
                job_id, "other", 0.0, {}, int((time.monotonic() - t_start) * 1000),
                raise_on_error=True,
            )
            return True

        # Program Intake Sprint 005 (2026-08-05) -- Canonical Document
        # Segmentation runs here, BEFORE classification, for every job that
        # has a real per-page breakdown (pages is None for DOCX/TXT/image —
        # a structural absence, see uploaded_doc/extractor.py). Governing
        # principle (Fork C, adopted): a job that segments into exactly 1
        # (implicit) segment must be byte-for-byte behaviorally identical
        # to pre-Sprint-005 processing -- so segmentation always RUNS, but
        # the intake_job_segments table (migration 093) is only ever
        # written to when it actually found 2+ documents. The single-
        # document branch below is the EXACT code this function ran before
        # this sprint, untouched.
        page_objs: list[PageText] = []
        segments = []
        uncertain_signals = []
        if pages and len(pages) > 1:
            page_objs = [PageText(page_number=i + 1, text=p, ocr_used=ocr_used) for i, p in enumerate(pages)]
            segments = segment_document(page_objs)
            uncertain_signals = uncertain_boundaries(page_objs)

        if provenance_on and (len(segments) > 1 or existing_segment_rows):
            # Preserve one original and one fenced result. The existing legacy
            # multi-document writer is not a scoped Office publication path.
            if existing_segment_rows:
                raise OfficeDenied('OFFICE_SEGMENTED_RESULT_REQUIRES_REVIEW')
            document_id = await intake_documents.create_document(
                job_id, 'other', 0.0, 'heuristic', ocr_confidence=ocr_confidence,
                ocr_used=ocr_used, **provenance_args)
            await intake_documents.create_review_queue_entry(job_id, document_id,
                'segmentation_uncertain', [f'strane {x.start_page}-{x.end_page}' for x in segments])
            await intake_documents.write_processing_outcome(job_id, 'other',
                ocr_confidence, {}, int((time.monotonic()-t_start)*1000), raise_on_error=True)
            return True

        if existing_segment_rows:
            # Resuming a job that already segmented on a prior (crashed)
            # attempt. Segmentation is a pure, deterministic function of the
            # same bytes, so re-running it here reproduces the identical
            # segments in the identical order -- we reconcile against the
            # ALREADY-PERSISTED rows (by position) rather than inserting new
            # ones, so already-completed segments are never reprocessed.
            return await self._process_segments(job_id, t_start, pages, ocr_used, segments, uncertain_signals, segment_rows=existing_segment_rows, ocr_confidence=ocr_confidence, necitljive=necitljive)

        if len(segments) <= 1:
            classification = await self._classify(text)
            entities = _ocr_entiteti_na_pregled(await self._extract_entities(text), ocr_used)
            if provenance_on:
                provenance_args['source_provenance']=intake_provenance.locate_entities(
                    provenance_args['source_provenance'], entities, text, pages)
                if not protected:
                    from shared.intake_review_context import review_context
                    provenance_args['source_review']=review_context(text,provenance_args['source_provenance'],pages)

            document_id = await intake_documents.create_document(
                job_id,
                classification["document_type"],
                classification["confidence"],
                classification["method"],
                # Phoenix Closure (2026-08-08, LIVINGSYS-DEBT-023): real
                # measured confidence from uploaded_doc/extractor.py's own
                # pytesseract.image_to_data call, no longer a hardcoded
                # placeholder. None when OCR wasn't used or recognized zero words.
                ocr_confidence=ocr_confidence,
                ocr_used=ocr_used, **provenance_args,
            )
            entity_rows = await intake_documents.insert_entities(document_id, entities)

            # BA-01: više `deadline` entiteta po dokumentu → tip polja se navodi jednom
            low_confidence_fields = list(dict.fromkeys(
                e["entity_type"] for e in entities
                if e["confidence"] < intake_documents.AUTO_ACCEPT_THRESHOLD
            ))
            if (provenance_args.get('source_review') or {}).get('requires_review'):
                low_confidence_fields.append('source_review')
            if classification["confidence"] < intake_documents.AUTO_ACCEPT_THRESHOLD:
                low_confidence_fields = ["document_type"] + low_confidence_fields
            if low_confidence_fields:
                # Program Intake Sprint 004 -- 'classification_uncertain' je bio
                # deklarisan u CHECK constraint-u (migracija 074) ali NIKAD
                # stvarno upisivan -- svaka nesigurnost je padala pod generican
                # 'low_confidence_extraction', bez razlike izmedju "par polja
                # nejasno" i "sam TIP dokumenta nejasan" (ozbiljnije -- pogresan
                # tip moze pokrenuti pogresan dalji tok). Sada: ako je
                # document_type medju niskim poljima, razlog je precizniji.
                reason = "classification_uncertain" if "document_type" in low_confidence_fields else "low_confidence_extraction"
                await intake_documents.create_review_queue_entry(job_id, document_id, reason, low_confidence_fields)
            if uncertain_signals:
                # Program Intake Sprint 005 -- real evidence of a possible
                # extra document was found (e.g. one lone strong signal, or
                # 2+ corroborating with no strong signal) but it did not
                # clear the auto-split bar. Mission mandate: never guess in
                # either direction on thin evidence -- the document stays
                # whole AND a human is asked to confirm that was right,
                # rather than the engine silently doing nothing.
                await intake_documents.create_review_queue_entry(
                    job_id, document_id, "segmentation_uncertain",
                    [f"strana {s.page_number}: {s.detail}" for s in uncertain_signals],
                )
            if necitljive:
                # OCR001 (B4): deo dokumenta nije pročitan — dokument se ne sme predstaviti kao potpuno obrađen.
                # Postojeći razlog `ocr_failed` (CHECK, migracija 093), sa opisom TAČNO onoga što nije pročitano.
                await intake_documents.create_review_queue_entry(job_id, document_id, "ocr_failed", necitljive)

            entity_confidence_map = {e["entity_type"]: e["confidence"] for e in entities}
            processing_time_ms = int((time.monotonic() - t_start) * 1000)
            # Program Intake Sprint 002: raise_on_error=True, same reasoning as
            # the OCR-failed branch above -- this is the true completion signal
            # has_processing_outcome() checks; a failure here must retry, not
            # silently leave the job marked completed with no outcome row.
            await intake_documents.write_processing_outcome(
                job_id, classification["document_type"],
                ocr_confidence, entity_confidence_map, processing_time_ms,
                raise_on_error=True,
            )
            logger.info(
                "[INTAKE_WORKER] job=%s obrađen: tip=%s (%.2f) low_confidence=%s (%dms)",
                job_id[:8], classification["document_type"], classification["confidence"], low_confidence_fields, processing_time_ms,
            )
            return bool(low_confidence_fields) or bool(uncertain_signals) or bool(necitljive)

        return await self._process_segments(job_id, t_start, pages, ocr_used, segments, uncertain_signals, ocr_confidence=ocr_confidence, necitljive=necitljive)

    async def _process_segments(
        self, job_id: str, t_start: float, pages: list[str], ocr_used: bool,
        segments: list, uncertain_signals: list, segment_rows: list[dict] | None = None,
        ocr_confidence: float | None = None, necitljive: list[str] | None = None,
    ) -> bool:
        """Program Intake Sprint 005 -- canonical multi-document hand-off
        (Phase 5 + Phase 6). Every segment enters the SAME classification/
        extraction pipeline used above (Phase 5: no second classifier), each
        wrapped in its OWN try/except so one segment's failure cannot abort
        or lose its siblings (Phase 6: partial failure recovery, Fork C's
        load-bearing fix -- the old code had ONE try/except around this
        entire stretch; here each segment gets its own). A segment that
        fails gets one immediate in-process retry (shared/intake_segments.py
        ::DEFAULT_MAX_ATTEMPTS) before being dead-lettered -- a full cross-
        run backoff/claim system is out of this sprint's bounded scope.

        segment_rows: pre-existing rows when RESUMING a job that already
        segmented on a prior attempt (caller: _process()'s idempotency
        check) -- already-completed/awaiting_review/failed segments are
        skipped, never reprocessed or duplicated. None (fresh job): rows
        are created here, all starting 'pending'."""
        resuming = segment_rows is not None
        if segment_rows is None:
            segment_rows = await intake_segments.create_segments(job_id, segments)

        uncertain_by_segment_idx: dict[int, list] = {}
        for sig in uncertain_signals:
            for idx, seg in enumerate(segments):
                if seg.start_page <= sig.page_number <= seg.end_page:
                    uncertain_by_segment_idx.setdefault(idx, []).append(sig)
                    break

        # OCR001 (B4): opis nepročitane strane ide segmentu koji je sadrži; opis bez strane (jezik OCR-a) svakom segmentu.
        necitljivo_po_segmentu: dict[int, list[str]] = {}
        for opis in necitljive or []:
            m = re.match(r"strana (\d+):", opis)
            for idx, seg in enumerate(segments):
                if not m or seg.start_page <= int(m.group(1)) <= seg.end_page:
                    necitljivo_po_segmentu.setdefault(idx, []).append(opis)

        job_needs_review = False
        for idx, (seg, row) in enumerate(zip(segments, segment_rows)):
            if resuming and row["status"] in ("completed", "awaiting_review", "failed"):
                # Already resolved by a prior attempt (or permanently
                # dead-lettered) -- never reprocessed. A dead-lettered or
                # awaiting_review segment still means the JOB as a whole
                # needs a human look, even though nothing more happens here.
                if row["status"] in ("awaiting_review", "failed"):
                    job_needs_review = True
                logger.info(
                    "[INTAKE_WORKER] job=%s segment=%d/%d već razrešen (status=%s) — preskačem (resume).",
                    job_id[:8], idx + 1, len(segments), row["status"],
                )
                continue

            segment_id = row["id"]
            segment_text = "\n\n".join(pages[seg.start_page - 1:seg.end_page])
            await intake_segments.mark_segment_processing(segment_id)

            attempts = row.get("attempts", 0)
            max_attempts = row.get("max_attempts", intake_segments.DEFAULT_MAX_ATTEMPTS)
            while True:
                document_id = None
                try:
                    classification = await self._classify(segment_text)
                    entities = _ocr_entiteti_na_pregled(await self._extract_entities(segment_text), ocr_used)

                    document_id = await intake_documents.create_document(
                        job_id, classification["document_type"], classification["confidence"],
                        # Phoenix Closure (2026-08-08, LIVINGSYS-DEBT-023): real
                        # measured confidence (see the single-document branch's
                        # own note above), threaded through from _process().
                        classification["method"], ocr_confidence=ocr_confidence, ocr_used=ocr_used,
                    )
                    await intake_documents.insert_entities(document_id, entities)

                    # BA-01: više `deadline` entiteta po dokumentu → tip polja se navodi jednom
                    low_confidence_fields = list(dict.fromkeys(
                        e["entity_type"] for e in entities
                        if e["confidence"] < intake_documents.AUTO_ACCEPT_THRESHOLD
                    ))
                    if classification["confidence"] < intake_documents.AUTO_ACCEPT_THRESHOLD:
                        low_confidence_fields = ["document_type"] + low_confidence_fields
                    needs_review_this_segment = bool(low_confidence_fields)
                    if low_confidence_fields:
                        reason = "classification_uncertain" if "document_type" in low_confidence_fields else "low_confidence_extraction"
                        await intake_documents.create_review_queue_entry(job_id, document_id, reason, low_confidence_fields)
                    if idx in uncertain_by_segment_idx:
                        await intake_documents.create_review_queue_entry(
                            job_id, document_id, "segmentation_uncertain",
                            [f"strana {s.page_number}: {s.detail}" for s in uncertain_by_segment_idx[idx]],
                        )
                        needs_review_this_segment = True
                    if idx in necitljivo_po_segmentu:
                        await intake_documents.create_review_queue_entry(job_id, document_id, "ocr_failed", necitljivo_po_segmentu[idx])
                        needs_review_this_segment = True

                    entity_confidence_map = {e["entity_type"]: e["confidence"] for e in entities}
                    await intake_documents.write_processing_outcome(
                        job_id, classification["document_type"], ocr_confidence,
                        entity_confidence_map, int((time.monotonic() - t_start) * 1000),
                        raise_on_error=True, segment_id=segment_id,
                    )

                    if needs_review_this_segment:
                        await intake_segments.mark_segment_awaiting_review(segment_id, document_id)
                        job_needs_review = True
                    else:
                        await intake_segments.mark_segment_completed(segment_id, document_id)
                    logger.info(
                        "[INTAKE_WORKER] job=%s segment=%d/%d obrađen: tip=%s (%dp-%dp) low_confidence=%s",
                        job_id[:8], idx + 1, len(segments), classification["document_type"], seg.start_page, seg.end_page, low_confidence_fields,
                    )
                    break
                except Exception as exc:
                    if document_id is not None:
                        # Program Intake Sprint 005 -- same orphan-document
                        # shape Sprint 001 already fixed for the single-
                        # document path (delete_partial_document): if
                        # create_document()/insert_entities() succeeded but
                        # a LATER step in this same attempt (review queue
                        # write, write_processing_outcome) threw, an
                        # immediate in-process retry must not leave that
                        # partial document behind AND create a second one.
                        try:
                            await intake_documents.delete_partial_document(document_id, job_id)
                        except Exception:
                            logger.warning("[INTAKE_WORKER] job=%s segment=%d/%d: čišćenje delimičnog dokumenta neuspešno (nastavljam retry svejedno).", job_id[:8], idx + 1, len(segments))
                    dead_lettered = await intake_segments.mark_segment_failed(segment_id, str(exc), attempts, max_attempts)
                    attempts += 1
                    if dead_lettered:
                        job_needs_review = True
                        logger.error(
                            "[INTAKE_WORKER] job=%s segment=%d/%d trajno neuspešan (strane %d-%d): %s -- ostali segmenti nastavljaju obradu.",
                            job_id[:8], idx + 1, len(segments), seg.start_page, seg.end_page, exc,
                        )
                        break
                    # else: immediate in-process retry, same segment, next loop iteration

        return job_needs_review

    async def _download_and_decrypt(self, storage_path: str, *, max_bytes: int | None = None) -> bytes:
        """Isti Trezor obrazac kao klijenti/router.py — preuzmi enkriptovan
        blob iz Supabase Storage, dekriptuj AESGCM-om."""
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        from security.crypto import _get_field_key
        from shared.deps import _get_supa

        from shared.office_execution import current_source
        source=current_source()
        if source is not None:
            if max_bytes is not None:
                # OfficeSourceContext has no bounded wire contract. Do not
                # reinterpret this source as an unrestricted manual upload.
                raise ValueError('BOUNDED_OFFICE_SOURCE_UNAVAILABLE')
            raw_encrypted=await asyncio.to_thread(source.download)
            # Receiving encrypted bytes is not permission to decrypt them.
            await asyncio.to_thread(source.check,'decrypt','local:aes256gcm')
        else:
            supa = _get_supa()
            bucket = supa.storage.from_("intake-dokumenti")
            if max_bytes is None:
                raw_encrypted = await asyncio.to_thread(lambda: bucket.download(storage_path))
            else:
                from shared.intake_storage_bounded import download
                raw_encrypted = await asyncio.to_thread(download,bucket,storage_path,max_bytes)

        key = _get_field_key()
        blob_raw = base64.urlsafe_b64decode(raw_encrypted + b"==")
        nonce, ct = blob_raw[:12], blob_raw[12:]
        aesgcm = AESGCM(key)
        plain=aesgcm.decrypt(nonce, ct, None)
        if max_bytes is not None and len(plain)>max_bytes:
            raise ValueError('ORIGINAL_PLAINTEXT_LIMIT')
        if source is not None:
            import hashlib
            expected=await asyncio.to_thread(source.check,'decrypt','local:aes256gcm')
            if hashlib.sha256(plain).hexdigest()!=expected['content_sha256']:
                from shared.office_instance import OfficeDenied
                raise OfficeDenied('OFFICE_SOURCE_HASH_MISMATCH')
        return plain

    @staticmethod
    def _guess_suffix(original_filename: str | None, mime_type: str | None) -> str:
        # Mission 001 / Night Shift M-001 (2026-08-02): image suffixes added
        # here too, not just in uploaded_doc/extractor.py -- extract() dispatches
        # on this guessed suffix, so a .jpg/.png job that fell through to the
        # ".pdf" default below would have pypdf try to parse a JPEG as a PDF
        # and fail every retry attempt identically (not a transient failure).
        if original_filename:
            suffix = Path(original_filename).suffix.lower()
            if suffix in (".pdf", ".docx", ".txt", ".jpg", ".jpeg", ".png"):
                return suffix
        if mime_type == "application/pdf":
            return ".pdf"
        if mime_type == "text/plain":
            return ".txt"
        if mime_type == "application/vnd.openxmlformats-officedocument.wordprocessingml.document":
            return ".docx"
        if mime_type in ("image/jpeg", "image/jpg"):
            return ".jpg"
        if mime_type == "image/png":
            return ".png"
        return ".pdf"  # najčešći slučaj u praksi (skenirane presude) — razuman podrazumevani izbor

    @staticmethod
    def _extract_text(path: Path) -> tuple[str, bool, bool, list[str] | None, float | None]:
        from shared.office_execution import current_source
        source=current_source()
        if source is not None:source.check('ocr','local:tesseract')
        from shared.email_ingress_context import ensure_email_allowed
        ensure_email_allowed('ocr')
        from uploaded_doc.extractor import extract
        return extract(path)

    @staticmethod
    def _nepotpuno_procitano(path: Path, pages: list[str] | None, ocr_used: bool,
                             ocr_confidence: float | None = None, tekst: str | None = None) -> list[str]:
        """OCR001 (B2/B4): opis onoga što NIJE pouzdano pročitano, za pregled advokata (prazno = ništa).
        Strana sa vidljivim sadržajem a bez teksta, OCR bez srpskog jezičkog paketa i OCR niske pouzdanosti (npr.
        okrenut sken: izmereno CER 82 %, ali ≥ 30 znakova „teksta“). Nemerljivo (None) se ne prijavljuje kao greška."""
        from shared.office_execution import current_source
        source=current_source()
        if source is not None:source.check('ocr','local:tesseract')
        from uploaded_doc.extractor import PRAG_POUZDANOSTI_OCR, necitljive_strane_pdf, upozorenje_jezika_ocr
        opisi: list[str] = []
        if pages and path.suffix.lower() == ".pdf":
            from shared.ocr_language import active as explicit_source_policy
            measured_pages = necitljive_strane_pdf(path, pages)
            if measured_pages is None and explicit_source_policy():
                opisi.append("Potpunost čitanja strana nije potvrđena; proverite original.")
            for n in measured_pages or []:
                opisi.append(f"strana {n}: sadržaj strane nije pročitan kao tekst")
        if ocr_used:
            jezik = upozorenje_jezika_ocr()
            if jezik:
                opisi.append(jezik)
            if ocr_confidence is not None and ocr_confidence < PRAG_POUZDANOSTI_OCR:
                opisi.append(f"OCR pouzdanost {round(ocr_confidence * 100)} % — tekst skeniranih strana je možda "
                             "netačno pročitan (okrenut, mutan ili oštećen sken)")
            elif tekst is not None and len(tekst.strip()) <= 100:
                # NS2 B2b (F2): kratak OCR tekst (≤ 100 znakova) prihvaćen je na slabijem dokazu (uploaded_doc/extractor.py
                # ::_kratak_ocr_procitan) — pouzdanost je prosek po rečima, pa i delom pogrešno pročitan red prolazi.
                # Advokat to vidi kroz postojeći opis nepouzdano pročitanog dela, ne kao „pročitano“.
                pouzdanost = f", pouzdanost {round(ocr_confidence * 100)} %" if ocr_confidence is not None else ""
                opisi.append(f"kratak tekst ({len(tekst.strip())} znakova) mašinski pročitan sa skena (OCR{pouzdanost}) — "
                             "tekst skeniranih strana je možda netačno pročitan")
        return opisi

    @staticmethod
    async def _classify(text: str) -> dict:
        from shared.email_ingress_context import ensure_email_allowed_async
        await ensure_email_allowed_async('model')
        from shared.intake_classify import classify
        return await classify(text)

    @staticmethod
    async def _extract_entities(text: str) -> list[dict]:
        from shared.email_ingress_context import ensure_email_allowed_async
        await ensure_email_allowed_async('model')
        from shared.intake_extract import extract_all_entities
        return await extract_all_entities(text)


# ─── Singleton — deli se sa FastAPI startup/shutdown hook-ovima ────────────────

worker = IntakeWorker()


def start_worker() -> None:
    worker.start()


async def stop_worker() -> None:
    await worker.stop()
