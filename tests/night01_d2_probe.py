"""D2 observations through real ASGI routes, existing synthetic repository/Auth doubles.

Only test state is serialized between fresh processes. Not a product persistence
adapter, GoTrue/PostgREST qualification or authorization to run a real mailbox.
"""
import argparse
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import ssl
import zipfile
from xml.etree import ElementTree
from datetime import date, datetime, timedelta


FIXTURE = Path(__file__).parent / 'fixtures/night01/d2_expectations.json'


def expectations():
    return json.loads(FIXTURE.read_text(encoding='utf-8'))


def json_date(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    raise TypeError('Unexpected non-JSON synthetic observation: ' + type(value).__name__)


def observe(mp, state=None, output=None, late_replay=False, unkeyed_replay=False):
    from tests.test_osb002_solo_tok import postavi_solo, A, B
    from tests.ns006_fake import ocisti
    import shared.audit_immutable as audit
    import routers.rocista as hearings
    import routers.data_export as export
    import routers.email_notif as reminders
    e = expectations()
    client, db = postavi_solo(mp)
    local_calls = []

    async def log(action, **kw):
        assert action in audit.AUDITABLE_ACTIONS, action
        row = {'action': action, **kw}
        db.tabele.setdefault('audit_immutable', []).append(row)
        return 'd2-audit-' + str(len(db.tabele['audit_immutable']))

    mp.setattr(audit, 'log_action', log)
    mp.setattr(export, '_get_supa', lambda: db)
    # Suppress only the existing implicit reminder transport boundary; count it.
    # Calendar and _dogadjaji source selection below remain real implementations.
    mp.setattr(hearings, '_hitni_podsetnici', lambda uid: local_calls.append('reminder_wakeup_double'))
    if state:
        db.tabele = copy.deepcopy(state['tables'])
    else:
        pid = e['case']['id']
        db.tabele['predmeti'] = [
            {'id': pid, 'user_id': e['case']['owner'], 'naziv': e['case']['name'], 'status': 'aktivan', 'case_dna': {}, 'brisanje_zapoceto': None},
            {'id': e['other_case']['id'], 'user_id': e['other_case']['owner'], 'naziv': e['other_case']['name'], 'status': 'aktivan'},
            {'id': e['other_owned_case']['id'], 'user_id': e['other_owned_case']['owner'], 'naziv': e['other_owned_case']['name'], 'status': 'aktivan'}]
        db.tabele['staging_memory'] = [{'id': e['draft']['id'], 'predmet_id': pid, 'user_id': 'uid-A',
            'tip': 'nacrt', 'naziv': e['case']['name'], 'tekst': e['draft']['text'], 'status': 'pending', 'quality_detail': {}}]
        db.tabele['sef_podesavanja'] = [{'id': 'd2-office', 'user_id': 'uid-A',
            'seller_naziv': e['office_header'], 'seller_adresa': 'SYNTHETIC', 'seller_mesto': 'TEST', 'seller_pib': '000000000'}]
        db.tabele['predmet_dokumenti'] = [{'id': e['source']['id'], 'predmet_id': pid, 'user_id': 'uid-A',
            'naziv_fajla': e['source']['filename'], 'tekst_sadrzaj': e['source']['text'], 'storage_path': 'synthetic/d2/original.txt'}]
        for table in ('billing_entries', 'fakture', 'tarifne_stavke_custom', 'timer_sessions', 'predmet_beleske', 'predmet_komentari'):
            db.tabele[table] = []
        db.tabele['predmet_beleske']=[{'id':'00000000-0000-4000-8000-00000000d206','predmet_id':pid,
            'user_id':'uid-A','tekst':e['case']['manual_note']}]
    original = e['source']['text'].encode('utf-8')
    db.storage.from_('documents').upload('synthetic/d2/original.txt', original)
    foreign = copy.deepcopy([x for x in db.tabele['predmeti'] if x['user_id'] == 'uid-B'])
    pid = e['case']['id']
    other_cases = copy.deepcopy([x for x in db.tabele['predmeti'] if x['id'] != pid])
    manual_notes = copy.deepcopy(db.tabele['predmet_beleske'])
    report = {'pid': os.getpid(), 'case_id': pid, 'boundary': 'real ASGI / synthetic Auth and in-memory DB; JSON test snapshot across processes', 'observations': {}}
    obs = report['observations']

    def request(method, path, **kw):
        key = kw.pop('v2_key', None)
        headers = {**A, **({'Idempotency-Key':key} if key else {})}
        r = client.request(method, path, headers=headers, **kw)
        assert r.status_code < 500, (method, path, r.status_code, r.text[:400])
        return r

    try:
        hearing_body = {'predmet_id': pid, 'sud': e['hearing']['court'], 'vreme': e['hearing']['time']}
        if state is None:
            r = request('POST', '/api/rocista', v2_key='00000000-0000-4000-8000-00000000d210', json={**hearing_body, 'datum': e['hearing']['old_date']})
            assert r.status_code == 200, r.text
            old = r.json()['rociste']
            r = request('PATCH', '/api/rocista/' + old['id'], json={'status': 'odlozeno'})
            assert r.status_code == 200, r.text
            r = request('POST', '/api/rocista', v2_key='00000000-0000-4000-8000-00000000d211', json={**hearing_body, 'datum': e['hearing']['new_date']})
            assert r.status_code == 200, r.text
            new = r.json()['rociste']
            refs = {'old_hearing': old['id'], 'new_hearing': new['id']}
        else:
            refs = dict(state['refs'])
        if late_replay:
            assert state is not None
            prior = next(x for x in db.tabele['rocista'] if x['id']==refs['new_hearing'])
            frozen = datetime.fromisoformat(prior['created_at']) + timedelta(seconds=60)
            class LateClock(datetime):
                @classmethod
                def now(cls, tz=None):
                    return frozen.astimezone(tz) if tz else frozen.replace(tzinfo=None)
            mp.setattr(hearings, 'datetime', LateClock)
            obs['controlled_replay_age_seconds'] = 60
        replay = request('POST', '/api/rocista', v2_key=None if unkeyed_replay else '00000000-0000-4000-8000-00000000d211', json={**hearing_body, 'datum': e['hearing']['new_date']})
        assert replay.status_code == 200, replay.text
        obs['hearing_replay'] = {'http': replay.status_code, 'id': replay.json()['rociste']['id'],
            'key_present':not unkeyed_replay, 'idempotent_replayed':replay.headers.get('idempotent-replayed')=='true',
            'scheduled_rows': len([x for x in db.tabele['rocista'] if x['predmet_id']==pid and x['status']=='zakazano'])}
        # Ordinary list and calendar routes, not a patched loader.
        r = request('GET', '/api/rocista', params={'predmet_id': pid})
        assert r.status_code == 200, r.text
        obs['hearings'] = r.json()
        r = request('GET', '/api/kalendar/pregled', params={'od': '2030-03-01', 'do': '2030-03-31'})
        assert r.status_code == 200, r.text
        obs['calendar'] = r.json()
        events, uncertain = reminders._dogadjaji(db, 'uid-A', {pid}, date(2030,3,1), date(2030,3,31))
        obs['reminder_source'] = {'events': events, 'uncertain': sorted(uncertain)}

        before = copy.deepcopy(db.tabele['staging_memory'])
        docx = request('POST', '/api/staging/' + e['draft']['id'] + '/docx')
        assert docx.status_code == 200, docx.text
        with zipfile.ZipFile(io.BytesIO(docx.content)) as z:
            ns = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
            xml = ElementTree.fromstring(z.read('word/document.xml'))
            text = ''.join(xml.itertext())
            first = xml.find('w:body/w:p',ns)
            office_text = ''.join(n.text or '' for n in first.findall('.//w:t',ns))
            alignment = first.find('w:pPr/w:jc',ns)
            centered = alignment is not None and alignment.get('{'+ns['w']+'}val') == 'center'
        obs['word'] = {'http': docx.status_code, 'saved_text_present': e['draft']['text'] in text,
            'letterhead_present': e['office_header'] == office_text and centered,
            'letterhead_location': 'first body paragraph, centered (existing product layout)',
            'draft_unchanged': before == db.tabele['staging_memory'],
            'sha256': hashlib.sha256(docx.content).hexdigest(), 'bytes': len(docx.content)}
        assert db.tabele['staging_memory'] == before
        if output:
            (output/'saved-draft.docx').write_bytes(docx.content)

        if state is None:
            assert db.tabele['billing_entries'] == [] and db.tabele['fakture'] == []
            obs['no_automatic_billing_after_word'] = True
            r = request('POST', '/billing/entries', v2_key='00000000-0000-4000-8000-00000000d212', json={'predmet_id': pid, 'opis': 'SYNTHETIC D2 explicit approval', 'iznos_rsd': float(e['billing']['amount'])})
            assert r.status_code == 200, r.text
            refs['entry'] = r.json()['entry']['id']
            invoice_body = {'predmet_id': pid, 'entry_ids': [refs['entry']], 'klijent_naziv': 'SYNTHETIC D2 CLIENT', 'pdv_stopa': e['billing']['vat_percent']}
            r = request('POST', '/billing/faktura', v2_key='00000000-0000-4000-8000-00000000d213', json=invoice_body)
            assert r.status_code == 200, r.text
            refs['invoice'] = r.json()['faktura']['id']
        invoice_body = {'predmet_id': pid, 'entry_ids': [refs['entry']], 'klijent_naziv': 'SYNTHETIC D2 CLIENT', 'pdv_stopa': e['billing']['vat_percent']}
        v2_repeat = request('POST', '/billing/faktura', v2_key='00000000-0000-4000-8000-00000000d213', json=invoice_body)
        repeat = request('POST', '/billing/faktura', json=invoice_body)
        invoice = next(x for x in db.tabele['fakture'] if x['id'] == refs['invoice'])
        pdf = request('GET', '/billing/faktura/' + refs['invoice'] + '/pdf')
        assert pdf.status_code == 200, pdf.text
        import fitz
        with fitz.open(stream=pdf.content, filetype='pdf') as p:
            pdf_text = ''.join(page.get_text() for page in p)
        obs['invoice'] = {'row': invoice, 'repeat_http': repeat.status_code,
            'v2_replay_http':v2_repeat.status_code, 'v2_idempotent_replayed':v2_repeat.headers.get('idempotent-replayed')=='true',
            'v2_replayed_invoice_id':v2_repeat.json().get('faktura',{}).get('id'),
            'rows': len(db.tabele['fakture']), 'entry_rows': len(db.tabele['billing_entries']),
            'pdf_amount_present': '1,200.50 RSD' in pdf_text, 'pdf_client_present': 'SYNTHETIC D2 CLIENT' in pdf_text}
        if output:
            (output/'draft-invoice.pdf').write_bytes(pdf.content)

        r = request('GET', '/api/export/complete')
        assert r.status_code == 200, r.text
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            names = z.namelist()
            payloads = {n: z.read(n) for n in names}
            docmeta = json.loads(payloads['dokumenti.json'])
        obs['archive'] = {'http': r.status_code, 'members': names,
            'original_members': [n for n,v in payloads.items() if v == original],
            'source_metadata_present': any(x['id'] == e['source']['id'] for x in docmeta),
            'foreign_marker_absent': e['other_case']['name'].encode() not in b''.join(payloads.values()),
            'other_owned_case_included': any(x['id']==e['other_owned_case']['id'] for x in json.loads(payloads['predmeti.json'])),
            'source_sha256': hashlib.sha256(original).hexdigest(), 'stored_original_unchanged': db.storage.from_('documents').download('synthetic/d2/original.txt') == original}
        if output:
            (output/'current-metadata-export.zip').write_bytes(r.content)
        import api
        routes = [{'path': r.path, 'methods': sorted(r.methods or [])} for r in api.app.routes if hasattr(r, 'methods')]
        obs['gmail'] = {'mailbox_write_routes': [r for r in routes if r['path'].startswith('/api/mailboxes') and ('draft' in r['path'] or 'attachment' in r['path'])], 'real_attempt': 'NOT_RUN'}
        obs['denials'] = {'word_foreign_http': client.post('/api/staging/' + e['draft']['id'] + '/docx', headers=B).status_code,
            'invoice_foreign_http': client.get('/billing/faktura/' + refs['invoice'] + '/pdf', headers=B).status_code}
        obs['foreign_case_unchanged'] = foreign == [x for x in db.tabele['predmeti'] if x['user_id'] == 'uid-B']
        obs['other_cases_unchanged'] = other_cases == [x for x in db.tabele['predmeti'] if x['id'] != pid]
        obs['manual_notes_unchanged'] = manual_notes == db.tabele['predmet_beleske']
        obs['processor_calls'] = {'genome_double': len(db.genome_pozivi), 'pipeline_double': len(db.pipeline_pozivi), 'credit_double': len(db.naplate), 'vector_double': len(db.vektori), 'implicit_reminder_wakeup_double': len(local_calls)}
        from tests.beni_night.offline import snapshot
        report['network'] = snapshot()
        return report, {'tables': copy.deepcopy(db.tabele), 'refs': refs}
    finally:
        client.close()
        ocisti()


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--input', type=Path)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--late-replay', action='store_true')
    p.add_argument('--unkeyed-replay', action='store_true')
    args = p.parse_args()
    # Same local CA workaround and fail-fast guard as the established offline runner.
    import certifi
    original = ssl.create_default_context
    def context(*a, **kw):
        if not any(kw.get(k) for k in ('cafile','capath','cadata')):
            kw['cafile'] = certifi.where()
        return original(*a, **kw)
    ssl.create_default_context = context
    from tests.beni_night import offline
    os.environ['VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED']='0'  # isolated child only, never production activation
    # Public fixture-only key, identical across child restarts; never a production credential.
    os.environ['FIELD_ENCRYPTION_KEY']=hashlib.sha256(b'night01-d2-synthetic-only').hexdigest()
    import tests.conftest  # existing synthetic-only import prerequisites, dotenv disabled by guard
    from pytest import MonkeyPatch
    args.output.mkdir(parents=True, exist_ok=False)
    mp = MonkeyPatch()
    try:
        prior = json.loads(args.input.read_text()) if args.input else None
        report, state = observe(mp, prior, args.output, args.late_replay, args.unkeyed_replay)
        (args.output/'report.json').write_text(json.dumps(report, indent=2, ensure_ascii=False, default=json_date)+'\n', encoding='utf-8')
        (args.output/'synthetic-state.json').write_text(json.dumps(state, indent=2, ensure_ascii=False, default=json_date)+'\n', encoding='utf-8')
        assert report['network']['unexpected_outbound_attempts'] == 0
        print('D2_OBSERVATION_SAVED ' + str(args.output))
    finally:
        mp.undo()


if __name__ == '__main__':
    main()
