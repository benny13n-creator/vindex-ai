"""Required execution oracle for already-produced current-job JUnit."""
import argparse,hashlib,json,subprocess
from pathlib import Path
from defusedxml import ElementTree
REQUIRED=('test_verify_prihvata_lokalni_test_klaster','test_up_dvaput_zaredom_je_idempotentno',
 'test_status_ne_ispisuje_lozinku','test_up_prijavljuje_da_klaster_vec_radi')
MODULES={'tests.test_output10_service_access':17,'tests.test_output10_full_secret_scan':10,
 'tests.test_output10_service_diagnostics':52,
 'tests.test_output10_service_startup':1,
 'tests.test_output10_confirmed_context':4,
 'tests.test_output10_service_preparation':13,
 'tests.test_output10_pg_bootstrap_contract':5,'tests.test_output10_native_proxy':1,
 'tests.test_output10_targeted_semgrep':16}
def verify(path,production=False):
    rows=ElementTree.parse(path).findall('.//testcase')
    def passed(row):return not any(row.find(n) is not None for n in ('failure','error','skipped'))
    counts={}
    for module,count in MODULES.items():
        selected=[r for r in rows if r.get('classname')==module]
        if len(selected)!=count or not all(map(passed,selected)):raise ValueError('REQUIRED_MODULE_NOT_EXECUTED_'+module)
        counts[module]=len(selected)
    names=[('tests.test_wave10_test_db_bootstrap',n) for n in REQUIRED]
    if production:names.append(('tests.test_bojan_e2e_n1_n7','test_jedan_predmet_od_prijema_do_azuriranja'))
    for module,name in names:
        selected=[r for r in rows if r.get('classname')==module and r.get('name')==name]
        if len(selected)!=1 or not passed(selected[0]):raise ValueError('REQUIRED_NODE_NOT_EXECUTED_'+name)
    return {'modules':counts,'required_nodes':[m+'::'+n for m,n in names],'status':'PASS_NAMED_EXECUTION'}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('junit');p.add_argument('--production',action='store_true');args=p.parse_args()
    result=verify(args.junit,args.production)
    result.update(junit_sha256=hashlib.sha256(Path(args.junit).read_bytes()).hexdigest(),
      execution_sha=subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),
      tree=subprocess.check_output(['git','rev-parse','HEAD^{tree}'],text=True).strip())
    print('OUTPUT10_REQUIRED_EXECUTION '+json.dumps(result))
