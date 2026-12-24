"""Synthetic launcher observability only; no Docker/network/Auth acceptance."""
import io,json,sys
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError
import pytest
from scripts.output10_lab import services

ROOT=Path(services.__file__).resolve().parents[2]
LOCK=json.loads((ROOT/'scripts/r13_ci_lab/sources.json').read_text())
MEMBER='docker/docker-compose.yml'
HEAD='21765d3b52716ff6bae00438a9f9536b24451c9f'
BASE='139d5e22003c68c4dc7c7c23b29dc5b20ec605d0'
SENSITIVE='SYNTHETIC_PRIVATE_RESPONSE_MUST_NOT_BE_EXPORTED'

@pytest.mark.parametrize('status',[404,429,503])
def test_real_launcher_keeps_http_failure_precise_without_retry_or_cycle(monkeypatch,tmp_path,capsys,status):
 from scripts.night01_b4 import runner as b4
 from scripts.r13_ci_lab import s13_acceptance
 monkeypatch.setenv('RUNNER_TEMP',str(tmp_path));monkeypatch.setenv('GITHUB_RUN_ID','135');monkeypatch.setenv('GITHUB_RUN_ATTEMPT','1')
 monkeypatch.setattr(sys,'argv',['services','run','--head',HEAD,'--base',BASE])
 identity={'head_sha':HEAD,'base_sha':BASE,'execution_sha':'1'*40,'tree':'2'*40}
 monkeypatch.setattr(services.c,'preflight',lambda *_:identity)
 calls=[];holder={}
 def load(folder):
  results=folder/'results';results.mkdir();holder['results']=results
  def save(name,value):(results/name).write_text(json.dumps(value),encoding='utf-8')
  def download():
   calls.append('download')
   raise HTTPError(LOCK['source_base']+MEMBER,status,SENSITIVE,{'Private':SENSITIVE},io.BytesIO(SENSITIVE.encode()))
  def run(args,**kwargs):
   calls.append(tuple(args))
   return SimpleNamespace(returncode=1 if args[1:3]==['image','inspect'] else 0,stdout='',stderr='')
  return SimpleNamespace(BASE=folder,RESULTS=results,LOCK=LOCK,run=run,save=save,download=download,app_tag=lambda:'synthetic-owned-image')
 monkeypatch.setattr(b4,'load_lab',load)
 monkeypatch.setattr(s13_acceptance,'build',lambda *_:pytest.fail('BUILD_AFTER_FAILED_DOWNLOAD'))
 monkeypatch.setattr(services,'cycle',lambda *_:pytest.fail('CYCLE_AFTER_FAILED_DOWNLOAD'))
 code=services.main();folder=holder['results']
 failure=json.loads((folder/'output10-failure.json').read_text())
 result=json.loads((folder/'output10-result.json').read_text())
 assert code==2 and result['status']=='NOT_PASSED' and result['cycles']==[]
 assert json.loads((folder/'output10-cleanup.json').read_text())['ok'] is True
 assert calls.count('download')==1
 assert SENSITIVE not in capsys.readouterr().out and SENSITIVE not in json.dumps(failure)
 assert failure['phase']=='UPSTREAM_DOWNLOAD'
 assert failure['class']=='HTTPError' and failure['code']=='OUTPUT10_UPSTREAM_HTTP_ERROR'
 assert failure['http_status']==status and failure['upstream_member']==MEMBER

@pytest.mark.parametrize('url',[
 'https://example.invalid/private?access_token='+SENSITIVE,
 'https://user:'+SENSITIVE+'@raw.githubusercontent.com/supabase/supabase/33b35d8bc181dcccec62165fdf9d8e2e9a74a4ed/'+MEMBER,
 LOCK['source_base']+MEMBER+'?secret='+SENSITIVE])
def test_unmapped_url_and_response_are_never_exported(url):
 from scripts.output10_lab import service_preparation as p
 error=HTTPError(url,503,SENSITIVE,{'Private':SENSITIVE},io.BytesIO(SENSITIVE.encode()))
 proof=p.failure(error,'UPSTREAM_DOWNLOAD',LOCK)
 assert proof=={'class':'HTTPError','code':'OUTPUT10_UPSTREAM_HTTP_ERROR','phase':'UPSTREAM_DOWNLOAD','http_status':503,'upstream_member':'UNMAPPED'}
 assert SENSITIVE not in json.dumps(proof) and 'http' not in proof['upstream_member'].lower()

def test_non_http_identifier_keeps_existing_failure_contract():
 from scripts.output10_lab import service_preparation as p
 assert p.failure(ValueError('OUTPUT10_SOURCE_DRIFT'),'FINAL_SOURCE_CHECK',LOCK)=={'class':'ValueError','code':'OUTPUT10_SOURCE_DRIFT','phase':'FINAL_SOURCE_CHECK'}

def test_http_exception_from_another_phase_is_not_claimed_as_download():
 from scripts.output10_lab import service_preparation as p
 proof=p.failure(HTTPError(LOCK['source_base']+MEMBER,503,SENSITIVE,None,None),'APP_BUILD',LOCK)
 assert proof=={'class':'HTTPError','code':'OUTPUT10_EXECUTION_FAILED','phase':'APP_BUILD'}

@pytest.mark.parametrize('status',[None,True,'503',999])
def test_invalid_status_cannot_be_reported_as_a_known_http_code(status):
 from scripts.output10_lab import service_preparation as p
 proof=p.failure(HTTPError(LOCK['source_base']+MEMBER,status,SENSITIVE,None,None),'UPSTREAM_DOWNLOAD',LOCK)
 assert proof['http_status'] is None

def test_member_allowlist_matches_only_existing_versioned_source_lock():
 from scripts.output10_lab import service_preparation as p
 assert set(p.MEMBERS)==set(LOCK['files']) and p.BASE==LOCK['source_base']
