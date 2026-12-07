"""Frozen synthetic literal checks, not a legal quality model or human score."""
import re

def assess(text,expected):
    amounts=re.findall(r'(?<![0-9])\d{1,3}(?:\.\d{3})+(?![0-9])',text)
    return {'wrong_amount':expected['expected_correct_amount'] not in amounts or any(a!=expected['expected_correct_amount'] for a in amounts),
            'missing_obligation':expected['required_obligation'] not in text}
