"""Exact canonical index recovery, ONLY in a just-created owned restore DB.

Never adopt an unknown index or recompute a baseline from a changed index.
The old known-good comment is preserved; canonical177 is not rewritten/rerun.
This is a versioned LAB recovery proposal, not production approval.
"""
import hashlib,json,re
from pathlib import Path
from scripts.output10_lab.source import ROOT

def proposal(original,current,database):
    def need(ok,code):
        if not ok:raise ValueError('RESTORE_ANCHOR_'+code)
    need(re.fullmatch('restore_[a-f0-9]{32}',database) is not None,'OWNED_DATABASE_REQUIRED')
    spec=json.loads((ROOT/'tests/fixtures/output10/restore_index_expected.json').read_text(encoding='utf-8'))
    raw=(ROOT/'migrations/177_output10_gmail_draft_claim.sql').read_bytes()
    need(hashlib.sha256(raw).hexdigest()==spec['migration177_sha256'],'CANONICAL_SOURCE_DRIFT')
    need(original=={'definition':spec['canonical_definition'],'comment':spec['original_comment']},'UNQUALIFIED_BACKUP_SOURCE')
    need(current['comment']==spec['original_comment'] and current['definition'] in
         (spec['canonical_definition'],spec['restored_cast_variant']),'UNKNOWN_INDEX_REFUSED')
    text=raw.decode('utf-8');start=text.index('CREATE UNIQUE INDEX audit_output10_gmail_draft_once')
    ddl=text[start:text.index(';',start)+1]
    need(ddl.startswith('CREATE UNIQUE INDEX') and ddl.count(';')==1,'CANONICAL_STATEMENT_REQUIRED')
    return ddl,current['definition']!=spec['canonical_definition']

def recover(conn,original,expected_database,expected_data_directory):
    # Attest actual DB/process before any DROP/CREATE. Caller created this
    # generated DB in its newly owned cluster, with no running application.
    actual,home=conn.execute("SELECT current_database(),current_setting('data_directory')").fetchone()
    if actual!=expected_database or Path(home).resolve()!=Path(expected_data_directory).resolve():
        raise ValueError('RESTORE_ANCHOR_ACTUAL_TARGET_MISMATCH')
    definition,comment=conn.execute("SELECT pg_get_indexdef('public.audit_output10_gmail_draft_once'::regclass),obj_description('public.audit_output10_gmail_draft_once'::regclass,'pg_class')").fetchone()
    ddl,needed=proposal(original,{'definition':definition,'comment':comment},actual)
    if needed:
        conn.execute('SET LOCAL ROLE postgres')
        conn.execute('LOCK TABLE public.audit_immutable IN ACCESS EXCLUSIVE MODE')
        conn.execute('DROP INDEX public.audit_output10_gmail_draft_once')
        conn.execute(ddl)
        # Restore the trusted pre-backup marker, never the newly computed hash.
        from psycopg import sql
        conn.execute(sql.SQL('COMMENT ON INDEX public.audit_output10_gmail_draft_once IS {}').format(sql.Literal(original['comment'])))
        conn.execute('RESET ROLE')
    value=conn.execute("SELECT pg_get_indexdef('public.audit_output10_gmail_draft_once'::regclass),obj_description('public.audit_output10_gmail_draft_once'::regclass,'pg_class')").fetchone()
    if {'definition':value[0],'comment':value[1]}!=original:raise ValueError('RESTORE_ANCHOR_CANONICAL_REBUILD_MISMATCH')
    return {'rebuild_needed':needed,'original_comment_preserved':True,'unknown_index_adoption':False,
            'canonical_statement_sha256':hashlib.sha256(ddl.encode()).hexdigest()}
