"""Static missing-route RED on exact baseline; ASGI behavior has separate tests."""
import ast,os,subprocess
from pathlib import Path

def test_two_explicit_test_draft_routes_exist():
    ref=os.environ.get('OUTPUT10_BASELINE_REF')
    raw=subprocess.check_output(['git','show',ref+':routers/drafting.py']) if ref else Path('routers/drafting.py').read_bytes()
    tree=ast.parse(raw.decode('utf-8-sig'));found=set()
    for node in ast.walk(tree):
        if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)):
            for d in node.decorator_list:
                if isinstance(d,ast.Call) and isinstance(d.func,ast.Attribute) and d.args and isinstance(d.args[0],ast.Constant):
                    if str(d.args[0].value).endswith('/test-nacrt'):found.add(d.func.attr)
    assert found=={'get','post'},'MISSING_CREATE_READ_TEST_DRAFT_ROUTES'
