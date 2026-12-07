"""Opt-in proof workspace, separate from application files and credentials."""
import os
from pathlib import Path


def session_root():
    value = os.environ.get('BENI_NIGHT_ROOT')
    if value:
        root = Path(value)
        if not root.is_absolute():
            raise ValueError('BENI_NIGHT_ROOT must be an absolute owned test workspace')
        return root
    return Path(__file__).resolve().parents[3]
