"""The billing-only proxy must not borrow a sibling Word artifact."""
import json,os,subprocess
from pathlib import Path

def test_native_billing_proxy_boots_without_word_and_refuses_word(tmp_path):
    script=r"""
import {spawn} from 'node:child_process';
const child=spawn('node',['frontend-v2-ng/tests/fixtures/output10-server.mjs','--output10-owned-run='+'a'.repeat(32)],{env:process.env});
const timer=setTimeout(()=>{child.kill();process.exitCode=2},10000);
try{
 const line=await new Promise((resolve,reject)=>{
  let text='';child.stdout.on('data',b=>{text+=b;if(text.includes('\n'))resolve(text.split('\n')[0])});
  child.once('exit',code=>reject(new Error('proxy exit '+code)));
 });
 const port=JSON.parse(line).port;
 if(!Number.isInteger(port)||port<1||port>65535)throw new Error('bad owned port');
 const response=await fetch('http://127.0.0.1:'+port+'/api/predmeti/00000000-0010-4000-8000-000000000101/nacrti/00000000-0010-4000-8000-000000000201/izvoz',
  {headers:{Authorization:'Bearer SYNTHETIC-OUTPUT10-X'}});
 if(response.status!==503)throw new Error('Word unexpectedly exposed');
 console.log(JSON.stringify({boot:true,word_status:response.status}));
}finally{clearTimeout(timer);child.kill();}
"""
    env=dict(os.environ);env.update(OUTPUT10_NATIVE_BILLING_BASE='http://127.0.0.1:1',OUTPUT10_WORD_FILE=str(tmp_path/'missing.docx'))
    root=Path(__file__).resolve().parents[1]
    result=subprocess.run(['node','--input-type=module','-e',script],cwd=root,env=env,capture_output=True,text=True,timeout=15)
    assert result.returncode==0,result.stderr
    assert json.loads(result.stdout)=={'boot':True,'word_status':503}

