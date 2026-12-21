"""Strict, separate D2 acceptance verdict. A green baseline test is NOT feature acceptance.

python -m tests.night01_d2_assess <evidence-directory>
Exit 1 while any canonical requirement is FAIL/BLOCKED/NOT_RUN.
"""
import argparse
import json
from pathlib import Path

from tests.night01_d2_probe import expectations
from tests.test_night01_d2 import assert_full_archive, assert_hearing_replay, assert_invoice, assert_word, assert_postponed


def assess(folder):
    e = expectations()
    reports = [json.loads((folder / ('phase-' + str(i)) / 'report.json').read_text(encoding='utf-8')) for i in range(3)]
    late = json.loads((folder / 'late-replay/report.json').read_text(encoding='utf-8'))
    legacy = json.loads((folder / 'legacy-late-replay/report.json').read_text(encoding='utf-8'))
    rows = []
    def check(name, fn, evidence):
        try:
            fn()
        except AssertionError as error:
            rows.append({'id': name, 'status': 'FAIL', 'reason': str(error), 'evidence': evidence})
        else:
            rows.append({'id': name, 'status': 'PASS', 'scope': 'synthetic ASGI/Auth/DB double only', 'evidence': evidence})
    check('D2-WORD', lambda: [assert_word(r,e) for r in reports], 'phase-0..2/report.json + saved-draft.docx')
    check('D2-09-replacement', lambda: [assert_postponed(r,e) for r in reports], 'phase-0..2/report.json calendar/reminder source')
    check('D2-INVOICE', lambda: [assert_invoice(r,e) for r in reports], 'phase-0..2/report.json + draft-invoice.pdf')
    check('D2-ARCHIVE', lambda: assert_full_archive(reports[0],e), 'phase-0/current-metadata-export.zip')
    check('D2-REPLAY-immediate', lambda: [assert_hearing_replay(r) for r in reports], 'phase-0..2/report.json')
    check('D2-REPLAY-delayed-V2-same-key', lambda: assert_hearing_replay(late), 'late-replay/report.json controlled age60s')
    check('D2-REPLAY-delayed-legacy-no-key', lambda: assert_hearing_replay(legacy), 'legacy-late-replay/report.json controlled age60s; NOT the regular V2 request')
    rows.extend([
        {'id':'D2-GMAIL','status':'NOT_RUN','reason':'No Gmail draft/attachment writer in current mailbox route inventory; existing grant is gmail.readonly. No real Gmail test authorized.'},
        {'id':'D2-09-exact-reminder-time','status':'NOT_RUN','reason':'Existing daily08:00UTC + threshold tests are not proof of a chosen per-obligation reminder time or physical delivery.'},
        {'id':'D2-RESTART-real-services','status':'BLOCKED','reason':'Only fresh-process JSON repository double executed locally. No Docker/GoTrue/PostgREST target on this Windows host; B4 historical CI is a separate scope.'}
    ])
    return {'scope':'D2 preparation/current behavior snapshot, not full #9/#10 acceptance', 'rows':rows,
        'canonical_acceptance':all(r['status']=='PASS' for r in rows),
        'outbound':{'unexpected_attempts':sum(r['network']['unexpected_outbound_attempts'] for r in reports+[late,legacy]),
                    'external_connections_permitted':sum(r['network']['external_connections_permitted'] for r in reports+[late,legacy])}}


def main():
    p=argparse.ArgumentParser();p.add_argument('evidence',type=Path);args=p.parse_args()
    result=assess(args.evidence)
    text=json.dumps(result,indent=2,ensure_ascii=False)+'\n'
    (args.evidence/'canonical-acceptance.json').write_text(text,encoding='utf-8')
    print(text,end='')
    raise SystemExit(0 if result['canonical_acceptance'] else 1)


if __name__=='__main__':main()
