"""Synthetic local revision transport; actual staging writer and auth remain in use."""
import json


def install(monkeypatch):
    import routers.drafting as drafting
    import shared.draft_instruction as instruction
    import services.quality_gate as quality
    original = drafting._stage_draft_for_review
    calls, granted = [], []
    monkeypatch.setenv('VINDEX_BENI_DRAFT_INSTRUCTIONS_ENABLED', '1')
    monkeypatch.setenv('VINDEX_BENI_DRAFT_REVISIONS_ENABLED', '1')
    monkeypatch.setenv('VINDEX_BENI_DRAFT_INSTRUCTION_SYNTHETIC_IDS', '[]')
    monkeypatch.setenv('VINDEX_BENI_DRAFT_INSTRUCTION_LAB_ENDPOINT', 'http://127.0.0.1:1/v1')

    async def stage(*args, **kwargs):
        sid = await original(*args, **kwargs)
        if sid and (kwargs.get('dodatni_detalj') or {}).get('n06_client_reply'):
            granted.append(sid)
            monkeypatch.setenv('VINDEX_BENI_DRAFT_INSTRUCTION_SYNTHETIC_IDS', json.dumps(granted))
        return sid

    async def revise(text, command, sources):
        assert sources
        normalized=command.casefold()
        edits=[]
        if '20.000' in normalized and ('ispravi iznos' in normalized or 'promeni samo iznos' in normalized):
            assert text.count('18.000')==1
            edits.append({'old':'18.000','new':'20.000'})
        if 'dodaj prilog b' in normalized:
            assert text.count('Dokument nije poslat.')==1 and 'Prilog B' not in text
            edits.append({'old':'Dokument nije poslat.',
                          'new':'Potrebno je pribaviti Prilog B. Dokument nije poslat.'})
        assert edits,'Unsupported controlled synthetic instruction'
        calls.append({'source_count': len(sources), 'base_contains_note': 'Advokatska napomena ostaje.' in text})
        return json.dumps({'edits':edits})

    async def evaluate(*args):
        return {'confidence_score': 0.2, 'detail': {'synthetic_double': True}}

    monkeypatch.setattr(drafting, '_stage_draft_for_review', stage)
    monkeypatch.setattr(instruction, 'generate', revise)
    monkeypatch.setattr(quality, 'evaluate_draft_quality', evaluate)
    return calls
