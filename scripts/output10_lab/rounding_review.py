"""Read-only arithmetic review; no policy selection, DB or provider imports."""
import argparse, ast, hashlib, json, sys
from datetime import date
from decimal import Decimal, localcontext, ROUND_HALF_UP, ROUND_HALF_EVEN
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def review():
    raw = (ROOT/'routers/recurring.py').read_bytes()
    function = next(n for n in ast.parse(raw).body if isinstance(n, ast.FunctionDef) and n.name == '_build_faktura_row')
    namespace = {'date': date}
    exec(compile(ast.Module(body=[function], type_ignores=[]), '<actual recurring source>', 'exec'), namespace)
    cases = json.loads((ROOT/'tests/fixtures/output10/rounding_expected.json').read_text())['cases']
    cases += [{'id':'half_005','entries':['0.05'],'rate':'10','numeric':['0.05','0.01','0.06']},
              {'id':'two_005','entries':['0.05','0.05'],'rate':'10','numeric':['0.10','0.01','0.11']}]
    rows = []
    for case in cases:
        policies = {}
        for mode in (ROUND_HALF_UP, ROUND_HALF_EVEN):
            with localcontext() as ctx:
                ctx.prec=38; ctx.rounding=mode
                basis=sum(map(Decimal,case['entries']),Decimal(0)).quantize(Decimal('.01'))
                vat=(basis*Decimal(case['rate'])/100).quantize(Decimal('.01'))
                per_line=sum(((Decimal(x)*Decimal(case['rate'])/100).quantize(Decimal('.01')) for x in case['entries']),Decimal(0))
                policies[mode]={'net':str(basis),'vat':str(vat),'gross':str(basis+vat),'payable':str(basis+vat),
                                'per_line_vat_alternative':str(per_line),'per_line_payable_alternative':str(basis+per_line)}
        assert list(policies[ROUND_HALF_UP].values())[:3] == case['numeric']
        actual=namespace['_build_faktura_row']({'iznos_rsd':case['numeric'][0],'pdv_procenat':case['rate'],
                                               'naziv':'SYNTHETIC','opis':'SYNTHETIC'},'SYNTHETIC','SYNTHETIC','SYNTHETIC')
        rows.append({'case':case,'alternatives':policies,'actual_recurring':{k:actual[k] for k in ('iznos_bez_pdv','pdv_iznos','iznos_sa_pdv')}})
    return {'status':'ROUNDING_POLICY_PENDING','python':sys.version,'source_sha256':hashlib.sha256(raw).hexdigest(),
            'actual_function_lines':[function.lineno,function.end_lineno],'rows':rows,
            'discount':'NO_FIELD_IN_CURRENT_CONTRACT','writes':0,'provider_calls':0}


if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--output',required=True); args=parser.parse_args()
    result=review(); Path(args.output).write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(result['status'],len(result['rows']),'READONLY_CASES')
