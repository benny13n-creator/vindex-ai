"""Fail-closed source admission for the existing S09 CI laboratory only."""
import json
import os
from pathlib import Path

REPOSITORY='benny13n-creator/vindex-ai'
S09_BRANCHES=('codex/beni-s09-archive-closure-20261207',
              'codex/beni-s09-s10-review-local-20261210')


def _field(value,*keys):
    for key in keys:
        if not isinstance(value,dict):return None
        value=value.get(key)
    return value


def _event(environ):
    path=environ.get('GITHUB_EVENT_PATH')
    if not path:raise ValueError('S09_CI_SOURCE_METADATA_REQUIRED')
    try:
        event=json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError,UnicodeError,ValueError):
        raise ValueError('S09_CI_SOURCE_METADATA_INVALID') from None
    if not isinstance(event,dict):raise ValueError('S09_CI_SOURCE_METADATA_INVALID')
    return event


def _source(event,environ):
    head=_field(event,'pull_request','head','ref')
    if (environ.get('GITHUB_ACTIONS')!='true'
        or environ.get('GITHUB_EVENT_NAME')!='pull_request'
        or environ.get('GITHUB_REPOSITORY')!=REPOSITORY
        or _field(event,'repository','full_name')!=REPOSITORY
        or _field(event,'pull_request','base','repo','full_name')!=REPOSITORY
        or _field(event,'pull_request','head','repo','full_name')!=REPOSITORY
        or head not in S09_BRANCHES
        or environ.get('GITHUB_HEAD_REF')!=head
        or _field(event,'pull_request','base','ref')!='main'
        or environ.get('GITHUB_BASE_REF')!='main'):
        raise ValueError('S09_CI_SOURCE_NOT_APPROVED')
    return {'repository':REPOSITORY,'head_repository':REPOSITORY,'head_ref':head,'base_ref':'main'}


def s09_source(environ=None):
    environ=os.environ if environ is None else environ
    return _source(_event(environ),environ)
