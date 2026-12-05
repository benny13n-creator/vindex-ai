"""Native PostgreSQL exact-file stop/readback/resume and drift rejection.

Metadata-only dependency bootstrap is explicit; this is not Auth/Storage or
production equivalence. Real service boundary qualification is separate.
"""
import argparse
from datetime import datetime,timedelta,timezone
import hashlib
import json
from pathlib import Path
from uuid import uuid4,UUID
import psycopg
from scripts.beni_office_lab.cluster import cluster
from scripts.beni_office_lab.resources import native_baseline,ROOT
from scripts.beni_office_lab.release_schema import package,catalog,fingerprint,position,apply_next,manifest


def baseline(c):
    native_baseline(c)
    c.execute((ROOT/'migrations/093_intake_job_segments.sql').read_text(encoding='utf-8'))


def original(c):
    uid,office,matter,jid,instance=map(str,(uuid4(),uuid4(),uuid4(),uuid4(),uuid4()))
    c.execute('INSERT INTO auth.users VALUES(%s)',(uid,))
    c.execute('INSERT INTO kancelarije(id,naziv,admin_uid) VALUES(%s,%s,%s)',(office,'SYNTHETIC PREFLIGHT',uid))
    c.execute('INSERT INTO predmeti(id,user_id,naziv) VALUES(%s,%s,%s)',(matter,uid,'SYNTHETIC PREFLIGHT'))
    c.execute("INSERT INTO intake_jobs(id,content_sha256,storage_path,uploaded_by,kancelarija_id,predmet_id) VALUES(%s,%s,%s,%s,%s,%s)",
        (jid,'0'*64,'synthetic-preflight/'+jid,uid,office,matter))
    return uid,office,matter,jid,instance


def qualify(runtime,evidence):
    evidence=Path(evidence);evidence.mkdir(parents=True,exist_ok=True)
    profiles=[];details=[];files=package()
    # Build an independent reviewed-reference candidate on a clean DB first.
    with cluster(runtime) as (c,_,_):
        baseline(c);details.append(catalog(c));profiles.append(fingerprint(details[-1]))
        for item in files:
            c.execute(item['sql']);details.append(catalog(c));profiles.append(fingerprint(details[-1]))
        assert len(set(profiles))==len(files)+1,'RELEASE_PROFILE_COLLISION'
        version=c.execute('SELECT version()').fetchone()[0]
    (evidence/'catalog-reference-private.json').write_text(json.dumps(details,default=str,indent=2),encoding='utf-8')
    applied=[];proof={};old_records=None
    with cluster(runtime) as (c,db,_):
        try:position(c,profiles)
        except ValueError:proof['absent_dependencies']='REFUSED_WITHOUT_DDL'
        else:raise AssertionError('ABSENT_DEPENDENCIES_ACCEPTED')
        baseline(c);uid,office,matter,jid,instance=original(c)
        old_records=c.execute('SELECT id,uploaded_by,predmet_id,status,attempts,content_sha256 FROM intake_jobs ORDER BY id').fetchall()
        for _ in range(5):applied.append(apply_next(c,profiles)['applied'])
        assert position(c,profiles)==5
        # Each isolated drift starts from the independent clean prefix5.
        for name,mutation in [('audit_acl',"GRANT SELECT ON public.intake_audit_log TO anon"),
                              ('audit_policy',"ALTER POLICY beni_office_store_audit ON public.intake_audit_log WITH CHECK(true)")]:
            c.execute('BEGIN');c.execute(mutation);bad=fingerprint(catalog(c))
            assert bad!=profiles[5],'AUDIT_DRIFT_INVISIBLE_'+name.upper()
            try:apply_next(c,profiles)
            except ValueError as exc:assert str(exc)=='OFFICE_RELEASE_SCHEMA_UNKNOWN_OR_DRIFTED'
            else:raise AssertionError('AUDIT_DRIFT_ACCEPTED_'+name.upper())
            assert fingerprint(catalog(c))==bad,'DRIFT_WAS_REWRITTEN'
            c.rollback();assert position(c,profiles)==5
            proof[name]='FINGERPRINT_CHANGED_REFUSED_NO_NEXT_DDL'
        # Client/process restart at a transaction boundary; same actual DB.
        with psycopg.connect(**db,autocommit=True) as fresh:
            assert position(fresh,profiles)==5
            proof['stop_after_160']='PREFIX_5_READ_BACK'
            result=apply_next(fresh,profiles);applied.append(result['applied'])
            assert result['position']==6
        # Model a lost successful DDL response by discarding that connection,
        # then using a new session's catalog rather than replaying SQL161.
        with psycopg.connect(**db,autocommit=True) as fresh:
            assert position(fresh,profiles)==6
            proof['commit_response_lost']='NEW_SESSION_PREFIX_6_NO_REAPPLY'
            for _ in range(len(files)-6):applied.append(apply_next(fresh,profiles)['applied'])
            assert apply_next(fresh,profiles)=={'state':'ALREADY_COMPLETE','applied':None}
            assert position(fresh,profiles)==len(files)
            assert fresh.execute('SELECT id,uploaded_by,predmet_id,status,attempts,content_sha256 FROM intake_jobs ORDER BY id').fetchall()==old_records
            proof['legacy_data']='UNCHANGED'
            # Existing ordinary queue still finds its ordinary job after all
            # guards; this does not impersonate a scoped background identity.
            found=fresh.execute("SELECT * FROM public.claim_intake_job('received','preprocessing')").fetchone()
            assert found and str(found[0])==jid,'LEGACY_CLAIM_REGRESSION'
            proof['legacy_claim']='ORDINARY_JOB_ACCEPTED'
            fresh.execute('ALTER FUNCTION public.beni_office_user_result(jsonb) SECURITY INVOKER')
            wrong=fingerprint(catalog(fresh))
            try:apply_next(fresh,profiles)
            except ValueError:pass
            else:raise AssertionError('WRONG_DEFINITION_ACCEPTED')
            assert fingerprint(catalog(fresh))==wrong
            proof['wrong_definition']='REFUSED_WITHOUT_MUTATION'
    # A preexisting protected prefix is a review boundary, not adoption.
    with cluster(runtime) as (c,_,_):
        baseline(c);uid,office,matter,jid,instance=original(c)
        c.execute('UPDATE intake_jobs SET storage_path=%s WHERE id=%s',('beni-office/'+instance+'/'+jid,jid))
        before=fingerprint(catalog(c))
        try:apply_next(c,profiles)
        except ValueError as exc:assert str(exc)=='OFFICE_EXISTING_PREFIX_REQUIRES_REVIEW'
        else:raise AssertionError('LEGACY_PREFIX_WAS_ADOPTED')
        assert fingerprint(catalog(c))==before and position(c,profiles)==0
        proof['existing_protected_prefix']='REFUSED_WITHOUT_ADOPTION_OR_DDL'
    # Explicit existing admission before163: never rewrite it to IDLE.
    with cluster(runtime) as (c,_,_):
        baseline(c)
        for item in files[:7]:c.execute(item['sql'])
        uid,office,matter,jid,instance=original(c);mid=str(uuid4())
        c.execute('INSERT INTO beni_office_instances VALUES(%s,%s)',(instance,office))
        c.execute("INSERT INTO beni_processing_mandates(id,instance_id,actor_id,matter_id,source_id,purpose,classification,operations,destinations,expires_at,initial_request) VALUES(%s,%s,%s,%s,%s,'document_preparation','SYNTHETIC',ARRAY['source_metadata'],'{}',%s,'{}')",
            (mid,instance,uid,matter,jid,datetime.now(timezone.utc)+timedelta(hours=1)))
        c.execute("INSERT INTO beni_processing_sources(id,instance_id,actor_id,matter_id,storage_path,classification,purpose,content_sha256,admitted_mandate_id,admitted_revision) VALUES(%s,%s,%s,%s,%s,'SYNTHETIC','document_preparation',%s,%s,1)",
            (jid,instance,uid,matter,'synthetic-preflight/'+jid,'0'*64,mid))
        assert position(c,profiles)==7
        try:apply_next(c,profiles)
        except psycopg.Error as exc:assert 'OFFICE_ATTEMPT_EXISTING_ADMISSION_REQUIRES_REVIEW' in str(exc)
        else:raise AssertionError('EXISTING_ADMISSION_WAS_MIGRATED')
        assert position(c,profiles)==7
        assert c.execute('SELECT admitted_mandate_id,admitted_revision FROM beni_processing_sources WHERE id=%s',(jid,)).fetchone()==(UUID(mid),1)
        proof['existing_admission_163']='REFUSED_TRANSACTION_ROLLED_BACK_ADMISSION_PRESERVED'
    assert applied==[f['path'] for f in manifest()['files']],'RELEASE_FILE_REPLAY_OR_ORDER_CHANGED'
    result={'criterion':'S02_RELEASE_PREFLIGHT_RECOVERY','outcome':'PASS','runtime':version,'scenarios':proof,
        'executed_once':applied,'reference_profiles':profiles,'scope':'native metadata bootstrap, not production schema/Auth/Storage equivalence',
        'production_queries':0,'production_mutations':0,'provider_calls':0,'cleanup':True}
    (evidence/'qualification.json').write_text(json.dumps(result,indent=2),encoding='utf-8');return result


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--runtime',required=True);p.add_argument('--evidence',required=True);args=p.parse_args()
    print(json.dumps(qualify(args.runtime,args.evidence)))
