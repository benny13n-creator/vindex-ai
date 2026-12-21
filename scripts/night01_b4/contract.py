"""Pure B4 source/schema/result contract; importing never creates resources."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

REPO='benny13n-creator/vindex-ai'
BRANCH='codex/night-01-ocr-language-local'
ANCHOR='54216f884bda22fe8326cbe4dc04b5e6bc4dff55'
ROOT=Path(__file__).resolve().parents[2]
ADDITIVE=tuple('migrations/'+n for n in ('167_intake_confirmed_fields.sql','168_intake_source_review.sql','169_matter_taxonomy.sql','170_intake_draft.sql','171_serbian_matter_search.sql','172_intake_original_warning.sql','173_intake_ocr_source.sql'))
ALLOWED=('.github/workflows/night01-b4.yml','docs/v2-execution/BENI_REGISTAR_SPRINTOVA.md')
PREFIXES=('scripts/night01_b4/','tests/night01_b4/','docs/implementation/night01-b4/')

def require(ok,code):
    if not ok:raise ValueError(code)

def git(root,*args,raw=False):
    p=subprocess.run(['git','-C',str(root),*args],capture_output=True,timeout=15)
    require(p.returncode==0,'B4_GIT_OBJECT_OR_COMMAND_UNCONFIRMED')
    return p.stdout if raw else p.stdout.decode('utf-8').strip()

def identity(root,env,event):
    require(env.get('GITHUB_ACTIONS')=='true' and env.get('GITHUB_EVENT_NAME')=='push','B4_PUSH_EVENT_REQUIRED')
    require(env.get('GITHUB_REPOSITORY')==REPO and event.get('repository',{}).get('full_name')==REPO
       and event.get('repository',{}).get('private') is False,'B4_PUBLIC_DESTINATION_REPOSITORY_REQUIRED')
    ref='refs/heads/'+BRANCH
    require(env.get('GITHUB_REF')==ref and event.get('ref')==ref and event.get('deleted') is False,'B4_REVIEW_BRANCH_REQUIRED')
    require(not event.get('forced',True),'B4_FORCE_PUSH_REFUSED')
    claimed=env.get('GITHUB_SHA');require(isinstance(claimed,str) and re.fullmatch('[0-9a-f]{40}',claimed) is not None
       and event.get('after')==claimed,'B4_EVENT_SHA_MISMATCH')
    root=Path(root).resolve();require(Path(git(root,'rev-parse','--show-toplevel')).resolve()==root,'B4_CHECKOUT_ROOT_MISMATCH')
    actual=git(root,'rev-parse','--verify','HEAD');tree=git(root,'rev-parse','--verify','HEAD^{tree}')
    require(actual==claimed and git(root,'rev-parse','--verify','refs/remotes/origin/'+BRANCH)==actual,'B4_ACTUAL_CHECKOUT_MISMATCH')
    require(git(root,'show','-s','--format=%P',actual).split()==[ANCHOR],'B4_SINGLE_REVIEW_COMMIT_ON_PROGRAM_REQUIRED')
    for obj,kind in [(actual,'commit'),(ANCHOR,'commit'),(tree,'tree')]:require(git(root,'cat-file','-t',obj)==kind,'B4_OBJECT_KIND_MISMATCH')
    changed=git(root,'diff','--name-only',ANCHOR,actual).splitlines()
    require(bool(changed) and all(n in ALLOWED or n.startswith(PREFIXES) for n in changed),'B4_PROGRAM_OR_UNAPPROVED_DELTA')
    require(not git(root,'status','--porcelain'),'B4_DIRTY_CHECKOUT')
    return {'execution_sha':actual,'tree':tree,'parent_sha':ANCHOR,'program_sha':ANCHOR,'head_ref':BRANCH,'repository':REPO,'event':'push','changed_files':changed}

def preflight(root,env,event,*,platform,version,euid,os_release):
    require(platform=='linux' and version[:2]==(3,11) and euid!=0,'B4_UBUNTU_NONROOT_PY311_REQUIRED')
    require(env.get('RUNNER_ENVIRONMENT')=='github-hosted' and env.get('RUNNER_OS')=='Linux'
       and 'VERSION_ID="24.04"' in os_release,'B4_STANDARD_UBUNTU_REQUIRED')
    require(Path(env.get('RUNNER_TEMP','')).is_absolute(),'B4_RUNNER_TEMP_REQUIRED')
    require(all(re.fullmatch('[1-9][0-9]*',env.get(k,'')) for k in ['GITHUB_RUN_ID','GITHUB_RUN_ATTEMPT']),'B4_RUN_ID_REQUIRED')
    require(not any(env.get(k) for k in ['SUPABASE_URL','SUPABASE_SERVICE_KEY','DATABASE_URL','PGPASSWORD','OPENAI_API_KEY','PINECONE_API_KEY']),'B4_AMBIENT_CREDENTIAL_REFUSED')
    require(all(p.name in ['.env.example','.env.template'] for p in Path(root).glob('.env*')),'B4_PRIVATE_ENV_FILE_REFUSED')
    return identity(root,env,event)

def schema(root=ROOT):
    # Same reviewed canonical baseline selections as the existing r13 LAB.
    # No old release/activation packages, Auth stand-in or handcrafted schema.
    from scripts.r13_ci_lab.schema import BENI_PREFIXES,statement_text,PROJECTION_SQL,PROJECTION_LABEL
    paths=[Path(root)/'supabase_setup.sql',Path(root)/'migrations/002_klijenti_crm.sql']
    for prefix in BENI_PREFIXES:
        found=list((Path(root)/'migrations').glob(prefix+'*.sql'));require(len(found)==1,'B4_CANONICAL_SOURCE_AMBIGUOUS');paths+=found
    for p in paths:
        raw=p.read_bytes();text=statement_text(p)
        yield {'path':p.relative_to(root).as_posix(),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'executed_sha256':hashlib.sha256(text.encode()).hexdigest(),'selection':'existing r13 statement_text selection'},text
    yield {'path':PROJECTION_LABEL,'executed_sha256':hashlib.sha256(PROJECTION_SQL.encode()).hexdigest(),'selection':'existing r13 baseline projection'},PROJECTION_SQL
    from scripts.s17_beni_lab.upgrade_schema import baseline_fragments
    for f in baseline_fragments():yield {'path':f['label'],'executed_sha256':hashlib.sha256(f['sql'].encode()).hexdigest(),'selection':'existing r13 baseline fragment'},f['sql']
    for name in ADDITIVE:
        p=Path(root)/name;raw=p.read_bytes();text=raw.decode('utf-8');require(b'\r' not in raw,'B4_ADDITIVE_REQUIRES_RAW_LF')
        require(raw==git(root,'cat-file','blob',ANCHOR+':'+name,raw=True),'B4_ADDITIVE_DIFFERS_FROM_REVIEWED_PROGRAM')
        yield {'path':name,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'executed_sha256':hashlib.sha256(raw).hexdigest(),'selection':'whole canonical raw Git blob'},text

STEPS=('login','rpc_role_denial','fields','source_page','conflict','replay','poor_scan','summons','RLS','restart_readback','network')
def accept(proof,observer,source):
    require(proof.get('status')=='PASS','B4_BROWSER_NOT_PASS')
    require(proof.get('source')==source,'B4_BROWSER_SOURCE_MISMATCH')
    require(all(proof.get('steps',{}).get(k)=='PASS' for k in STEPS),'B4_REQUIRED_STEP_MISSING_OR_SKIPPED')
    require(proof.get('scan',{}).get('ocr_used') is True and proof.get('scan',{}).get('kind')=='raster_pdf' and proof.get('scan',{}).get('language')=='eng','B4_POSITIVE_SCAN_REQUIRED')
    require(observer.get('manual_note_preserved') is True and observer.get('foreign_unchanged') is True,'B4_MANUAL_OR_FOREIGN_STATE_CHANGED')
    require(len(observer.get('RLS',[]))==3 and all(x.get('enabled') is True for x in observer['RLS']),'B4_RLS_NOT_CONFIRMED')
    frozen=json.loads((ROOT/'tests/night01_b4/expected.json').read_text(encoding='utf-8'))
    jobs=proof.get('jobs',{});rows=observer.get('jobs',[])
    require(set(jobs)=={x['name'] for x in frozen['files']} and len(set(jobs.values()))==3 and {r['id'] for r in rows}==set(jobs.values()),'B4_JOB_IDENTITY_MISMATCH')
    for f in frozen['files']:
        matches=[r for r in rows if r['id']==jobs[f['name']] and r['hash']==f['sha256'] and r['owner']==proof.get('owner') and r.get('language')=='eng']
        require(len(matches)==1,'B4_SOURCE_HASH_OR_OWNER_MISMATCH')
    require(observer.get('decisions')==[{'id':proof.get('decision_id'),'job':jobs['fields.pdf'],'matter':proof.get('matter'),'actor':proof.get('owner')}],'B4_DECISION_LINK_MISMATCH')
    docs=observer.get('documents',[])
    require(len(docs)==1 and docs[0]['job']==jobs['fields.pdf'] and docs[0]['matter']==proof.get('matter') and docs[0]['owner']==proof.get('owner'),'B4_DOCUMENT_LINK_MISMATCH')
    require(observer.get('field_decisions')==1 and observer.get('linked_results')==1,'B4_BUSINESS_EFFECT_COUNT')
    require(observer.get('fields')=={'broj_predmeta':'P 123/26','tuzilac':'Ana Test','tuzeni':'Bora Test','sud_naziv':'Osnovni sud u Beogradu','vrednost_spora':'18000.50'},'B4_SAVED_FIELDS_MISMATCH')
    require(observer.get('unconfirmed_calendar_dates')==0 and observer.get('job_count')==3,'B4_JOB_OR_DEADLINE_MISMATCH')
    require(proof.get('unexpected_outbound')==0 and proof.get('external_browser_requests')==0,'B4_UNEXPECTED_EGRESS')
    require(proof.get('external_processor_transport')=='FORBIDDEN_AT_RUNTIME','B4_EXTERNAL_PROCESSOR_POLICY')
    return {'status':'PASS','source':source,'observer':observer,'scope':'B4 real GoTrue/PostgREST/PG/RLS/Storage/V2; local model doubles; real local OCR required for positive scan, not model/legal qualification'}
