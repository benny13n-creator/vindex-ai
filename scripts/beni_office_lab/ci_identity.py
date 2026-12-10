"""Fail-closed source admission for the existing S09 CI laboratory only."""
import json
import os
from pathlib import Path
import re
import subprocess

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


def _git(root,*args):
    try:
        result=subprocess.run(['git','-C',str(root),*args],capture_output=True,text=True,
                              encoding='utf-8',timeout=10,check=True)
    except (OSError,subprocess.SubprocessError,UnicodeError):
        raise ValueError('S09_CI_CHECKOUT_GIT_UNCONFIRMED') from None
    return result.stdout.strip()


def _oid(value):
    return isinstance(value,str) and re.fullmatch('[0-9a-f]{40}',value) is not None


def s09_checkout(root,environ=None):
    """Verify the actual Git object, not environment labels or a historical tree."""
    environ=os.environ if environ is None else environ
    event=_event(environ);source=_source(event,environ)
    number=_field(event,'number');pr_number=_field(event,'pull_request','number')
    head=_field(event,'pull_request','head','sha');base=_field(event,'pull_request','base','sha')
    claimed=environ.get('GITHUB_SHA')
    if (type(number) is not int or number<=0 or type(pr_number) is not int or pr_number!=number
        or not all(_oid(v) for v in (head,base,claimed))
        or environ.get('R13_HEAD_SHA')!=head or environ.get('R13_BASE_SHA')!=base
        or environ.get('GITHUB_REF')!='refs/pull/'+str(number)+'/merge'):
        raise ValueError('S09_CI_CHECKOUT_METADATA_MISMATCH')
    root=Path(root).resolve()
    if Path(_git(root,'rev-parse','--show-toplevel')).resolve()!=root:
        raise ValueError('S09_CI_CHECKOUT_ROOT_MISMATCH')
    actual=_git(root,'rev-parse','--verify','HEAD')
    if not _oid(actual) or actual!=claimed or _git(root,'cat-file','-t',actual)!='commit':
        raise ValueError('S09_CI_CHECKOUT_COMMIT_MISMATCH')
    # Raw object headers retain both parents even in actions/checkout's shallow clone.
    header=_git(root,'cat-file','-p',actual).split('\n\n',1)[0].splitlines()
    parents=[line[7:] for line in header if line.startswith('parent ')]
    trees=[line[5:] for line in header if line.startswith('tree ')]
    if parents!=[base,head] or len(trees)!=1 or not _oid(trees[0]):
        raise ValueError('S09_CI_CHECKOUT_MERGE_MISMATCH')
    tree=_git(root,'rev-parse','--verify','HEAD^{tree}')
    if tree!=trees[0]:raise ValueError('S09_CI_CHECKOUT_TREE_MISMATCH')
    _git(root,'diff','--quiet','HEAD','--')
    return {**source,'execution_sha':actual,'checkout_sha':actual,'tree':tree,
            'head_sha':head,'base_sha':base,'merge_parents':parents,
            'checkout_ref':environ['GITHUB_REF'],'checkout_verified':True}
