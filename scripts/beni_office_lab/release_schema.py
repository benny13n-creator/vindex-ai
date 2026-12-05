"""Exact S02 SQL manifest and rejecting catalog readback, no startup DDL.

This module never opens a connection. A caller must supply an authorized
connection and reviewed reference fingerprints. No production authorization
is inferred from a laboratory fingerprint or from an object's name.
"""
import hashlib
import json
from pathlib import Path
import re
import subprocess

ROOT=Path(__file__).resolve().parents[2]
FILES=('156_beni_office_mandates.sql','157_beni_office_resources.sql','158_beni_office_controls.sql',
       '159_beni_office_operation_guard.sql','160_beni_office_intake_queue.sql','161_beni_office_worker_reads.sql',
       '162_beni_office_intake_results.sql','163_beni_office_transfer_outcomes.sql','164_beni_office_result_readback.sql','165_beni_office_delegation_provenance.sql')
EXPECTED=('0953ead877f9f1a0feacb84e1ee7cb81e46661ad45662d99da1e332a3e1011eb','552591bef785b23419888bac314514223237ed08af9ae4c27fefce47a780f2b6',
'761f614dfd8631c58972aba81a984e290d26257fe7dcc5dc99cad35140397511','d99fad5964d728413f29c654d3f49cc341153689aee220321cb287e5d105bd3b',
'd5e9cb2bd5960d86143b323db74d0842cf36e1157bfc07b6c7669742b57fad46','3381beb02a8c279f19ee9670cb894631cabd0eae0bff601255dfa031bc3385a8',
'21c21e82ed7fb8651cd25e977e53f488c31b29839a6c0d4774745e963f43f377','2863a39006f9ca88b3379857994138aae798aad32def6b68420e0c0056654c4b',
'63f7be1703550d34deee964bc8280aefa54d6b92230cdd2be3f1169eecd8eae2','d332df6cd2958a37c8a1cf1843ad93e91b79a66ab7de8d678ae762a10d6dfb34')
TABLES=('beni_office_instances','beni_office_credentials','beni_processing_mandates','beni_processing_events','beni_processing_sources',
'intake_jobs','intake_audit_log','intake_documents','intake_review_queue','intake_processing_outcomes','intake_job_segments','extracted_entities',
'predmeti','kancelarije','kancelarija_clanovi','predmet_delegiranja','objects','buckets')
ROLES=('beni_office_store','beni_office_control','beni_office_worker')
PREFIX_STATE_SQL="SELECT EXISTS(SELECT 1 FROM public.intake_jobs WHERE storage_path LIKE 'beni-office/%') AS existing_office_prefix"


def git(*args):return subprocess.check_output(['git','-c','safe.directory='+str(ROOT),*args],cwd=ROOT)


def package(revision='HEAD'):
    files=[]
    for name,expected in zip(FILES,EXPECTED):
        raw=git('show',revision+':migrations/'+name)
        if hashlib.sha256(raw).hexdigest()!=expected:raise ValueError('OFFICE_RELEASE_SQL_DRIFT')
        text=raw.decode('utf-8')
        if not re.search(r"SET LOCAL lock_timeout\s*=\s*'5s'",text) or not re.search(r"SET LOCAL statement_timeout\s*=\s*'60s'",text):raise ValueError('OFFICE_RELEASE_TIMEOUT_DRIFT')
        files.append({'path':'migrations/'+name,'bytes':len(raw),'sha256':expected,'sql':text})
    return files


def function_names():
    text='\n'.join(f['sql'] for f in package())
    return sorted(set(re.findall(r'CREATE (?:OR REPLACE )?FUNCTION public\.([a-z_]+)\(',text)))


def queries():
    # Exactly scoped metadata only; no business rows, source bodies or secrets.
    return {
      'relations':"""SELECT n.nspname,c.relname,pg_get_userbyid(c.relowner),c.relrowsecurity,c.relforcerowsecurity,
        ARRAY(SELECT pg_get_userbyid(a.grantor)||':'||CASE WHEN a.grantee=0 THEN 'PUBLIC' ELSE pg_get_userbyid(a.grantee) END||':'||a.privilege_type||':'||a.is_grantable
          FROM aclexplode(coalesce(c.relacl,acldefault('r',c.relowner))) a ORDER BY 1)
        FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname IN ('public','storage') AND c.relkind IN ('r','p') AND c.relname=ANY(%s) ORDER BY 1,2""",
      'columns':"""SELECT n.nspname,c.relname,a.attname,format_type(a.atttypid,a.atttypmod),a.attnotnull,pg_get_expr(d.adbin,d.adrelid),a.attidentity,a.attgenerated,ARRAY(SELECT pg_get_userbyid(x.grantor)||':'||CASE WHEN x.grantee=0 THEN 'PUBLIC' ELSE pg_get_userbyid(x.grantee) END||':'||x.privilege_type||':'||x.is_grantable FROM aclexplode(a.attacl) x ORDER BY 1)
        FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid JOIN pg_namespace n ON n.oid=c.relnamespace LEFT JOIN pg_attrdef d ON d.adrelid=c.oid AND d.adnum=a.attnum
        WHERE n.nspname IN ('public','storage') AND c.relname=ANY(%s) AND a.attnum>0 AND NOT a.attisdropped ORDER BY 1,2,a.attnum""",
      'constraints':"""SELECT n.nspname,c.relname,t.conname,pg_get_constraintdef(t.oid,true),t.convalidated FROM pg_constraint t
        JOIN pg_class c ON c.oid=t.conrelid JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname IN ('public','storage') AND c.relname=ANY(%s) ORDER BY 1,2,3""",
      'policies':"""SELECT n.nspname,c.relname,p.polname,p.polcmd,p.polpermissive,
        ARRAY(SELECT CASE WHEN r=0 THEN 'PUBLIC' ELSE pg_get_userbyid(r) END FROM unnest(p.polroles) r ORDER BY 1),
        pg_get_expr(p.polqual,p.polrelid),pg_get_expr(p.polwithcheck,p.polrelid)
        FROM pg_policy p JOIN pg_class c ON c.oid=p.polrelid JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname IN ('public','storage') AND c.relname=ANY(%s) ORDER BY 1,2,3""",
      'triggers':"""SELECT n.nspname,c.relname,t.tgname,t.tgenabled,pg_get_triggerdef(t.oid,true)
        FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE NOT t.tgisinternal AND n.nspname IN ('public','storage') AND c.relname=ANY(%s) ORDER BY 1,2,3""",
      'indexes':"""SELECT schemaname,tablename,indexname,indexdef FROM pg_indexes WHERE schemaname IN ('public','storage') AND tablename=ANY(%s) ORDER BY 1,2,3""",
      'schemas':"""SELECT n.nspname,pg_get_userbyid(n.nspowner),ARRAY(SELECT pg_get_userbyid(a.grantor)||':'||CASE WHEN a.grantee=0 THEN 'PUBLIC' ELSE pg_get_userbyid(a.grantee) END||':'||a.privilege_type||':'||a.is_grantable FROM aclexplode(coalesce(n.nspacl,acldefault('n',n.nspowner))) a ORDER BY 1) FROM pg_namespace n WHERE n.nspname=ANY(%s) ORDER BY 1""",
      'dependency_roles':"""SELECT rolname FROM pg_roles WHERE rolname=ANY(%s) ORDER BY 1""",
      'functions':"""SELECT p.proname,pg_get_function_identity_arguments(p.oid),pg_get_userbyid(p.proowner),p.prosecdef,p.provolatile,p.proconfig,
        pg_get_functiondef(p.oid),ARRAY(SELECT pg_get_userbyid(a.grantor)||':'||CASE WHEN a.grantee=0 THEN 'PUBLIC' ELSE pg_get_userbyid(a.grantee) END||':'||a.privilege_type||':'||a.is_grantable
        FROM aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a ORDER BY 1)
        FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname='public' AND p.proname=ANY(%s) ORDER BY 1,2""",
      'roles':"""SELECT rolname,rolsuper,rolinherit,rolcreaterole,rolcreatedb,rolcanlogin,rolreplication,rolbypassrls FROM pg_roles WHERE rolname=ANY(%s) ORDER BY 1""",
      'memberships':"""SELECT r.rolname,m.rolname,a.admin_option,to_jsonb(a)->>'inherit_option',to_jsonb(a)->>'set_option' FROM pg_auth_members a JOIN pg_roles r ON r.oid=a.roleid JOIN pg_roles m ON m.oid=a.member
        WHERE r.rolname=ANY(%s) OR m.rolname=ANY(%s) ORDER BY 1,2"""}


def query_arguments(name):
    return (['public','storage'],) if name=='schemas' else (['anon','authenticated','service_role'],) if name=='dependency_roles' else (list(ROLES),list(ROLES)) if name=='memberships' else (function_names(),) if name=='functions' else (list(ROLES),) if name=='roles' else (list(TABLES),)


def catalog(c):
    return {name:c.execute(query,query_arguments(name)).fetchall() for name,query in queries().items()}


def metadata_review():
    result=[]
    for name,query in queries().items():
        for values in query_arguments(name):
            # All values come from the closed code-owned metadata inventory.
            literal="ARRAY["+','.join("'"+value.replace("'","''")+"'" for value in values)+"]::text[]"
            query=query.replace('%s',literal,1)
        if '%s' in query:raise ValueError('OFFICE_METADATA_PARAMETERS_INCOMPLETE')
        result.append({'name':name,'sql':query,'kind':'METADATA_SELECT_ONLY'})
    return {'id':'S02_M12','queries':result,'production_executed':False,'business_rows':False,'requires_exact_approval':True}


def fingerprint(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),default=str).encode()).hexdigest()


def position(c,reviewed_profiles):
    if len(reviewed_profiles)!=len(FILES)+1 or len(set(reviewed_profiles))!=len(reviewed_profiles):raise ValueError('OFFICE_RELEASE_PROFILE_INCOMPLETE')
    current=fingerprint(catalog(c))
    matches=[i for i,expected in enumerate(reviewed_profiles) if expected==current]
    if len(matches)!=1:raise ValueError('OFFICE_RELEASE_SCHEMA_UNKNOWN_OR_DRIFTED')
    return matches[0]


def apply_next(c,reviewed_profiles):
    index=position(c,reviewed_profiles)
    if index==len(FILES):return {'state':'ALREADY_COMPLETE','applied':None}
    if c.execute(PREFIX_STATE_SQL).fetchone()[0]:raise ValueError('OFFICE_EXISTING_PREFIX_REQUIRES_REVIEW')
    selected=package()[index]
    try:c.execute(selected['sql'])
    except Exception:
        c.rollback()  # only the exact file's explicit transaction
        raise
    actual=position(c,reviewed_profiles)
    if actual!=index+1:raise ValueError('OFFICE_RELEASE_POSTCONDITION_UNKNOWN')
    return {'state':'COMMITTED','applied':selected['path'],'sha256':selected['sha256'],'position':actual}


def manifest():return {'files':[{k:v for k,v in f.items() if k!='sql'} for f in package()],
    'catalog_inventory':{'relations':list(TABLES),'functions':function_names(),'scoped_group_roles':list(ROLES)},
    'transaction':'one BEGIN/COMMIT per file, in listed order','lock_timeout':'5s','statement_timeout':'60s',
    'preflight_state_boolean':PREFIX_STATE_SQL,'first_release_expected_existing_prefix':False,
    'postgrest_after_full_package':"NOTIFY pgrst,'reload schema'",'production_approval':False,
    'profile_requirement':'reviewed target pre/post fingerprints, not object-name existence or a LAB authorization'}


if __name__=='__main__':print(json.dumps(manifest()))
