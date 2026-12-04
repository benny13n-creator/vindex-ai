"""Frozen synthetic source records for S01, not an email/OCR simulator."""
import copy

CASE = {
    'matters': [
        {'id': 's01-A-TEST-01', 'user_id': 'uid-A', 'office': 'A', 'naziv': 'TEST-01'},
        {'id': 's01-A-TEST-02', 'user_id': 'uid-A', 'office': 'A', 'naziv': 'TEST-02'},
        {'id': 's01-B-TEST-01', 'user_id': 'uid-B', 'office': 'B', 'naziv': 'TEST-01'},
    ],
    'deliveries': [
        {'event': 'M1', 'office': 'A', 'documents': ['D1']},
        {'event': 'M1', 'office': 'A', 'documents': ['D1']},
        {'event': 'M2', 'office': 'A', 'documents': ['D2', 'D3']},
    ],
    'documents': [
        {'id': 'D1', 'user_id': 'uid-A', 'predmet_id': 's01-A-TEST-01', 'naziv_fajla': 'Prvi-zapisnik.pdf',
         'pages': ['Sintetički zapisnik, prva strana.', 'Dopunu očekujemo do 15. marta.']},
        {'id': 'D2', 'user_id': 'uid-A', 'predmet_id': 's01-A-TEST-01', 'naziv_fajla': 'Zapisnik.pdf',
         'pages': ['Ispravka D1: sintetički datum zahteva novu proveru.'], 'corrects': 'D1'},
        {'id': 'D3', 'user_id': 'uid-A', 'predmet_id': None, 'naziv_fajla': 'Zapisnik.pdf',
         'pages': ['Petrović. Predmet nije nedvosmisleno određen.']},
    ],
    'proposal': {'id': 's01-genome-D1-p2', 'user_id': 'uid-A', 'predmet_id': 's01-A-TEST-01',
                 'dokument_id': 'D1', 'dokument_naziv': 'Prvi-zapisnik.pdf',
                 'source_page': 2, 'dogadjaj': 'Dopuna iz D1, strana 2',
                 'datum_iso': '2027-03-15', 'vrsta': 'rok', 'akter': 'genome', 'izvor': 'AI_AUTONOMOUS'},
    'later_expectations': {'M1_replay': 'same_logical_job', 'D2': 'new_review', 'D3': 'manual_assignment',
                           'lawyer_correction': 'new_revision_preserve_edits', 'missing_supplement': 'follow_up'},
}


def reference_case():
    return copy.deepcopy(CASE)


def verify_reference(case):
    """Oracle from program plan, independent of application output."""
    assert len(case['matters']) == 3
    assert {(m['office'], m['naziv']) for m in case['matters']} == {('A', 'TEST-01'), ('A', 'TEST-02'), ('B', 'TEST-01')}
    assert len(case['deliveries']) == 3 and [m['event'] for m in case['deliveries']] == ['M1', 'M1', 'M2']
    docs = {d['id']: d for d in case['documents']}
    assert set(docs) == {'D1', 'D2', 'D3'} and len(case['documents']) == 3
    assert len({'\f'.join(d['pages']).encode('utf-8') for d in docs.values()}) == 3
    assert docs['D2']['naziv_fajla'] == docs['D3']['naziv_fajla']
    assert docs['D2']['pages'] != docs['D3']['pages'] and docs['D3']['predmet_id'] is None
    assert docs['D1']['user_id'] == 'uid-A' and docs['D1']['predmet_id'] == 's01-A-TEST-01'
    p = case['proposal']
    assert (p['id'], p['dokument_id'], p['predmet_id'], p['source_page']) == ('s01-genome-D1-p2', 'D1', 's01-A-TEST-01', 2)
    assert docs['D1']['pages'][1] == 'Dopunu očekujemo do 15. marta.'


def seed_tables():
    case = reference_case()
    verify_reference(case)
    from shared.rokovi import AKTER_GENOME
    case['proposal']['akter'] = AKTER_GENOME
    return {'predmeti': [{k: v for k, v in m.items() if k != 'office'} for m in case['matters']],
            'predmet_dokumenti': [{**d, 'tekst_sadrzaj': '\f'.join(d['pages'])} for d in case['documents']],
            'predmet_hronologija': [case['proposal']], 'audit_immutable': [], 'rocista': []}
