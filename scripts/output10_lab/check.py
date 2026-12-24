"""Repeatable local offline regressions; explicit Auth/DB/Storage test doubles.

python -m scripts.output10_lab.check --output <outside-source> --tokenizer-cache <existing-cache>
No installation, download, production configuration, or resource adoption.
Native PostgreSQL and browser gates are separate commands and statuses.
"""
import argparse
import json
import os
from pathlib import Path
import sys
from uuid import uuid4
from scripts.output10_lab.source import ROOT,fingerprint

TESTS=(
 'tests/test_output10_manifest.py','tests/test_output10_word.py','tests/test_output10_eml.py',
 'tests/test_output10_invoice.py','tests/output10_invoice_boundary_probe.py',
 'tests/test_output10_archive.py','tests/test_output10_bounded_storage.py',
 'tests/test_output10_case_closure.py','tests/test_output10_draft_adapter.py',
 'tests/test_output10_canary.py','tests/test_output10_gmail_transport.py',
 'tests/test_output10_gmail_entry.py','tests/test_output10_gmail_workflow.py',
 'tests/test_output10_gmail_lab.py',
 'tests/test_output10_gmail_oauth.py','tests/test_billing_atomic_api.py',
 'tests/test_billing_recurring_atomic.py','tests/test_recurring.py','tests/test_n2_recurring_schema.py',
 'tests/test_v36b_recurring_zero_row_guard.py','tests/test_v36c_audit_recurring_template.py',
 'tests/test_blackswan_mission001.py','tests/test_v37_audit_faktura_create.py','tests/test_phoenix_mission_011_billing_reference_integrity.py',
 'tests/test_output10_service_contract.py','tests/test_output10_scan_chain.py',
 'tests/test_output10_service_draft_baseline.py',
 'tests/test_output10_linked_originals.py','tests/test_lambda003_klijenti_role_fail_closed.py',
 'tests/test_output10_scope_review.py',
 'tests/test_output10_module_readers.py','tests/test_output10_office_readers.py',
 'tests/test_output10_intake_readers.py','tests/test_output10_reasoning_readers.py',
 'tests/test_output10_final_readers.py','tests/test_output10_related_readers.py',
 'tests/test_output10_parent_history.py',
 'tests/test_output10_pagination.py','tests/test_z017_registar_offset.py',
 'tests/test_output10_service_launcher.py',
 'tests/test_output10_whole_inventory.py','tests/output10_whole_case_acceptance.py',
 'tests/test_client_portal.py','tests/test_v36e_client_portal_zero_row_guard.py','tests/test_v36f_audit_client_portal_upload.py',
 'tests/test_ns005_t8_nacrti.py','tests/test_ns005_t10_naplata.py','tests/test_n5_naplata.py',
 'tests/test_n5_false_success.py','tests/test_billing_reports.py','tests/test_lambda008_certification.py',
 'tests/test_s13_lab_bootstrap.py','tests/test_intake_original_file_storage.py',
 'tests/test_n04_case_export_integrity.py','tests/test_c1_export_stages.py',
 'tests/test_ns3_export_audit_fail_closed.py','tests/test_ns2b_export_audit_ordering.py',
 'tests/test_night01_obligations.py','tests/test_night01_confirmed_fields.py',
 'tests/test_wave11_release_identity.py',
 'tests/test_output10_pypdf_cmap_limits.py','tests/test_output10_bojan_fixture_contract.py',
 'tests/test_output10_bootstrap_guard.py',
 'tests/test_output10_service_access.py',
 'tests/test_output10_service_diagnostics.py',
 'tests/test_output10_service_startup.py',
 'tests/test_output10_confirmed_context.py',
 'tests/test_output10_service_preparation.py',
 'tests/test_output10_pg_bootstrap_contract.py',
 'tests/test_output10_native_proxy.py',
 'tests/test_output10_full_secret_scan.py',
 'tests/test_output10_targeted_semgrep.py',
 'tests/test_output10_named_ci.py',
 'tests/test_extractor_pdf_empty.py','tests/test_extractor_ocr.py','tests/test_ns3_n06_pdf_neispravan.py',
)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',required=True);parser.add_argument('--tokenizer-cache',required=True)
    args=parser.parse_args()
    if (ROOT/'.env').exists():raise ValueError('OUTPUT10_ENV_FILE_REFUSED')
    cache=Path(args.tokenizer_cache).resolve()
    if not (cache/'9b5ad71b2ce5302211f9c61530b329a4922fc6a4').is_file():raise ValueError('OUTPUT10_EXISTING_TOKENIZER_CACHE_REQUIRED')
    from scripts.s13_finance_lab.runner import output_path
    base=output_path(args.output);run_id=uuid4().hex;folder=base/run_id;folder.mkdir(parents=True)
    source=fingerprint()
    # The desktop can inject a multi-entry Git config, which imported tests
    # partially clear. Use one complete, process-local read-only configuration
    # for this owned checkout. Do not alter user/global/repository Git settings.
    for key in list(os.environ):
        if key.startswith('GIT_CONFIG_'):os.environ.pop(key,None)
    os.environ.update(GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL=os.devnull,
      GIT_CONFIG_COUNT='1',GIT_CONFIG_KEY_0='safe.directory',GIT_CONFIG_VALUE_0=str(ROOT))
    import subprocess
    for revision in ('HEAD','f87f9e45','966e0e77'):
        subprocess.run(['git','cat-file','-e',revision+'^{commit}'],cwd=ROOT,check=True,capture_output=True)
    for key in list(os.environ):
        if key.startswith(('SUPABASE_','OPENAI_','PINECONE_','VINDEX_TEST_DB_','SENTRY_','ELEVENLABS_','SEF_')):
            os.environ.pop(key,None)
    os.environ.update(PYTHON_DOTENV_DISABLED='1',PYTHONUTF8='1',TIKTOKEN_CACHE_DIR=str(cache),
      BENI_NIGHT_NETWORK_EVIDENCE=str(folder/'network.json'),NIGHT01_OUTPUT10_EVIDENCE=str(folder))
    # Guard before importing application modules or collecting tests.
    from tests.beni_night import offline as guard
    from scripts.output10_lab.tls import prepare
    prepare()
    import pytest
    from types import SimpleNamespace
    from tests.ns005_harness import Baza
    telemetry=[];audit=Baza({'audit_immutable':[]})
    class LocalTelemetry:
        def table(self,name):
            assert name=='usage_events';return self
        def insert(self,row):
            telemetry.append({'feature':row['feature'],'action':row['action']})
            return SimpleNamespace(execute=lambda:SimpleNamespace(data=[]))
    class NamedTransportDoubles:
        @pytest.fixture(autouse=True)
        def default_transports(self,monkeypatch):
            import routers.analytics as analytics
            import api
            monkeypatch.setattr(analytics,'_get_supa',lambda:LocalTelemetry())
            monkeypatch.setattr(api,'_get_supa',lambda:audit)
    junit=folder/'junit.xml'
    code=pytest.main(['-q','-p','tests.beni_night.offline','-p','no:cacheprovider',
      '--basetemp='+str(folder/'pytest-temp'),'--junitxml='+str(junit),'--tb=short',*TESTS],plugins=[NamedTransportDoubles()])
    unchanged=fingerprint()==source
    from defusedxml import ElementTree
    cases=ElementTree.parse(junit).findall('.//testcase') if junit.is_file() else []
    skipped=sum(c.find('skipped') is not None for c in cases)
    failed=sum(c.find('failure') is not None or c.find('error') is not None for c in cases)
    result={'source':source,'source_unchanged':unchanged,'python':sys.version,'tests':list(TESTS),'executed':len(cases),
      'skipped':skipped,'failed':failed,'exit_code':int(code),'network':guard.snapshot(),'local_telemetry_calls':len(telemetry),
      'boundary':'ASGI/renderers/AES real; Auth/DB/Storage/analytics transports explicitly doubled; NOT_REAL_SERVICES'}
    success=code==0 and unchanged and bool(cases) and skipped==0 and failed==0 and guard.counts['unexpected_outbound_attempts']==0
    result['status']='PASS_LOCAL' if success else 'FAIL'
    (folder/'manifest.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'status':result['status'],'executed':len(cases),'manifest':str(folder/'manifest.json')}))
    return 0 if success else 1

if __name__=='__main__':raise SystemExit(main())
