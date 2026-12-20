"""Read-only static inventory. Never imports application code or reads env/secrets.

Run from repo: python scripts/night01_model_inventory.py --output <local-json>
Dynamic arguments are explicitly unresolved; this is not runtime coverage.
"""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[1]

def inventory():
    names=subprocess.check_output(['git','ls-files','--cached','--others','--exclude-standard','-z'],cwd=ROOT).decode().split('\x00')
    sources=[];calls=[];refs=[];failures=[]
    for name in sorted(set(names)):
        if not name.endswith('.py') or name.split('/')[0] in {'tests','scripts','docs'} or '/tests/' in name:continue
        p=ROOT/name
        if not p.is_file():continue
        raw=p.read_bytes()
        try:tree=ast.parse(raw.decode('utf-8-sig'))
        except (SyntaxError,UnicodeError) as e:failures.append({'path':name,'error':type(e).__name__});continue
        parent={c:n for n in ast.walk(tree) for c in ast.iter_child_nodes(n)}
        source={'path':name,'sha256':hashlib.sha256(raw).hexdigest()}
        sdk=sorted({ast.unparse(n.func) for n in ast.walk(tree) if isinstance(n,ast.Call) and ast.unparse(n.func).split('.')[-1] in {'OpenAI','AsyncOpenAI','AzureOpenAI','AsyncAzureOpenAI'}})
        bindings={}
        for n in ast.walk(tree):
            if isinstance(n,ast.Assign):
                for t in n.targets:
                    if isinstance(t,ast.Name):bindings[t.id]=n.value
        used=False
        for n in ast.walk(tree):
            if isinstance(n,ast.Constant) and isinstance(n.value,str) and 'gpt-4o' in n.value and len(n.value)<160 and not isinstance(parent.get(n),ast.Expr):
                refs.append({'path':name,'line':n.lineno,'kind':'STATIC_LITERAL_REFERENCE_NOT_A_CALL','literal':n.value});used=True
            if not isinstance(n,ast.Call):continue
            kw={k.arg:k.value for k in n.keywords if k.arg}
            if 'model' not in kw:continue
            used=True;model=kw['model'];hint=bindings.get(model.id) if isinstance(model,ast.Name) else model
            expr=ast.unparse(model);resolved=ast.unparse(hint) if hint else None
            function=n
            while function in parent and not isinstance(function,(ast.FunctionDef,ast.AsyncFunctionDef)):function=parent[function]
            handlers=[]
            if isinstance(function,(ast.FunctionDef,ast.AsyncFunctionDef)):
                handlers=sorted({ast.unparse(h.type) if h.type else 'bare-except' for h in ast.walk(function) if isinstance(h,ast.ExceptHandler)})
            def value(key):return ast.unparse(kw[key])[:180] if key in kw else None
            body_nodes=list(ast.walk(function)) if isinstance(function,(ast.FunctionDef,ast.AsyncFunctionDef)) else []
            image=any(isinstance(x,ast.Constant) and x.value=='image_url' for x in body_nodes)
            calls.append({'path':name,'line':n.lineno,'function':getattr(function,'name','module'),
                'call':ast.unparse(n.func),'model_expression':expr,'binding_hint_not_runtime_proof':resolved,
                'gpt4o_hint':bool(resolved and 'gpt-4o' in resolved),'sdk_constructors_in_module':sdk,
                'input_shape':type(kw['messages']).__name__ if 'messages' in kw else 'DYNAMIC_OR_OTHER',
                'image_url_in_function':image,'images_if_dynamic':'NOT_INFERRED',
                'response_format':value('response_format'),'max_tokens':value('max_tokens') or value('max_completion_tokens'),
                'timeout':value('timeout'),'timeout_if_absent':'VERIFY_SHARED_GUARD_PATH_default_60s_SDK_is_not_a_qualification',
                'exception_types_in_function':handlers,'fallback':'REQUIRES_READING_ENCLOSING_FUNCTION; not inferred as safe retry',
                'runtime_calls':'NOT_RUN'})
        if used:sources.append(source)
    return {'schema':1,'scope':'Tracked/unignored Python application source; excludes tests/scripts/docs. No imports, environment dump or runtime calls.',
            'source_files':sources,'model_argument_call_sites':calls,'literal_references':refs,'parse_errors':failures,
            'limits':['dynamic model aliases/imports/**kwargs are not a complete runtime call graph','a model argument may be a local wrapper, not a provider call','sdk/image/exception metadata are static hints, not endpoint authorization or successful behavior']}

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--output',required=True);args=ap.parse_args();data=inventory()
    Path(args.output).write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'files':len(data['source_files']),'model_argument_sites':len(data['model_argument_call_sites']),'gpt4o_hint_sites':sum(x['gpt4o_hint'] for x in data['model_argument_call_sites']),'literal_references':len(data['literal_references']),'parse_errors':len(data['parse_errors'])}))
    if data['parse_errors']:raise SystemExit(1)
