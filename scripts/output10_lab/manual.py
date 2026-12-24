"""Serve the existing V2 fixture on loopback; explicit synthetic transport doubles.

No installation, real Auth, provider, database or production configuration.
Input files must be artifacts from a successful owned #10 local gate.
"""
import argparse,hashlib,json,os,subprocess,sys
from pathlib import Path
from email import policy
from email.parser import BytesParser
from urllib.request import urlopen
from zipfile import ZipFile
from scripts.output10_lab.source import ROOT,fingerprint

def inputs(folder,invoice):
    folder=Path(folder).resolve();invoice=Path(invoice).resolve()
    def require(ok):
        if not ok:raise ValueError('OUTPUT10_QUALIFIED_ARTIFACT_REQUIRED')
    require(folder.is_dir() and invoice.is_file() and not invoice.is_symlink())
    state=json.loads(invoice.read_text(encoding='utf-8'))
    gate=json.loads((folder/'manifest.json').read_text(encoding='utf-8'))
    require(state.get('status')=='PASS_LOCAL_PG_SCOPED' and gate.get('status')=='PASS_LOCAL')
    require(state.get('source_unchanged_during_run') and gate.get('source_unchanged'))
    require(state.get('cleanup',{}).get('api_stopped') and state['cleanup']['postgres'].get('removed'))
    word=folder/'word-rev2.docx';eml=folder/'unsent-rev2.eml';archive=folder/'case-a.zip'
    require(all(p.is_file() and not p.is_symlink() for p in (word,eml,archive)))
    parts=list(BytesParser(policy=policy.default).parsebytes(eml.read_bytes()).iter_attachments())
    require(len(parts)==1 and parts[0].get_payload(decode=True)==word.read_bytes())
    with ZipFile(archive) as z:
        scope=json.loads(z.read('manifest.json'))
        require(scope.get('complete') is True and scope.get('scope')=='complete_authorized_case_v2')
    # The native evidence used by this UI must describe unchanged financial SQL
    # and handlers. It does not turn the HTTP fixture into a real service proof.
    for name in ('migrations/174_matter_invoice_atomic.sql','routers/billing.py','routers/billing_reports.py','shared/matter_invoice.py'):
        require(hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==state['source']['working_files'][name])
    return word,eml,archive,invoice

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--artifacts',required=True);parser.add_argument('--invoice-manifest',required=True)
    parser.add_argument('--smoke',action='store_true');args=parser.parse_args()
    word,eml,archive,invoice=inputs(args.artifacts,args.invoice_manifest)
    if (ROOT/'.env').exists():raise ValueError('OUTPUT10_PRIVATE_ENV_REFUSED')
    names=('PATH','SYSTEMROOT','WINDIR','COMSPEC','PATHEXT','USERPROFILE','APPDATA','LOCALAPPDATA')
    env={k:os.environ[k] for k in names if k in os.environ}
    env.update(OUTPUT10_WORD_FILE=str(word),OUTPUT10_EML_FILE=str(eml),OUTPUT10_ARCHIVE_FILE=str(archive),
      OUTPUT10_INVOICE_MANIFEST=str(invoice),OUTPUT10_TEST_DRAFT='1',OUTPUT10_COMPLETE_ARCHIVE='1')
    source=fingerprint()
    child=subprocess.Popen(['node','frontend-v2-ng/tests/fixtures/output10-server.mjs'],cwd=ROOT,env=env,
      stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    try:
        info=json.loads(child.stdout.readline());base='http://127.0.0.1:'+str(info['port'])
        with urlopen(base+'/api/output10-test/enter',timeout=10) as r:
            assert r.status==200 and b'id="enter"' in r.read()
        print(base+'/api/output10-test/enter',flush=True)
        print('LOCAL SYNTHETIC DOUBLES ONLY. Stop: Ctrl+C. Restart resets this fixture only.',flush=True)
        if args.smoke:
            with urlopen(base+'/api/output10-test/observation',timeout=10) as r:
                state=json.load(r)
            assert state['invoices']==[] and state['testCreates']==state['sends']==0 and state['drafts_unchanged']
            assert fingerprint()==source
            print('PASS_LOCAL_FIXTURE_START; not real Auth/DB/service acceptance',flush=True)
            return 0
        return child.wait()
    except KeyboardInterrupt:return 0
    finally:
        child.terminate()
        try:child.communicate(timeout=10)
        except subprocess.TimeoutExpired:child.kill();child.communicate(timeout=5)

if __name__=='__main__':raise SystemExit(main())
