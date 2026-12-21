"""D2 freezes expectations and records gaps, without pretending baseline == acceptance."""
import json
import os
from pathlib import Path
import subprocess
import sys
from decimal import Decimal

import pytest

from tests.night01_d2_probe import expectations


def assert_word(report, expected):
    word = report['observations']['word']
    assert word['saved_text_present'] and word['letterhead_present'] and word['draft_unchanged']


def assert_invoice(report, expected):
    invoice = report['observations']['invoice']
    row = invoice['row']
    assert row['predmet_id'] == expected['case']['id']
    assert row['user_id'] == expected['case']['owner']
    assert row['status'] == expected['billing']['invoice_status']
    assert Decimal(str(row['iznos_sa_pdv'])) == Decimal(expected['billing']['amount'])
    assert invoice['rows'] == invoice['entry_rows'] == 1
    assert invoice['repeat_http'] == 409
    assert invoice['v2_replay_http'] == 200 and invoice['v2_idempotent_replayed']
    assert invoice['v2_replayed_invoice_id'] == row['id']
    assert invoice['pdf_amount_present'] and invoice['pdf_client_present']


def assert_full_archive(report, expected):
    archive = report['observations']['archive']
    assert len(archive['original_members']) == 1, 'D2_ARCHIVE_ORIGINAL_MISSING'
    assert archive['source_metadata_present'] and archive['foreign_marker_absent']


def assert_hearing_replay(report):
    assert report['observations']['hearing_replay']['scheduled_rows'] == 1, 'D2_DELAYED_REPLAY_DUPLICATE'


def assert_postponed(report, expected):
    o = report['observations']
    rows = o['hearings']['rocista']
    assert len(rows) == 2
    assert {(r['datum'],r['status']) for r in rows} == {
        (expected['hearing']['old_date'],'odlozeno'), (expected['hearing']['new_date'],'zakazano')}
    current = next(r for r in rows if r['status']=='zakazano')
    assert [r['id'] for r in o['reminder_source']['events']] == [current['id']]
    assert {(r['datum'],r['detalji']['status']) for r in o['calendar']['dogadjaji']} == {
        (expected['hearing']['old_date'],'odlozeno'), (expected['hearing']['new_date'],'zakazano')}


def test_frozen_manifest_covers_all_four_outputs_and_invariants():
    e = expectations()
    assert len(e['cases']) == len({x['id'] for x in e['cases']}) == 7
    assert {'D2-WORD','D2-GMAIL','D2-INVOICE','D2-ARCHIVE'} <= {x['id'] for x in e['cases']}
    assert e['case']['id'] != e['other_case']['id']
    assert Decimal(e['billing']['amount']) == Decimal('1200.50')


@pytest.mark.parametrize('mutation', ['missing','duplicate','wrong_case','wrong_amount','paid','wrong_body'])
def test_independent_checks_reject_corrupted_control(mutation):
    e = expectations()
    r = {'observations': {'word': {'saved_text_present': True,'letterhead_present': True,'draft_unchanged': True},
        'invoice': {'row': {'predmet_id': e['case']['id'],'user_id': e['case']['owner'],'status': 'nacrt','iznos_sa_pdv': '1200.50'},
            'rows': 1,'entry_rows': 1,'repeat_http': 409,'pdf_amount_present': True,'pdf_client_present': True,
            'v2_replay_http':200,'v2_idempotent_replayed':True,'v2_replayed_invoice_id':'control'},}}
    r['observations']['invoice']['row']['id']='control'
    if mutation=='missing': r['observations']['invoice']['rows']=0
    elif mutation=='duplicate': r['observations']['invoice']['rows']=2
    elif mutation=='wrong_case': r['observations']['invoice']['row']['predmet_id']=e['other_case']['id']
    elif mutation=='wrong_amount': r['observations']['invoice']['row']['iznos_sa_pdv']='1200.51'
    elif mutation=='paid': r['observations']['invoice']['row']['status']='placena'
    else: r['observations']['word']['draft_unchanged']=False
    with pytest.raises(AssertionError):
        assert_word(r,e);assert_invoice(r,e)
        assert_postponed(r,e)


def test_fresh_processes_same_case_current_outputs_and_gaps(tmp_path):
    e = expectations()
    root = Path(__file__).resolve().parents[1]
    output = Path(os.environ.get('NIGHT01_D2_EVIDENCE', str(tmp_path/'evidence')))
    output.mkdir(parents=True, exist_ok=False)
    reports=[]
    prior=None
    for i in range(3):
        phase=output/('phase-'+str(i))
        cmd=[sys.executable,'-X','utf8','-m','tests.night01_d2_probe','--output',str(phase)]
        if prior:cmd+=['--input',str(prior)]
        result=subprocess.run(cmd,cwd=root,text=True,capture_output=True,encoding='utf-8',timeout=90)
        (output/('phase-'+str(i)+'.log')).write_text(result.stdout+'\n'+result.stderr,encoding='utf-8')
        assert result.returncode==0, (i,result.stdout[-1000:],result.stderr[-2500:])
        r=json.loads((phase/'report.json').read_text(encoding='utf-8'))
        reports.append(r)
        prior=phase/'synthetic-state.json'
        assert_word(r,e);assert_invoice(r,e)
        o=r['observations']
        assert o['foreign_case_unchanged']
        assert o['other_cases_unchanged']
        assert o['manual_notes_unchanged']
        assert o['archive']['stored_original_unchanged']
        assert o['denials']=={'word_foreign_http':404,'invoice_foreign_http':404}
        assert o['processor_calls']['credit_double']==o['processor_calls']['vector_double']==0
        assert r['network']['external_connections_permitted']==r['network']['unexpected_outbound_attempts']==0
        assert_hearing_replay(r)
        state=json.loads(prior.read_text(encoding='utf-8'))
        assert [n['tekst'] for n in state['tables']['predmet_beleske']]==[e['case']['manual_note']]
        old=next(x for x in state['tables']['rocista'] if x['id']==state['refs']['old_hearing'])
        new=next(x for x in state['tables']['rocista'] if x['id']==state['refs']['new_hearing'])
        assert (old['datum'],old['status'])==(e['hearing']['old_date'],'odlozeno')
        assert (new['datum'],new['status'])==(e['hearing']['new_date'],'zakazano')
        assert o['hearing_replay']['id']==new['id']
        assert o['hearing_replay']['idempotent_replayed'] is True
        assert o['calendar']['od']=='2030-03-01' and o['calendar']['do']=='2030-03-31'
        assert not o['calendar']['degraded_sources'] and not o['calendar']['truncated']
        calendar_hearings=[x for x in o['calendar']['dogadjaji'] if x['tip']=='rociste']
        assert {(x['detalji']['id'],x['detalji']['status']) for x in calendar_hearings}=={(old['id'],'odlozeno'),(new['id'],'zakazano')}
        assert [x['id'] for x in o['reminder_source']['events']]==[new['id']]
        assert o['reminder_source']['uncertain']==[]
        # Preserved human decision trail: old scheduling -> postponed, no erased row.
        decisions=[x for x in state['tables']['audit_immutable'] if x['action']=='rociste_izmena' and x.get('resource_id')==old['id']]
        assert len(decisions)==1
        assert decisions[0]['metadata']['prethodno']['status']=='zakazano'
        assert decisions[0]['metadata']['novo']['status']=='odlozeno'
        assert o['gmail']['mailbox_write_routes']==[]
        assert o['archive']['other_owned_case_included'] is True
        # The unmet canonical requirement stays RED, never xfail/skip or acceptance PASS.
        with pytest.raises(AssertionError,match='D2_ARCHIVE_ORIGINAL_MISSING'):
            assert_full_archive(r,e)
    assert len({r['pid'] for r in reports})==3
    assert len({r['observations']['invoice']['row']['id'] for r in reports})==1
    assert reports[0]['observations']['no_automatic_billing_after_word'] is True
    # Separate copy, deterministic age beyond the existing 30s dedupe window.
    # Same V2 key remains one hearing even beyond the legacy 30s window.
    late=output/'late-replay'
    cmd=[sys.executable,'-X','utf8','-m','tests.night01_d2_probe','--input',str(prior),'--output',str(late),'--late-replay']
    result=subprocess.run(cmd,cwd=root,text=True,capture_output=True,encoding='utf-8',timeout=90)
    (output/'late-replay.log').write_text(result.stdout+'\n'+result.stderr,encoding='utf-8')
    assert result.returncode==0, result.stderr[-2500:]
    lr=json.loads((late/'report.json').read_text(encoding='utf-8'))
    assert_hearing_replay(lr)
    assert lr['observations']['hearing_replay']['idempotent_replayed'] is True
    assert_invoice(lr,e)
    # Separate legacy, no-key control. Do not attribute this to normal V2 replay.
    legacy=output/'legacy-late-replay'
    cmd=[sys.executable,'-X','utf8','-m','tests.night01_d2_probe','--input',str(prior),'--output',str(legacy),'--late-replay','--unkeyed-replay']
    result=subprocess.run(cmd,cwd=root,text=True,capture_output=True,encoding='utf-8',timeout=90)
    (output/'legacy-late-replay.log').write_text(result.stdout+'\n'+result.stderr,encoding='utf-8')
    assert result.returncode==0,result.stderr[-2500:]
    legacy_report=json.loads((legacy/'report.json').read_text(encoding='utf-8'))
    with pytest.raises(AssertionError,match='D2_DELAYED_REPLAY_DUPLICATE'):
        assert_hearing_replay(legacy_report)
    assert legacy_report['observations']['hearing_replay']['key_present'] is False
    assert legacy_report['observations']['hearing_replay']['scheduled_rows']==2
    assert_invoice(legacy_report,e)
    assert lr['network']['unexpected_outbound_attempts']==0
    (output/'result.json').write_text(json.dumps({'scope':'D2 baseline only, real ASGI with Auth/DB doubles',
        'reports':[str(output/('phase-'+str(i))/'report.json') for i in range(3)],
        'cases':{'postponed_hearing_calendar_reminder_source':'PASS_SCOPED','word':'PASS_SCOPED','invoice':'PASS_SCOPED','archive_with_originals':'FAIL','gmail_draft':'NOT_RUN / no existing writer',
            'restart':'PASS_SCOPED_JSON_DOUBLE; real services NOT_RUN','reminder_exact_time':'NOT_VERIFIED',
            'delayed_v2_hearing_replay':'PASS_SCOPED / same key, one row',
            'delayed_legacy_unkeyed_hearing_replay':'FAIL / no key, two scheduled rows after deterministic60s'},
        'external_connections_permitted':sum(r['network']['external_connections_permitted'] for r in reports+[lr,legacy_report])},indent=2)+'\n')
    from tests.night01_d2_assess import assess
    acceptance=assess(output)
    assert acceptance['canonical_acceptance'] is False
    statuses={r['id']:r['status'] for r in acceptance['rows']}
    assert statuses['D2-ARCHIVE']=='FAIL' and statuses['D2-GMAIL']=='NOT_RUN'
    assert statuses['D2-REPLAY-delayed-V2-same-key']=='PASS'
    assert statuses['D2-REPLAY-delayed-legacy-no-key']=='FAIL'
    (output/'canonical-acceptance.json').write_text(json.dumps(acceptance,indent=2)+'\n',encoding='utf-8')
