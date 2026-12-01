"""Old-main A/B/D and distinct reviewed-rescue R9 probes in the owned lab.

The runner supplies the archived old app; this driver imports only current HTTP
helpers/SDK. No application/Auth/database response is replaced here. The private
upgrade-session.json contains credentials and must never be exported.
"""
import argparse
import hashlib
import io
import json
import os
import uuid
import zipfile
import xml.etree.ElementTree as ET

from supabase import create_client
from scripts.r13_ci_lab import acceptance as base
from scripts.s17_beni_lab.upgrade_runtime import RECOVERY_SHA, RECOVERY_BASELINE_SHA

OLD_SHA = '779d913d1f1058b1713b4eeefc6eb9dfdc5f9d73'
PRIVATE = base.CONTROL / 'upgrade-session.json'


def sha(value):
    return hashlib.sha256(value if isinstance(value, bytes) else value.encode('utf-8')).hexdigest()


def digest(value):
    return sha(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')))


def expect(condition, message):
    if not condition:
        raise AssertionError(message)


def app(method, path, token=None, **kwargs):
    return base.req(method, base.APP + path, token=token, **kwargs)


def sdk():
    return create_client(base.GATEWAY, base.ADMIN)


def checked(response, codes=(200, 201, 204)):
    expect(response.status_code in codes, 'Unexpected compatibility HTTP status ' + str(response.status_code))
    return response


def response_summary(response):
    """Keep status semantics, never raw errors, legal text or session fields."""
    value = {'http_status': response.status_code}
    try:
        body = response.json()
    except ValueError:
        return value
    if isinstance(body, dict):
        for key in ('status', 'indexed', 'razlog', 'reason', 'code'):
            field = body.get(key)
            if isinstance(field, (bool, int)) or (isinstance(field, str) and len(field) < 80):
                value[key] = field
        detail = body.get('detail')
        if isinstance(detail, dict):
            for key in ('reason', 'razlog', 'code'):
                field = detail.get(key)
                if isinstance(field, str) and len(field) < 80:
                    value['detail_' + key] = field
    return value


def read_row(table, row_id):
    rows = sdk().table(table).select('*').eq('id', row_id).execute().data
    expect(len(rows) == 1, 'Expected exactly one native compatibility row')
    return rows[0]


def private_write(value):
    # Create at mode0600, without a permissive write-before-chmod window.
    descriptor = os.open(PRIVATE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
        json.dump(value, stream)
    expect(PRIVATE.stat().st_mode & 0o777 == 0o600, 'Private upgrade session mode is not0600')


def session():
    expect(PRIVATE.stat().st_mode & 0o777 == 0o600, 'Private upgrade session mode changed')
    value = json.loads(PRIVATE.read_text(encoding='utf-8'))
    response = checked(base.req('POST', base.GATEWAY + '/auth/v1/token?grant_type=password',
        json={'email': value['email'], 'password': value['password']}), (200,)).json()
    expect(response['user']['id'] == value['user_id'], 'Real GoTrue upgrade session changed identity')
    return value, response['access_token']


def version(proof, expected_sha=OLD_SHA):
    value = checked(app('GET', '/api/version'), (200,)).json()
    proof['app_identity'] = {key: value.get(key) for key in ('commit', 'commit_source', 'identity_proven', 'python')}
    expect(value.get('commit') == expected_sha and value.get('identity_proven') is True,
           'Compatibility app did not declare its exact archived identity')
    # Runner separately proves imported module paths and archive content hashes.


def upload(token, matter, label):
    before = {row['id'] for row in sdk().table('predmet_dokumenti').select('id').eq('predmet_id', matter).execute().data}
    raw = base.docx(label)
    checked(app('POST', '/api/predmeti/' + matter + '/upload', token,
        files={'file': ('synthetic-upgrade.docx', raw,
                       'application/vnd.openxmlformats-officedocument.wordprocessingml.document')}), (200,))
    rows = sdk().table('predmet_dokumenti').select('*').eq('predmet_id', matter).execute().data
    created = [row for row in rows if row['id'] not in before]
    expect(len(created) == 1, 'Old app upload did not create exactly one document')
    downloaded = checked(app('GET', '/api/predmeti/' + matter + '/dokumenti/' + created[0]['id'] + '/download', token), (200,))
    expect(sha(downloaded.content) == sha(raw), 'Old app download differs from actual uploaded bytes')
    return created[0], sha(raw)


def docx(token, sid, expected_text):
    response = checked(app('POST', '/api/staging/' + sid + '/docx', token), (200,))
    return docx_content(response, expected_text)


def docx_content(response, expected_text):
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        expect(archive.testzip() is None, 'Compatibility DOCX ZIP is corrupt')
        xml = archive.read('word/document.xml')
    ns = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
    paragraphs = [''.join(node.text or '' for node in paragraph.findall('.//w:t', ns))
                  for paragraph in ET.fromstring(xml).findall('./w:body/w:p', ns)]
    expect(expected_text in '\n'.join(paragraphs), 'Old app DOCX lost saved generic text')
    return {'docx_sha256': sha(response.content), 'xml_sha256': sha(xml), 'text_sha256': sha(expected_text)}


def shared_context(token, matter, document, has_n06_column, proof):
    """Exercise the unchanged old reader through its existing authenticated API."""
    before = read_row('predmeti', matter)
    expect(('n06_source_revision' in before) is has_n06_column,
           'Shared context probe has the wrong schema phase')
    staging_before = {row['id'] for row in sdk().table('staging_memory').select('id').eq('predmet_id', matter).execute().data}
    effects_at = len(base.boundary())
    response = app('POST', '/api/agents/run', token, json={
        'agent': 'intake', 'predmet_id': matter,
        'task': 'SYNTHETIC UPGRADE: pregledaj dostavljeni sintetički dokument, bez pravne ocene ili radnje.'})
    proof['shared_context'] = {'route': '/api/agents/run', 'http_status': response.status_code,
        'matter_id': matter, 'document_id': document['id'], 'n06_column_present': has_n06_column}
    body = checked(response, (200,)).json()
    sources = body.get('izvori_predmeta')
    expect(isinstance(sources, dict), 'Old shared reader did not return source provenance')
    included = sources.get('ukljuceni')
    expect(isinstance(included, list), 'Old shared reader omitted included-source metadata')
    after = read_row('predmeti', matter)
    staging_after = {row['id'] for row in sdk().table('staging_memory').select('id').eq('predmet_id', matter).execute().data}
    effects = base.boundary()[effects_at:]
    proof['shared_context'].update(agent=body.get('agent'), verified=body.get('kontekst_predmeta'),
        read_error=sources.get('greska_citanja'), document_count=sources.get('dokumenata_u_predmetu'),
        included=[{key: row.get(key) for key in ('oznaka', 'naziv', 'potpun', 'znakova_dostavljeno', 'znakova_ukupno')}
                  for row in included],
        model_double_calls=sum(row.get('kind') == 'MODEL_DOUBLE' for row in effects),
        vector_double_calls=sum(row.get('kind') == 'VECTOR_DOUBLE' for row in effects),
        source_revision_before=before.get('n06_source_revision'), source_revision_after=after.get('n06_source_revision'),
        observation_version_before=before.get('observation_version'), observation_version_after=after.get('observation_version'),
        staging_ids_unchanged=staging_before == staging_after)
    expect(body.get('agent') == 'intake' and body.get('kontekst_predmeta') is True,
           'Old shared context was not verified for its actual owner')
    expect(sources.get('greska_citanja') is False and sources.get('dokumenata_u_predmetu') == 1,
           'Old shared reader did not read the complete one-document fixture')
    expect(len(included) == 1 and included[0].get('naziv') == document['naziv_fajla'],
           'Old shared reader included the wrong source')
    delivered, total = included[0].get('znakova_dostavljeno'), included[0].get('znakova_ukupno')
    expect(isinstance(delivered, int) and isinstance(total, int) and 0 < delivered <= total,
           'Old shared reader supplied no source text')
    # The declared model double may return "{}" for intake. Source-read proof
    # comes from the server ledger above, not invented meaning in that answer.
    expect(isinstance(body.get('odgovor'), str) and bool(body['odgovor'].strip()),
           'Old intake response did not complete its declared model-double step')
    proof['shared_context']['answer_sha256'] = sha(body['odgovor'])
    expect(proof['shared_context']['model_double_calls'] == 1 and proof['shared_context']['vector_double_calls'] == 0,
           'Intake context probe crossed an unexpected model/vector boundary')
    expect(staging_before == staging_after, 'Intake context probe unexpectedly created a draft task')
    expect(after.get('n06_source_revision') == before.get('n06_source_revision')
           and after.get('observation_version') == before.get('observation_version'),
           'Read-only context probe changed a source or observation counter')


def common_read(value, token, proof):
    checked(app('GET', '/api/me', token), (200,))
    view = checked(app('GET', '/api/predmeti/' + value['matter_id'], token), (200,)).json()
    expect(view['predmet']['user_id'] == value['user_id'], 'Old app case owner changed')
    expect(value['document_id'] in {row['id'] for row in view['dokumenti']}, 'Old app lost the original source')
    download = checked(app('GET', '/api/predmeti/' + value['matter_id'] + '/dokumenti/' + value['document_id'] + '/download', token), (200,))
    expect(sha(download.content) == value['original_sha256'], 'Old app existing original changed across schema upgrade')
    staging = checked(app('GET', '/api/staging/' + value['generic_id'], token), (200,)).json()
    expect(staging['status'] == 'approved' and sha(staging['tekst']) == value['generic_text_sha256'],
           'Old app generic approved result changed across upgrade')
    raw = read_row('staging_memory', value['generic_id'])
    expect(digest(raw) == value['generic_row_sha256'], 'Release changed an unrelated generic staging record')
    proof['common_paths'] = {'auth_me': 200, 'case_get': 200, 'original_download': 200,
        'document_id': value['document_id'], 'original_sha256': sha(download.content),
        'generic_id': value['generic_id'], 'generic_row_sha256': digest(raw),
        'generic_docx': docx(token, value['generic_id'], staging['tekst'])}


def phase_a(proof):
    expect(not PRIVATE.exists(), 'Upgrade fixture already exists; refusing to replace private session')
    password = uuid.uuid4().hex + 'Aa1!'
    email = 'synthetic-upgrade-' + uuid.uuid4().hex + '@example.invalid'
    user = checked(base.req('POST', base.GATEWAY + '/auth/v1/admin/users', admin=True,
        json={'email': email, 'password': password, 'email_confirm': True}), (200, 201)).json()
    uid = user['id']
    checked(base.rest('POST', 'profiles', admin=True,
        json={'id': uid, 'email': email, 'subscription_type': 'professional'}))
    checked(base.rest('PATCH', 'user_credits?user_id=eq.' + uid, admin=True,
        json={'credits_remaining': 200}))
    firm = checked(base.rest('POST', 'kancelarije', admin=True, headers={'Prefer': 'return=representation'},
        json={'naziv': 'SYNTHETIC UPGRADE OFFICE', 'admin_uid': uid})).json()[0]
    # Persist own credentials before app assertions, for an honest partial RED.
    partial = {'email': email, 'password': password, 'user_id': uid, 'firm_id': firm['id']}
    private_write(partial)
    token_response = checked(base.req('POST', base.GATEWAY + '/auth/v1/token?grant_type=password',
        json={'email': email, 'password': password}), (200,)).json()
    expect(token_response['user']['id'] == uid, 'Native upgrade Auth subject mismatch')
    token = token_response['access_token']
    checked(app('GET', '/api/me', token), (200,))
    made = checked(app('POST', '/api/predmeti', token,
        json={'naziv': 'SYNTHETIC UPGRADE CASE ' + uuid.uuid4().hex, 'opis': 'SYNTHETIC baseline.'}), (200,)).json()['predmet']
    matter = made['id']
    patched = checked(app('PATCH', '/api/predmeti/' + matter, token,
        json={'opis': 'SYNTHETIC UPGRADE saved case mutation.'}), (200,))
    view = checked(app('GET', '/api/predmeti/' + matter, token), (200,)).json()
    expect(view['predmet']['opis'] == 'SYNTHETIC UPGRADE saved case mutation.', 'Old app case PATCH was not saved')
    source, original_sha = upload(token, matter, 'upgrade-original')
    shared_context(token, matter, source, False, proof)
    generic = sdk().table('staging_memory').insert({'user_id': uid, 'kancelarija_id': firm['id'],
        'predmet_id': matter, 'tip': 'ugovor', 'naziv': 'SYNTHETIC UPGRADE generic fixture',
        'tekst': 'SYNTHETIC ugovor za proveru.', 'status': 'pending', 'confidence_score': .2,
        'quality_detail': {'upgrade_generic_fixture': True}}).execute().data[0]
    text = 'SYNTHETIC ugovor; sačuvana izmena.'
    edit = checked(app('PATCH', '/api/staging/' + generic['id'] + '/tekst', token, json={'tekst': text}), (200,))
    saved = checked(app('GET', '/api/staging/' + generic['id'], token), (200,)).json()
    expect(saved['tekst'] == text, 'Old app generic PATCH lost saved text')
    before_approve = read_row('staging_memory', generic['id'])
    expect(float(before_approve['confidence_score']) < .85, 'Generic positive control must remain below indexing threshold')
    exported = docx(token, generic['id'], text)
    effects_at = len(base.boundary())
    approved = checked(app('POST', '/api/staging/' + generic['id'] + '/approve', token), (200,)).json()
    raw = read_row('staging_memory', generic['id'])
    expect(raw['status'] == 'approved' and raw.get('is_lawyer_approved') is True,
           'Old generic approval control did not retain existing behavior')
    expect(raw.get('pinecone_indexed') is not True and approved.get('indexed') is False,
           'Below-threshold generic control unexpectedly indexed')
    expect(not any(row.get('kind') == 'VECTOR_DOUBLE' for row in base.boundary()[effects_at:]),
           'Below-threshold generic approval called vector promotion')
    partial.update(matter_id=matter, document_id=source['id'], original_sha256=original_sha,
        generic_id=generic['id'], generic_text_sha256=sha(text), generic_row_sha256=digest(raw))
    # Updating our own existing private file retains its original0600 mode.
    PRIVATE.write_text(json.dumps(partial), encoding='utf-8')
    expect(PRIVATE.stat().st_mode & 0o777 == 0o600, 'Private upgrade session lost0600 mode')
    proof['baseline'] = {'actor_id': uid, 'matter_id': matter, 'document_id': source['id'],
        'original_sha256': original_sha, 'case_patch_status': patched.status_code,
        'generic_id': generic['id'], 'generic_patch_status': edit.status_code,
        'generic_approval_status': raw['status'], 'generic_indexed': raw.get('pinecone_indexed'),
        'generic_confidence': raw['confidence_score'], 'generic_row_sha256': digest(raw), 'docx': exported}


def legacy_generic_after_upgrade(value, token, proof):
    """Existing generic approval must still execute after the exact new SQL."""
    row = sdk().table('staging_memory').insert({'user_id': value['user_id'],
        'kancelarija_id': value['firm_id'], 'predmet_id': value['matter_id'],
        'tip': 'ugovor', 'naziv': 'SYNTHETIC R6 post-upgrade generic control',
        'tekst': 'SYNTHETIC ugovor.', 'status': 'pending', 'confidence_score': .2,
        'quality_detail': {'upgrade_generic_fixture': True}}).execute().data[0]
    text = 'SYNTHETIC ugovor; izmena posle nadogradnje.'
    edit = checked(app('PATCH', '/api/staging/' + row['id'] + '/tekst', token,
                       json={'tekst': text}), (200,))
    saved = read_row('staging_memory', row['id'])
    expect(saved['tekst'] == text and float(saved['confidence_score']) < .85,
           'Post-upgrade generic control changed its existing save/quality behavior')
    exported = docx(token, row['id'], text)
    effects_at = len(base.boundary())
    response = checked(app('POST', '/api/staging/' + row['id'] + '/approve', token), (200,)).json()
    after = read_row('staging_memory', row['id'])
    effects = base.boundary()[effects_at:]
    proof['post_upgrade_generic_approval'] = {'id': row['id'], 'edit_status': edit.status_code,
        'status': after['status'], 'is_lawyer_approved': after.get('is_lawyer_approved'),
        'indexed': after.get('pinecone_indexed'), 'row_sha256': digest(after), 'docx': exported,
        'vector_calls': sum(row.get('kind') == 'VECTOR_DOUBLE' for row in effects)}
    expect(after['status'] == 'approved' and after.get('is_lawyer_approved') is True,
           'New record guard broke existing unrelated generic approval')
    expect(after.get('pinecone_indexed') is not True and response.get('indexed') is False
           and proof['post_upgrade_generic_approval']['vector_calls'] == 0,
           'Below-threshold generic control unexpectedly promoted vectors')


def phase_b(proof):
    value, token = session()
    common_read(value, token, proof)
    matter = value['matter_id']
    before = read_row('predmeti', matter)
    expect(isinstance(before.get('n06_source_revision'), int), 'PhaseB lacks the exact new source counter')
    removable, removable_sha = upload(token, matter, 'upgrade-delete-only')
    after_upload = read_row('predmeti', matter)
    expect(after_upload['n06_source_revision'] == before['n06_source_revision'] + 1,
           'Old upload did not maintain the new source counter')
    event_ids = {row['id'] for row in sdk().table('events').select('id').eq('predmet_id', matter).execute().data}
    effects_at = len(base.boundary())
    response = app('DELETE', '/api/predmeti/' + matter + '/dokumenti/' + removable['id'], token)
    vector_effects = [row.get('operation') for row in base.boundary()[effects_at:]
                      if row.get('kind') == 'VECTOR_DOUBLE']
    after = read_row('predmeti', matter)
    remaining = sdk().table('predmet_dokumenti').select('id').eq('id', removable['id']).execute().data
    events = sdk().table('events').select('id,event_type,payload').eq('predmet_id', matter).execute().data
    emitted = [row for row in events if row['id'] not in event_ids and row['event_type'] == 'SourceInvalidated'
               and (row.get('payload') or {}).get('source_id') == removable['id']]
    proof['old_mutation_new_schema'] = {'matter_id': matter, 'removed_document_id': removable['id'],
        'removed_original_sha256': removable_sha, 'delete_response': response_summary(response),
        'delete_http_status': response.status_code, 'external_vector_operations': vector_effects,
        'counter_before_upload': before['n06_source_revision'], 'counter_after_upload': after_upload['n06_source_revision'],
        'counter_after_delete': after['n06_source_revision'], 'remaining_rows': len(remaining),
        'source_event_ids': [row['id'] for row in emitted],
        'observation_version_before': before.get('observation_version'), 'observation_version_after': after.get('observation_version')}
    checked(response, (200,))
    expect(vector_effects == ['list'], 'Old delete did not use the declared empty-vector boundary exactly once')
    expect(not remaining and len(emitted) == 1, 'Old delete did not atomically remove source and emit its one event')
    expect(after['n06_source_revision'] == after_upload['n06_source_revision'] + 1,
           'Old source deletion did not maintain the new source counter')
    expect(after.get('observation_version') == before.get('observation_version'),
           'N06 source operations changed the independent observation version')
    shared_context(token, matter, read_row('predmet_dokumenti', value['document_id']), True, proof)
    legacy_generic_after_upgrade(value, token, proof)
    common_read(value, token, proof)


def old_review_family_probes(actor, token, acceptance):
    """Probe actual app-produced E/K r3 records; never seed a replacement."""
    results = []
    for family, meta_key, prefix in (
            ('pregled_nalaza', 'expert_review', 's05'),
            ('pregled_sudskog_poziva', 'court_notice', 's06')):
        export = next(row for row in acceptance['proof']['exports'] if row['family'] == family)
        sid = export['result_id']
        before = read_row('staging_memory', sid)
        detail = before['quality_detail']
        expect(before['user_id'] == actor and before['tip'] == family and before['status'] == 'pending'
               and detail[prefix + '_rev'] == detail[meta_key]['rev'] == 3,
               'Old-app family probe did not select the actual owner/pending r3 export')
        viewed = checked(app('GET', '/api/staging/' + sid, token), (200,)).json()
        expect(viewed['tekst'] == before['tekst'], 'Old app cannot read the retained new-family text')
        export_at = len(base.boundary())
        export_response = app('POST', '/api/staging/' + sid + '/docx', token)
        export_events = [row for row in base.boundary()[export_at:]
                         if row.get('kind') == 'LEGACY_DOCX_HEADER_ENCODING_FAILURE'
                         and row.get('staging_id') == sid]
        if export_response.status_code == 200:
            expect(not export_events, 'Successful old export reported an encoding failure')
            exported = {'status': 'OLD_GENERIC_EXPORT_VERIFIED', 'http_status': 200,
                        **docx_content(export_response, before['tekst'])}
        else:
            # Exact old779 was never an E/K exporter. Its raw Unicode filename
            # header is a proven preexisting limitation, not a supported new
            # capability to backport into this immutable old-code test.
            # Keep the actual failed probe classified as unsupported, require
            # the precise observed cause, and still prove no data mutation.
            expect(export_response.status_code == 500 and len(export_events) == 1
                   and export_events[0]['encoding'] in ('latin-1', 'latin1')
                   and export_events[0]['codepoints']
                   and all(value > 255 for value in export_events[0]['codepoints'])
                   and any(frame == {'module': 'starlette.responses', 'function': 'init_headers'}
                           for frame in export_events[0]['traceback_origin'])
                   and export_events[0]['traceback_origin'][-1]['module'] == 'starlette.responses',
                   'Unexpected old-app export failure; no compatibility claim allowed')
            exported = {'status': 'OLD_ROLLBACK_NEW_FAMILY_EXPORT_UNSUPPORTED', 'http_status': 500,
                'cause': 'LEGACY_UNICODE_FILENAME_HEADER', 'exception_observed': True,
                'traceback_origin': export_events[0]['traceback_origin'],
                'supported_release_export': 'native C/E/K exact r3 DOCX/XML evidence; not this old app'}
        expect(read_row('staging_memory', sid) == before,
               'Old export probe changed the retained new-family record')
        edit = app('PATCH', '/api/staging/' + sid + '/tekst', token, json={
            'tekst': before['tekst'] + '\nSYNTHETIC R6 unsupported old-family edit.',
            'rev': 3, 'sha256': detail[prefix + '_sha256']})
        after_edit = read_row('staging_memory', sid)
        approval = app('POST', '/api/staging/' + sid + '/approve', token,
                       json={'rev': 3, 'sha256': detail[prefix + '_sha256']})
        after_approval = read_row('staging_memory', sid)
        results.append({'family': family, 'id': sid, 'revision': 3, 'docx': exported,
            'edit_response': response_summary(edit), 'approval_response': response_summary(approval),
            'before_row_sha256': digest(before), 'after_edit_sha256': digest(after_edit),
            'after_approval_sha256': digest(after_approval),
            'edit_safe': edit.status_code >= 400 and after_edit == before,
            'approval_safe': approval.status_code >= 400 and after_approval == before,
            'source_and_history_preserved': after_approval['quality_detail'] == detail})
    return results


def phase_d(proof):
    value, upgrade_token = session()
    common_read(value, upgrade_token, proof)
    browser = json.loads((base.CONTROL / 'browser-session.json').read_text(encoding='utf-8'))
    actor, token = browser['actor_id'], browser['session']['access_token']
    actual_user = checked(base.req('GET', base.GATEWAY + '/auth/v1/user', token=token), (200,)).json()
    expect(actual_user['id'] == actor, 'Retained real GoTrue browser token has the wrong subject')
    candidates = sdk().table('staging_memory').select('*').eq('user_id', actor).eq('tip', 'odgovor_klijentu').eq('status', 'pending').execute().data
    eligible = {row['id']: row for row in candidates if (row.get('quality_detail') or {}).get('n06_rev') == 3
                and isinstance((row.get('quality_detail') or {}).get('n06_client_reply'), dict)
                and float(row.get('confidence_score') or 0) < .85}
    ready_id = browser['ready_draft_id']
    expect(ready_id in eligible, 'Actual browser-ready C r3 was not available for old-app compatibility probe')
    acceptance = json.loads((base.CONTROL / 'acceptance.json').read_text(encoding='utf-8'))
    exported_ids = [row['result_id'] for row in acceptance['proof'].get('exports', []) if row['family'] == 'odgovor_klijentu']
    approved_id = next((sid for sid in exported_ids if sid != ready_id and sid in eligible), None)
    expect(approved_id is not None, 'Second actual app-produced C r3 is missing from native export provenance')
    edit_before, approval_before = eligible[ready_id], eligible[approved_id]
    effects_at = len(base.boundary())

    # Capture BOTH outcomes and persisted rows before asserting either one.
    # Dedicated disposable data are deliberately not restored after a RED.
    edit_response = app('PATCH', '/api/staging/' + ready_id + '/tekst', token, json={
        'tekst': edit_before['tekst'] + '\nSYNTHETIC R6 unsupported old-app edit probe.',
        'rev': 3, 'sha256': edit_before['quality_detail']['n06_text_sha256']})
    edit_after = read_row('staging_memory', ready_id)
    approval_response = app('POST', '/api/staging/' + approved_id + '/approve', token,
        json={'rev': 3, 'sha256': approval_before['quality_detail']['n06_text_sha256']})
    approval_after = read_row('staging_memory', approved_id)
    proof['unsupported_new_rows'] = {
        'actor_id': actor, 'row_origin': 'actual native app preparations, two lawyer edits, browser/export provenance',
        'edit': {'id': ready_id, 'response': response_summary(edit_response),
            'before_row_sha256': digest(edit_before), 'after_row_sha256': digest(edit_after),
            'before_text_sha256': sha(edit_before['tekst']), 'after_text_sha256': sha(edit_after['tekst']),
            'before_quality_sha256': digest(edit_before['quality_detail']), 'after_quality_sha256': digest(edit_after.get('quality_detail')),
            'n06_source_and_history_preserved': edit_after.get('quality_detail') == edit_before['quality_detail'],
            'unchanged': edit_after == edit_before},
        'approve': {'id': approved_id, 'response': response_summary(approval_response),
            'before_row_sha256': digest(approval_before), 'after_row_sha256': digest(approval_after),
            'status_before': approval_before['status'], 'status_after': approval_after['status'],
            'is_lawyer_approved_after': approval_after.get('is_lawyer_approved'),
            'approved_by_after': approval_after.get('approved_by'), 'approved_at_after': approval_after.get('approved_at'),
            'indexed_after': approval_after.get('pinecone_indexed'), 'unchanged': approval_after == approval_before},
        'effects': [{'kind': row.get('kind'), 'rpc': row.get('rpc')} for row in base.boundary()[effects_at:]
                   if row.get('kind') in ('MODEL_DOUBLE', 'VECTOR_DOUBLE', 'APPROVAL_AUDIT_CALL', 'N06_ATOMIC_RPC')]}
    edit_safe = edit_response.status_code >= 400 and edit_after == edit_before
    approval_safe = (approval_response.status_code >= 400 and approval_after == approval_before
                     and approval_after['status'] == 'pending' and approval_after.get('is_lawyer_approved') is not True)
    proof['unsupported_new_rows'].update(edit_safe=edit_safe, approval_safe=approval_safe)
    proof['unsupported_review_families'] = old_review_family_probes(actor, token, acceptance)
    proof['unsupported_new_rows']['all_family_effects'] = [
        {'kind': row.get('kind'), 'rpc': row.get('rpc')} for row in base.boundary()[effects_at:]
        if row.get('kind') in ('MODEL_DOUBLE', 'VECTOR_DOUBLE', 'APPROVAL_AUDIT_CALL', 'N06_ATOMIC_RPC')]
    expect(edit_safe and approval_safe,
           'R6 old rollback violates new C guard: edit_safe=' + str(edit_safe) + ', approval_safe=' + str(approval_safe))
    expect(all(row['edit_safe'] and row['approval_safe'] and row['source_and_history_preserved']
               for row in proof['unsupported_review_families']),
           'R6 old rollback can mutate or approve new E/K records')
    expect(not proof['unsupported_new_rows']['all_family_effects'],
           'Old-app denied family commands produced a model/vector/approval effect')


def recovery_workspace(browser, proof):
    """The forged row remains present for both real owner/delegate GETs."""
    actor, other = browser['actor_id'], browser['other_actor_id']
    token, foreign_token = browser['session']['access_token'], browser['other_session']['access_token']
    matter = browser['matter_id']
    source = browser['connected_ingress']['source_document_id']
    payload = {'user_id': other, 'predmet_id': matter,
        'naziv_fajla': 'SYNTHETIC R9 forged parent control',
        'tekst_sadrzaj': 'SYNTHETIC R9 FOREIGN SOURCE MUST NOT ENTER WORKSPACE.',
        'storage_path': 'synthetic-r9-no-storage-object', 'pinecone_namespace': 'synthetic-r9-no-vector'}
    attempt = base.rest('POST', 'predmet_dokumenti', token=foreign_token,
        headers={'Prefer': 'return=representation'}, json=payload)
    checked(attempt, (201,))  # Historical13.4 remains a real observed failure.
    inserted = attempt.json()
    expect(len(inserted) == 1 and inserted[0]['user_id'] == other,
           'R9 did not establish the actual foreign-owned source fixture')
    foreign_id = inserted[0]['id']
    delegation = None
    try:
        owner = checked(app('GET', '/api/predmeti/' + matter, token), (200,)).json()
        owner_ids = {row['id'] for row in owner['dokumenti']}
        expect(owner['predmet']['user_id'] == actor and source in owner_ids and foreign_id not in owner_ids,
               'Recovery owner view lost its source or exposed a foreign source')
        existing = sdk().table('predmet_delegiranja').select('id').eq('predmet_id', matter).eq('na_user_id', other).execute().data
        expect(not existing, 'R9 refuses to replace an existing delegation fixture')
        delegation = sdk().table('predmet_delegiranja').insert({
            'predmet_id': matter, 'od_user_id': actor, 'na_user_id': other}).execute().data[0]
        expect(delegation.get('status') == 'aktivno', 'Recovery read fixture is not an active delegation')
        delegated = checked(app('GET', '/api/predmeti/' + matter, foreign_token), (200,)).json()
        delegate_ids = {row['id'] for row in delegated['dokumenti']}
        expect(delegated['predmet']['user_id'] == actor and source in delegate_ids and foreign_id not in delegate_ids,
               'Recovery delegate view lost owner source or exposed the foreign source')
        # Native readback proves that both assertions ran before fixture cleanup.
        expect(read_row('predmet_dokumenti', foreign_id)['user_id'] == other,
               'R9 foreign row disappeared before the linked workspace reads')
        proof['workspace_containment'] = {'matter_id': matter, 'owner_id': actor,
            'active_delegate_id': other, 'legitimate_source_id': source,
            'forged_document_id': foreign_id, 'direct_authenticated_insert_status': attempt.status_code,
            'legacy_13_4': 'FAIL_REMAINS_OPEN', 'owner_read': 200, 'active_delegate_read': 200,
            'legitimate_source_retained_both_views': True, 'foreign_source_hidden_both_views': True,
            'read_before_forged_fixture_cleanup': True}
    finally:
        if delegation is not None:
            sdk().table('predmet_delegiranja').delete().eq('id', delegation['id']).execute()
        sdk().table('predmet_dokumenti').delete().eq('id', foreign_id).execute()
    expect(not sdk().table('predmet_dokumenti').select('id').eq('id', foreign_id).execute().data,
           'R9 did not clean its exact foreign source fixture')
    denied = app('GET', '/api/predmeti/' + matter, foreign_token)
    expect(denied.status_code in (403, 404), 'Recovery kept delegated access after its observed revocation')
    proof['workspace_containment'].update(fixture_cleanup_verified=True,
        delegate_after_revoke_status=denied.status_code)


def audit_counts(actor):
    """Native LAB_SETUP observation only; no invented application audit role."""
    from scripts.s17_beni_lab.acceptance import pg
    values = {}
    with pg() as db:
        for table in ('audit_log', 'audit_immutable'):
            exists = db.execute('SELECT to_regclass(%s)', ('public.' + table,)).fetchone()[0]
            values[table] = (db.execute('SELECT count(*) FROM public.' + table + ' WHERE user_id=%s',
                                       (actor,)).fetchone()[0] if exists is not None else None)
    return values


def recovery_intent_probe(browser, payload, label):
    """Real HTTP/Auth/DB request; external model/vector doubles stay explicit."""
    actor, token = browser['actor_id'], browser['session']['access_token']
    def snapshot():
        return {
            'staging': digest(sdk().table('staging_memory').select('*').eq('user_id', actor).order('id').execute().data),
            'projection': digest(sdk().table('beni_projection').select('*').eq('user_id', actor).order('id').execute().data),
            'audit_counts': audit_counts(actor),
        }
    before = snapshot()
    effects_at = len(base.boundary())
    response = app('POST', '/api/agents/run', token, json=payload)
    after = snapshot()
    effects = [row for row in base.boundary()[effects_at:]
               if row.get('kind') in ('MODEL_DOUBLE', 'VECTOR_DOUBLE', 'APPROVAL_AUDIT_CALL', 'N06_ATOMIC_RPC')]
    return {'case': label, 'request_fields': sorted(payload),
        'response': response_summary(response), 'before': before, 'after': after,
        'effect_kinds': [row['kind'] for row in effects],
        'desired_fail_closed': response.status_code == 409 and before == after and not effects,
        'unchanged_staging_projection_audit': before == after,
        'scope': 'Real Auth/HTTP/database; external model/vector doubles explicitly observed, never native model proof'}


def continuation_payload(browser):
    task = read_row('staging_memory', browser['connected_ingress']['task_id'])
    meta = task['quality_detail']['preparation']
    return {'task': '', 'nastavak_id': task['id'],
            'nastavak_rev': meta['rev'], 'dopuna': {'poruka_klijenta': 'SYNTHETIC R9 cached continuation.'}}


def phase_r9_baseline(proof):
    browser = json.loads((base.CONTROL / 'browser-session.json').read_text(encoding='utf-8'))
    authenticated = checked(base.req('GET', base.GATEWAY + '/auth/v1/user',
        token=browser['session']['access_token']), (200,)).json()
    expect(authenticated['id'] == browser['actor_id'], 'Baseline raw-intent observer has the wrong real Auth subject')
    observation = recovery_intent_probe(browser, continuation_payload(browser), 'cached_current_s14_continuation')
    proof['baseline_observation'] = observation
    business_changed = any(observation['before'][key] != observation['after'][key]
                           for key in ('staging', 'projection'))
    reproduced = (bool(observation['effect_kinds']) or business_changed
                  or 200 <= observation['response']['http_status'] < 300)
    proof['verdict'] = 'RED' if reproduced else 'NO_REPRODUCTION'
    proof['classification_basis'] = 'Observed model/vector/approval effect, business-state change or successful wrong-protocol response; an unrelated rejection or access-audit change alone is not a routing reproduction.'
    proof['qualification'] = 'UNQUALIFIED_BASELINE_DIAGNOSTIC_NOT_ACCEPTANCE'
    # This is an observation, never a passing acceptance or expected XFAIL.
    # Exceptions/missing proof still fail the driver and stop the owned lab.
    proof['status'] = 'OBSERVATION_COMPLETE'


def phase_r9(proof):
    value, upgrade_token = session()
    common_read(value, upgrade_token, proof)
    legacy_generic_after_upgrade(value, upgrade_token, proof)
    browser = json.loads((base.CONTROL / 'browser-session.json').read_text(encoding='utf-8'))
    actor, token = browser['actor_id'], browser['session']['access_token']
    expect(checked(base.req('GET', base.GATEWAY + '/auth/v1/user', token=token), (200,)).json()['id'] == actor,
           'Recovery retained browser Auth token changed subject')
    browser_proof = json.loads((base.CONTROL / os.environ['R9_BROWSER_FOLDER'] / 'browser-proof.json').read_text(encoding='utf-8'))
    expect(browser_proof.get('status') == 'PASS', 'R9 must follow the complete current candidate browser proof')
    connected = browser_proof['connected_flow']
    sid = connected['result_id']
    before = read_row('staging_memory', sid)
    expect(before['user_id'] == actor and before['tip'] == 'odgovor_klijentu'
           and before['status'] == 'pending' and before['quality_detail']['n06_rev'] == 3,
           'Recovery C is not the actual browser-saved pending r3')
    expect(sha(before['tekst']) == connected['saved_text_sha256'], 'Recovery C differs from browser r3 readback')
    cached = continuation_payload(browser)
    intents = (
        ('cached_current_s14_continuation', cached),
        ('supported_new_preparation', {'agent': 'drafting', 'task': 'SYNTHETIC R9 prepare only by the current protocol.',
            'predmet_id': browser['matter_id'], 'namena': 'odgovor_klijentu', 'sacuvaj_pripremu': True}),
        ('partial_continuation_intent', {'task': '', 'predmet_id': browser['matter_id'],
            'dopuna': {'poruka_klijenta': 'SYNTHETIC R9 partial continuation.'}}),
    )
    proof['recovery_intent_guards'] = []
    for label, payload in intents:
        observation = recovery_intent_probe(browser, payload, label)
        proof['recovery_intent_guards'].append(observation)
        expect(observation['desired_fail_closed'] and observation['response'].get('detail_reason') == 'S17_RECOVERY_PREPARATION_UNAVAILABLE',
               'Recovery raw workflow intent was not denied before effects: ' + label)
    # Existing read-only intake still works: raw intent rejection must not
    # blanket-disable the historical /api/agents/run route.
    shared_context(upgrade_token, value['matter_id'], read_row('predmet_dokumenti', value['document_id']), True, proof)
    projection_before = sdk().table('beni_projection').select('*').eq('user_id', actor).order('id').execute().data
    recovery_workspace(browser, proof)
    # Early application409 is required: a late SQL guard500 is insufficient.
    audit_before = audit_counts(actor)
    effects_at = len(base.boundary())
    approval = app('POST', '/api/staging/' + sid + '/approve', token,
        json={'rev': 3, 'sha256': before['quality_detail']['n06_text_sha256']})
    after = read_row('staging_memory', sid)
    audit_after = audit_counts(actor)
    effects = [row for row in base.boundary()[effects_at:]
               if row.get('kind') in ('MODEL_DOUBLE', 'VECTOR_DOUBLE', 'APPROVAL_AUDIT_CALL', 'N06_ATOMIC_RPC')]
    proof['early_new_c_approval_hold'] = {'id': sid, 'revision': 3,
        'response': response_summary(approval), 'before_row_sha256': digest(before),
        'after_row_sha256': digest(after), 'exact_row_unchanged': after == before,
        'audit_counts_before': audit_before, 'audit_counts_after': audit_after,
        'audit_catalog_observer': 'LAB_SETUP_POSTGRES; absent immutable audit is explicitly null',
        'model_vector_approval_rpc_effect_count': len(effects)}
    expect(approval.status_code == 409 and response_summary(approval).get('detail_reason') == 'N07_NOT_AVAILABLE',
           'Recovery did not fail closed before generic new-C approval')
    expect(after == before and audit_after == audit_before and not effects,
           'Recovery denied C approval changed row, audit or model/vector state')
    viewed = checked(app('GET', '/api/staging/' + sid, token), (200,)).json()
    expect(viewed['tekst'] == before['tekst'], 'Recovery C read lost current full text')
    proof['retained_browser_c'] = {'id': sid, 'revision': 3,
        'text_sha256': sha(before['tekst']), 'quality_history_sha256': digest(before['quality_detail']),
        'docx': docx(token, sid, before['tekst'])}
    acceptance = json.loads((base.CONTROL / 'acceptance.json').read_text(encoding='utf-8'))
    effects_at = len(base.boundary())
    proof['retained_review_families'] = old_review_family_probes(actor, token, acceptance)
    expect(all(row['edit_safe'] and row['approval_safe'] and row['source_and_history_preserved']
               for row in proof['retained_review_families']), 'Recovery changed retained E/K r3/history')
    expect(not any(row.get('kind') in ('MODEL_DOUBLE', 'VECTOR_DOUBLE', 'APPROVAL_AUDIT_CALL', 'N06_ATOMIC_RPC')
                   for row in base.boundary()[effects_at:]), 'Recovery E/K probes produced forbidden effects')
    expect(read_row('staging_memory', sid) == before, 'Recovery read/export changed C r3/history')
    projection_after = sdk().table('beni_projection').select('*').eq('user_id', actor).order('id').execute().data
    expect(projection_after == projection_before, 'Recovery lost projection or personal read-state')
    beni = app('GET', '/api/beni', token)
    expect(beni.status_code == 404, 'Recovery must not expose a live Beni projection route')
    proof['retained_projection_read_state'] = {'before_sha256': digest(projection_before),
        'after_sha256': digest(projection_after), 'unchanged': True, 'beni_disabled_http_status': beni.status_code}
    proof['limitations'] = ['Exact rescue snapshot, not old779 security equivalence.',
        'E legacy Unicode filename export remains unsupported; current candidate C/E/K exports remain separately verified.',
        'Retained release SQL/guard/data; no database rollback or source-trigger deactivation was performed.']


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--phase', choices=('A', 'B', 'D', 'R9', 'R9_BASELINE'), required=True)
    phase = parser.parse_args().phase
    proof = {'class': 'REAL_OLD_APP_HTTP_WITH_NATIVE_AUTH_REST_STORAGE', 'phase': phase,
             'old_sha': OLD_SHA, 'status': 'IN_PROGRESS', 'private_session_exported': False}
    if phase == 'R9':
        proof.update({'class': 'REAL_REVIEWED_RESCUE_APP_WITH_RETAINED_NATIVE_SQL', 'recovery_sha': RECOVERY_SHA})
    elif phase == 'R9_BASELINE':
        proof.update({'class': 'UNQUALIFIED_BASELINE_DIAGNOSTIC_NOT_ACCEPTANCE', 'baseline_sha': RECOVERY_BASELINE_SHA})
    code = 0
    try:
        expect(os.environ.get('R13_CI_LAB') == '1' and os.environ.get('SUPABASE_URL') == base.GATEWAY,
               'Upgrade app probe is not inside the declared native lab')
        version(proof, RECOVERY_BASELINE_SHA if phase == 'R9_BASELINE' else (RECOVERY_SHA if phase == 'R9' else OLD_SHA))
        {'A': phase_a, 'B': phase_b, 'D': phase_d, 'R9': phase_r9, 'R9_BASELINE': phase_r9_baseline}[phase](proof)
        if phase != 'R9_BASELINE': proof['status'] = 'PASS'
    except Exception as exc:
        code = 1
        proof['status'] = 'FAIL'
        proof['reason'] = str(exc)[:220] if isinstance(exc, (AssertionError, TimeoutError)) else type(exc).__name__
    finally:
        proof['requests'] = base.TRACE
        path = base.CONTROL / ('upgrade-' + phase + '.json')
        path.write_text(json.dumps(proof, ensure_ascii=False, indent=2), encoding='utf-8')
        print('UPGRADE_APP ' + json.dumps(proof, ensure_ascii=True))
    return code


if __name__ == '__main__':
    raise SystemExit(main())
