"""Owned real-PG arithmetic qualification; never changes financial policy.

python -m scripts.output10_lab.rounding --output <new-owned-output>
No existing DB adoption, production credentials, network provider or SQL rollout.
"""
import argparse,hashlib,json,os,secrets,subprocess,sys
from decimal import Decimal
from pathlib import Path
from uuid import uuid4
import psycopg
from psycopg.types.json import Jsonb
from scripts.s13_finance_lab.owned import OwnedPostgres
from scripts.s13_finance_lab.schema import apply
from scripts.s13_finance_lab.runner import output_path,clean_env
from scripts.test_db import pronadji_pg_bin
from scripts.output10_lab.source import ROOT,fingerprint
from scripts.output10_lab.legacy_invoice import SQL,U,M,V

MONEY=('iznos_bez_pdv','pdv_iznos','iznos_sa_pdv')

def amounts(row):return [format(Decimal(str(row[k])),'.2f') for k in MONEY]

def equal(actual,expected,code):
    if actual!=expected:raise AssertionError(code)

def run(output):
    if (ROOT/'.env').exists():raise ValueError('ROUNDING_PRIVATE_ENV_REFUSED')
    source=fingerprint();env=dict(os.environ)
    folder=output_path(output)/uuid4().hex;folder.mkdir(parents=True)
    runtime=folder/'runtime';runtime.mkdir()
    cluster=OwnedPostgres(runtime,pronadji_pg_bin(),folder.name)
    oracle=ROOT/'tests/fixtures/output10/rounding_expected.json'
    spec=json.loads(oracle.read_text(encoding='utf-8'))
    result={'status':'FAIL','source':source,'oracle_sha256':hashlib.sha256(oracle.read_bytes()).hexdigest(),
      'python':sys.version.split()[0],
      'cases':[],'boundary':'REAL_OWNED_PG17_RPC_AND_INDEPENDENT_PDF; NO_GOTRUE_POSTGREST_BROWSER_ACCEPTANCE',
      'discount':spec['discount'],'cost':spec['cost'],'policy_changed':False}
    try:
        result['isolation']=cluster.start()
        prepared=clean_env();os.environ.clear();os.environ.update(prepared)
        from scripts.output10_lab.network import install
        network=install({cluster.port},folder/'network.json')
        from routers.billing import _generate_pdf,FakturaReq
        from routers.recurring import _build_faktura_row
        import pymupdf
        with psycopg.connect(**cluster.db,autocommit=True) as c:
            result['postgres']=c.execute('SHOW server_version').fetchone()[0]
            equal(result['postgres'].split('.')[0],'17','ROUNDING_PG17_REQUIRED')
            password=secrets.token_urlsafe(24);apply(c,password)
            for name in SQL:c.execute((ROOT/'migrations'/name).read_text(encoding='utf-8'))
            c.execute('INSERT INTO auth.users(id,email) VALUES(%s,%s)',(U,'rounding@example.invalid'))
            c.execute("INSERT INTO predmeti(id,user_id,naziv,tip) VALUES(%s,%s,'SYNTHETIC ROUNDING','parnicno')",(M,U))
            cid=str(uuid4());c.execute("INSERT INTO klijenti(id,user_id,ime) VALUES(%s,%s,'SYNTHETIC ROUNDING')",(cid,U))
        def read(i):
            with psycopg.connect(**cluster.db) as c:return c.execute('SELECT to_jsonb(f) FROM fakture f WHERE id=%s',(i,)).fetchone()[0]
        def rpc(name,args):
            # Names are fixed below, never user-provided SQL identifiers.
            assert name in ('billing_invoice_atomic','billing_invoice_convert','billing_recurring_atomic')
            with psycopg.connect(**cluster.db) as c:
                c.execute('SET LOCAL ROLE service_role')
                return c.execute('SELECT public.'+name+'('+','.join(['%s']*len(args))+')',args).fetchone()[0]
        def pdf_check(row,entries):
            raw=_generate_pdf(row,entries)
            with pymupdf.open(stream=raw,filetype='pdf') as pdf:text='\n'.join(p.get_text() for p in pdf)
            for field in MONEY:assert f'{float(row[field]):,.2f} RSD' in text,'ROUNDING_PDF_MONEY_MISMATCH'
            assert row['broj_fakture'] in text,'ROUNDING_PDF_NUMBER_MISMATCH'
            return hashlib.sha256(raw).hexdigest()
        for case in spec['cases']:
            # This is the old main's actual float algorithm, with the same
            # stored NUMERIC(12,2) entry inputs, not raw unrounded client data.
            base=sum(float(v) for v in case['entries']);old_tax=round(base*float(case['rate'])/100,2)
            equal(format(old_tax,'.2f'),case['float_tax'],'OLD_ORACLE_MISMATCH')
            record={'case':case['id'],'entries':case['entries'],'rate':case['rate'],
              'old_float':[format(base,'.2f'),format(old_tax,'.2f'),format(base+old_tax,'.2f')],
              'ordinary':{},'proforma':{}}
            for proforma,label in ((False,'ordinary'),(True,'proforma')):
                ids=[str(uuid4()) for _ in case['entries']]
                with psycopg.connect(**cluster.db,autocommit=True) as c:
                    for eid,value in zip(ids,case['entries']):
                        c.execute("INSERT INTO billing_entries(id,user_id,predmet_id,opis,iznos_rsd) VALUES(%s,%s,%s,'SYNTHETIC approved amount',%s)",(eid,U,M,Decimal(value)))
                body={'predmet_id':M,'entry_ids':sorted(ids),'klijent_naziv':'SYNTHETIC ROUNDING',
                  'klijent_adresa':None,'klijent_pib':None,'pdv_stopa':case['rate'],'napomena':None,
                  'is_proforma':proforma,'datum_dospeca':'2030-04-09'}
                row=rpc('billing_invoice_atomic',(U,str(uuid4()),Jsonb(body),False))['faktura']
                stored=read(row['id']);equal(amounts(row),case['numeric'],'ROUNDING_RPC_ORACLE');equal(amounts(stored),case['numeric'],'ROUNDING_DB_ORACLE')
                entries=[{'opis':'SYNTHETIC amount','iznos_rsd':v} for v in case['entries']]
                record[label]={'id':row['id'],'number':row['broj_fakture'],'amounts':amounts(stored),
                  'pdf_sha256':pdf_check(stored,entries)}
                if proforma:
                    rpc('billing_invoice_convert',(U,row['id']))
                    converted=read(row['id']);equal(amounts(converted),case['numeric'],'CONVERSION_CHANGED_MONEY')
                    record['converted']={'id':converted['id'],'number':converted['broj_fakture'],'amounts':amounts(converted),
                      'pdf_sha256':pdf_check(converted,entries)}
            tid=str(uuid4())
            with psycopg.connect(**cluster.db,autocommit=True) as c:
                c.execute("INSERT INTO recurring_templates(id,user_id,klijent_id,predmet_id,naziv,ucestalost,iznos_rsd,pdv_procenat,opis,sledeci_datum) VALUES(%s,%s,%s,%s,'SYNTHETIC','mesecno',%s,%s,'SYNTHETIC quoted work','2030-01-31')",(tid,U,cid,M,Decimal(case['numeric'][0]),Decimal(case['rate'])))
                tpl=c.execute('SELECT to_jsonb(t) FROM recurring_templates t WHERE id=%s',(tid,)).fetchone()[0]
            quote=_build_faktura_row(tpl,U,'SERVER_ASSIGNED','SYNTHETIC ROUNDING')
            rbody={'intent':{'template_id':tid,'period':'2030-01-31','revision':None},'source':tpl,'quote':quote}
            row=rpc('billing_recurring_atomic',(U,str(uuid4()),Jsonb(rbody),False))['faktura'];stored=read(row['id'])
            equal(amounts(stored),amounts(quote),'RECURRING_CHANGED_EXISTING_QUOTE')
            record['recurring']={'id':row['id'],'number':row['broj_fakture'],'amounts':amounts(stored),'pdf_sha256':pdf_check(stored,[])}
            record['cross_writer_equal']=record['ordinary']['amounts']==record['recurring']['amounts']
            record['old_ordinary_equal']=record['old_float']==record['ordinary']['amounts']
            result['cases'].append(record)
        result['unsupported_invoice_fields']=[x for x in ('popust','discount','troskovi') if x not in FakturaReq.model_fields]
        from scripts.output10_lab.rounding_reports import verify
        result['reports']=verify({**cluster.db,'user':'s13_lab_runtime','password':password},U,V,folder)
        result['policy_review_required']=[r['case'] for r in result['cases'] if not r['cross_writer_equal'] or not r['old_ordinary_equal']]
        result['network']=network;assert not network['unexpected_outbound_attempts']
        result['status']='PASS_MEASUREMENT_POLICY_REVIEW_REQUIRED'
    except BaseException as exc:
        result['failure']={'class':type(exc).__name__,'code':str(exc) if str(exc).replace('_','').isalnum() else 'ROUNDING_EXECUTION_FAILED','sqlstate':getattr(exc,'sqlstate',None)}
        if cluster.failure:
            text=cluster.failure['diagnostic']
            result['native_failure']={'tool':cluster.failure['tool'],'exit':cluster.failure['exit_code'],
              'diagnostic_sha256':hashlib.sha256(text.encode()).hexdigest(),'diagnostic_bytes':len(text.encode())}
    finally:
        result['cleanup']=cluster.cleanup();os.environ.clear();os.environ.update(env)
        result['source_unchanged']=fingerprint()==source
        if not result['source_unchanged']:result['status']='FAIL'
        (folder/'manifest.json').write_text(json.dumps(result,indent=2,default=str)+'\n',encoding='utf-8')
    print(json.dumps({'status':result['status'],'manifest':str(folder/'manifest.json'),'failure':result.get('failure')}))
    return 0 if result['status'].startswith('PASS_') else 1

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',required=True);raise SystemExit(run(p.parse_args().output))
