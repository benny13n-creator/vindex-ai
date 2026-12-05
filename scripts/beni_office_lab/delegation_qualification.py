"""Office-only delegation provenance, real LOGIN roles; optional real Storage HTTP."""
import argparse
import json
from pathlib import Path
from uuid import uuid4
from scripts.beni_office_lab.pg_rpc import PgRpc
from shared.office_instance import OfficeInstance,OfficeDenied


def qualify(c,rows,storage=None,legacy=False):
    a=rows['A'];other=rows['B'];actor=a['member_id'];proof={}
    worker=OfficeInstance.bind(PgRpc(a['worker']['database']),a['instance_id'],a['office_id'],'worker')
    def observe(name,allowed):
        try:access=worker.actor_access(actor,a['matter_id'])
        except OfficeDenied:access=False
        assert worker.actor_access(a['actor_id'],a['second_matter_id']),'OWNER_POSITIVE_CONTROL'
        try:
            source=worker.authorize(a['job_id'],'source_metadata');source_allowed=isinstance(source,dict)
        except OfficeDenied:source_allowed=False
        except Exception as exc:
            if getattr(exc,'sqlstate',None)!='42501':raise
            source_allowed=False
        result={'actor_access':access,'source_metadata_allowed':source_allowed}
        if not legacy:assert source_allowed is allowed,'DELEGATION_CONTENT_GATE_'+name.upper()
        if storage:result.update(storage(a,allowed))
        proof[name]=result
        if not legacy:assert access is allowed,'DELEGATION_PROVENANCE_'+name.upper()
    try:
        observe('owner_to_delegate',True)
        c.execute('UPDATE predmet_delegiranja SET od_user_id=%s WHERE predmet_id=%s AND na_user_id=%s',(other['actor_id'],a['matter_id'],actor))
        observe('unconfirmed_grantor',False)
        c.execute("UPDATE predmet_delegiranja SET od_user_id=%s,status='otkazano' WHERE predmet_id=%s AND na_user_id=%s",(a['actor_id'],a['matter_id'],actor))
        observe('revoked',False)
        c.execute("UPDATE predmet_delegiranja SET status='aktivno' WHERE predmet_id=%s AND na_user_id=%s",(a['matter_id'],actor))
        # New owner is explicitly an active member of this synthetic office.
        # Thus failure cannot be explained by a missing office membership.
        c.execute("INSERT INTO kancelarija_clanovi(kancelarija_id,email,user_id,uloga,status,invited_by) VALUES(%s,'new-owner@example.invalid',%s,'saradnik','aktivan',%s)",(a['office_id'],other['actor_id'],a['actor_id']))
        c.execute('UPDATE predmeti SET user_id=%s WHERE id=%s',(other['actor_id'],a['matter_id']))
        observe('ownership_changed_old_grant',False)
        assert worker.actor_access(other['actor_id'],a['matter_id'])
        c.execute('UPDATE predmet_delegiranja SET od_user_id=%s WHERE predmet_id=%s AND na_user_id=%s',(other['actor_id'],a['matter_id'],actor))
        observe('current_owner_to_delegate',True)
    finally:
        c.execute('UPDATE predmeti SET user_id=%s WHERE id=%s',(a['actor_id'],a['matter_id']))
        c.execute("UPDATE predmet_delegiranja SET od_user_id=%s,status='aktivno' WHERE predmet_id=%s AND na_user_id=%s",(a['actor_id'],a['matter_id'],actor))
        c.execute('DELETE FROM kancelarija_clanovi WHERE kancelarija_id=%s AND user_id=%s',(a['office_id'],other['actor_id']))
    return {'criterion':'S02_DELEGATION_PROVENANCE','outcome':'LEGACY_OBSERVED' if legacy else 'PASS','scenarios':proof,'scope':'Office-only current owner/active delegate contract, not global RBAC','provider_calls':0,'fixture':'synthetic operator mutation, not production vulnerability','cleanup':True}


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--runtime',required=True);parser.add_argument('--evidence',required=True);parser.add_argument('--legacy',action='store_true');args=parser.parse_args()
    from scripts.beni_office_lab.cluster import cluster
    from scripts.beni_office_lab.resources import native_baseline,ROOT,seed,register_and_issue
    files=sorted((ROOT/'migrations').glob('1[56][0-9]_beni_office_*.sql'))
    files=[p for p in files if 156<=int(p.name[:3])<=164]
    with cluster(args.runtime) as (c,db,_):
        native_baseline(c);c.execute((ROOT/'migrations/093_intake_job_segments.sql').read_text(encoding='utf-8'))
        for p in files:c.execute(p.read_text(encoding='utf-8'))
        if not args.legacy:
            query="SELECT proowner,proacl,prosecdef,proconfig FROM pg_proc WHERE oid='public.beni_office_actor(uuid,uuid)'::regprocedure"
            before=c.execute(query).fetchone()
            # Drift must remain intact and refused, never silently normalized.
            import psycopg
            for grant,revoke in [("GRANT EXECUTE ON FUNCTION public.beni_office_actor(uuid,uuid) TO PUBLIC","REVOKE EXECUTE ON FUNCTION public.beni_office_actor(uuid,uuid) FROM PUBLIC"),
                                 ("GRANT EXECUTE ON FUNCTION public.beni_office_actor(uuid,uuid) TO beni_office_store WITH GRANT OPTION","REVOKE GRANT OPTION FOR EXECUTE ON FUNCTION public.beni_office_actor(uuid,uuid) FROM beni_office_store")]:
                c.execute(grant);bad=c.execute(query+"").fetchone();definition=c.execute("SELECT pg_get_functiondef('public.beni_office_actor(uuid,uuid)'::regprocedure)").fetchone()
                try:c.execute((ROOT/'migrations/165_beni_office_delegation_provenance.sql').read_text(encoding='utf-8'))
                except psycopg.Error as exc:
                    assert 'OFFICE_DELEGATION_PREDECESSOR_REQUIRES_REVIEW' in str(exc);c.rollback()
                else:raise AssertionError('DELEGATION_ACL_DRIFT_ACCEPTED')
                assert c.execute(query).fetchone()==bad and c.execute("SELECT pg_get_functiondef('public.beni_office_actor(uuid,uuid)'::regprocedure)").fetchone()==definition
                c.execute(revoke)
            assert c.execute(query).fetchone()==before
            c.execute((ROOT/'migrations/165_beni_office_delegation_provenance.sql').read_text(encoding='utf-8'))
            assert c.execute(query).fetchone()==before,'DELEGATION_OWNER_PRIVILEGE_DRIFT'
        users={label:str(uuid4()) for label in ('A','B','member')}
        for uid in users.values():c.execute('INSERT INTO auth.users VALUES(%s)',(uid,))
        rows=seed(c,db,users)
        for row in rows.values():register_and_issue(PgRpc(row['control']['database']),row,row.get('member_id'))
        result=qualify(c,rows,legacy=args.legacy);result['preflight_acl_drift']='PUBLIC_EXECUTE_AND_GRANT_OPTION_REFUSED_WITHOUT_FUNCTION_OR_ACL_REWRITE' if not args.legacy else 'NOT_RUN';result['runtime']=c.execute('SELECT version()').fetchone()[0]
    path=Path(args.evidence);path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result))


if __name__=='__main__':main()
