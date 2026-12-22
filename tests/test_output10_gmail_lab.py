"""The admitted service LAB runs production Gmail HTTP code, never real Google."""
import json
import pytest
from tests.test_output10_gmail_transport import configured,OWNER,ADDRESS,raw_message
from shared import matter_gmail_transport as gmail
from shared.matter_gmail_drafts import binding
from scripts.output10_lab import google_http_double as lab

def test_full_http_contract_uses_existing_independent_witness_and_survives_new_app_material(configured,tmp_path):
    mp,*_=configured
    mp.setenv('R13_OUTPUT10_ACCEPTANCE','1');mp.setenv('SUPABASE_URL','http://api-gw:8000')
    (tmp_path/'output10-private.json').write_text(json.dumps({'auth':'REAL_GOTRUE','transport':'REAL_POSTGREST',
        'storage':'REAL_STORAGE','actors':[{'id':OWNER,'email':ADDRESS}]}))
    class Witness:
        def __init__(self):self.saved={};self.creates=0;self.reads=0
        def create_draft(self,raw):
            self.creates+=1;self.saved['synthetic-draft-1']=raw;return 'synthetic-draft-1'
        def read_draft(self,identity):self.reads+=1;return self.saved[identity]
    witness=Witness();mp.setattr(lab,'Adapter',lambda control:witness)
    mp.setattr(gmail,'get_client',gmail.get_client)  # restore factory after install's LAB mutation
    lab.install(tmp_path)
    first=gmail.get_client(OWNER);first.authenticate();raw=raw_message();identity=first.create_draft(raw)
    assert first.read_draft(identity)==raw and witness.creates==witness.reads==1
    old_private=first.grant.binding;old_account=binding(first)
    lab.install(tmp_path)  # same admitted actor, fresh per-API-process key/envelope
    second=gmail.get_client(OWNER);second.authenticate()
    assert second.grant.binding!=old_private and binding(second)==old_account
    assert second.read_draft(identity)==raw and witness.creates==1 and witness.reads==2

@pytest.mark.parametrize('bad',['off','target','auth','storage','actor'])
def test_lab_http_replacement_cannot_be_installed_on_unadmitted_runtime(configured,tmp_path,bad):
    mp,*_=configured
    mp.setenv('R13_OUTPUT10_ACCEPTANCE','1');mp.setenv('SUPABASE_URL','http://api-gw:8000')
    cfg={'auth':'REAL_GOTRUE','transport':'REAL_POSTGREST','storage':'REAL_STORAGE','actors':[{'id':OWNER,'email':ADDRESS}]}
    if bad=='off':mp.delenv('R13_OUTPUT10_ACCEPTANCE')
    elif bad=='target':mp.setenv('SUPABASE_URL','https://unapproved.invalid')
    elif bad=='auth':cfg['auth']='MOCK'
    elif bad=='storage':cfg['storage']='MOCK'
    else:cfg['actors'][0]['email']='not-synthetic@gmail.example'
    (tmp_path/'output10-private.json').write_text(json.dumps(cfg))
    with pytest.raises(ValueError):lab.install(tmp_path)
