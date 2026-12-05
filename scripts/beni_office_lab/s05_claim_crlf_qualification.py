"""Exact observed CRLF predecessor compatibility, disposable PostgreSQL only."""
import argparse
import json
from pathlib import Path
import psycopg
from scripts.beni_office_lab.cluster import cluster
from scripts.beni_office_lab.release_qualification import baseline,original
from scripts.beni_office_lab.release_schema import package
from scripts.beni_office_lab.resources import ROOT


def snapshot(c):
    return c.execute("SELECT to_jsonb(p),xmin::text FROM pg_proc p WHERE oid='public.claim_intake_job(text,text)'::regprocedure").fetchone()


def qualify(runtime):
    proof={};proposal=(ROOT/'scripts/beni_office_lab/s05_claim_crlf_proposal.sql').read_text(encoding='utf-8')
    with cluster(runtime) as (c,_,_):
        baseline(c);original(c)
        # SQL073 alone has NULL proconfig. The approved metadata snapshot
        # observed search_path=public; model that exact fixture prerequisite.
        c.execute('ALTER FUNCTION public.claim_intake_job(text,text) SET search_path=public')
        before=c.execute('SELECT id,status,attempts,uploaded_by,content_sha256 FROM intake_jobs ORDER BY id').fetchall()
        definition=c.execute("SELECT pg_get_functiondef('public.claim_intake_job(text,text)'::regprocedure)").fetchone()[0]
        crlf=definition.replace('\n','\r\n');c.execute(crlf)
        assert c.execute("SELECT md5(prosrc) FROM pg_proc WHERE oid='public.claim_intake_job(text,text)'::regprocedure").fetchone()[0]=='07c748cb40f1974e9d9dfe8859556022'
        files=package()
        for item in files[:4]:c.execute(item['sql'])
        old=snapshot(c)
        try:c.execute(files[4]['sql'])
        except psycopg.Error:
            c.rollback();assert snapshot(c)==old
            proof['raw160_red']='KNOWN_CRLF_REFUSED_WITHOUT_MUTATION'
        else:raise AssertionError('STRICT_PREDECESSOR_UNEXPECTEDLY_ACCEPTED')
        acl=c.execute("SELECT proacl::text FROM pg_proc WHERE oid='public.claim_intake_job(text,text)'::regprocedure").fetchone()[0]
        for label in ('changed_body','public_execute','null_default_acl'):
            c.execute(crlf)
            if label=='changed_body':c.execute(crlf.replace('BEGIN','BEGIN\r\n -- SYNTHETIC_UNREVIEWED',1))
            elif label=='public_execute':c.execute('GRANT EXECUTE ON FUNCTION public.claim_intake_job(text,text) TO PUBLIC')
            else:
                # Deliberately invalid catalog fixture in an owned superuser LAB,
                # never a production permission/release operation.
                c.execute("UPDATE pg_proc SET proacl=NULL WHERE oid='public.claim_intake_job(text,text)'::regprocedure")
            invalid=snapshot(c)
            try:c.execute(proposal)
            except psycopg.Error:
                c.rollback();assert snapshot(c)==invalid
            else:raise AssertionError('UNKNOWN_PREIMAGE_ACCEPTED_'+label)
            proof[label]='REFUSED_WITHOUT_REWRITE'
            c.execute("UPDATE pg_proc SET proacl=%s::aclitem[] WHERE oid='public.claim_intake_job(text,text)'::regprocedure",(acl,))
        c.execute(crlf);old=snapshot(c)[0]
        c.execute(proposal);new=snapshot(c)[0]
        assert new['prosrc']==old['prosrc'].replace('\r\n','\n')
        assert {k:v for k,v in old.items() if k!='prosrc'}=={k:v for k,v in new.items() if k!='prosrc'}
        assert c.execute("SELECT md5(prosrc) FROM pg_proc WHERE oid='public.claim_intake_job(text,text)'::regprocedure").fetchone()[0]=='d0911984218618ee4b35c00fa6c95887'
        proof['compatibility_delta']='ONLY_15_LINE_ENDINGS_CHANGED_ALL_OTHER_FUNCTION_ATTRIBUTES_UNCHANGED'
        stable=snapshot(c);c.execute(proposal);assert snapshot(c)==stable
        proof['canonical_replay']='NO_DDL_ROW_VERSION_CHANGE'
        for item in files[4:]:c.execute(item['sql'])
        proof['remaining160_165']='EXACT_ORIGINAL_FILES_APPLIED_IN_LAB'
        assert c.execute('SELECT id,status,attempts,uploaded_by,content_sha256 FROM intake_jobs ORDER BY id').fetchall()==before
        proof['ordinary_rows']='UNCHANGED'
    return {'criterion':'S05_CLAIM_CRLF_COMPATIBILITY','outcome':'PASS','checks':proof,'count':len(proof),
            'production_applied':False,'production_operator_privileges':'NOT_QUALIFIED',
            'fixture_only_catalog_mutation':True,'fixture_projection':'observed search_path=public; SQL073 alone has NULL',
            'scope':'native disposable PG; not full production-schema parity'}


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--runtime',required=True);p.add_argument('--evidence',required=True);a=p.parse_args()
    try:result=qualify(a.runtime)
    except Exception as exc:
        Path(a.evidence).write_text(json.dumps({'outcome':'FAIL','type':type(exc).__name__,'sqlstate':getattr(exc,'sqlstate',None)})+'\n',encoding='utf-8');raise
    Path(a.evidence).write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8');print(json.dumps(result))
