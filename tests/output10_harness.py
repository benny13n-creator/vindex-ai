"""#10 route probes: real ASGI, explicitly synthetic Auth/DB/Storage doubles."""
import base64,copy,hashlib,json,os,uuid
from pathlib import Path
import pytest
from tests import ns005_harness as harness
ROOT=Path(__file__).parent/'fixtures/output10'
E=json.loads((ROOT/'expected.json').read_text(encoding='utf-8'))
def sha(v):return hashlib.sha256(v.encode() if isinstance(v,str) else v).hexdigest()
def digest(v):return sha(json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False))
MEMO={'naziv':'SYNTHETIC OFFICE X','adresa':'Test ulica 10','kontakt':'synthetic-office@example.invalid',
      'podnozje':'SYNTHETIC OFFICE X — samo za pregled','logo_png_b64':base64.b64encode((ROOT/'office-x.png').read_bytes()).decode()}
def selection():return {'revision':2,'text_sha256':sha(E['text_revision_2']),'memorandum_sha256':digest(MEMO)}
def path(matter=None,draft=None):return '/api/predmeti/'+(matter or E['matter_a'])+'/nacrti/'+(draft or E['draft_a'])
@pytest.fixture
def flow(monkeypatch):
    monkeypatch.setenv('VINDEX_MATTER_OUTPUTS_ENABLED','1')
    monkeypatch.setenv('VINDEX_MATTER_OUTPUTS_TEST_USER_ID',E['owner_x'])
    monkeypatch.setenv('FIELD_ENCRYPTION_KEY',base64.urlsafe_b64encode(os.urandom(32)).decode())
    monkeypatch.setattr(harness,'TOKENI',{'tok-A':E['owner_x'],'tok-B':E['owner_y'],'tok-C':E['reader_x']})
    qd={'n06_rev':2,'n06_text_sha256':sha(E['text_revision_2']),'izmenio_advokat':True,
        'n06_client_reply':{'rev':2},'revision_history':[{'rev':1,'tekst':E['text_revision_1'],'sha256':sha(E['text_revision_1'])}]}
    tables={'predmeti':[{'id':E['matter_a'],'user_id':E['owner_x'],'kancelarija_id':E['office_x'],'naziv':'SYNTHETIC A','brisanje_zapoceto':None},
          {'id':E['matter_b'],'user_id':E['owner_x'],'kancelarija_id':E['office_x'],'naziv':'SYNTHETIC B','brisanje_zapoceto':None},
          {'id':E['matter_y'],'user_id':E['owner_y'],'kancelarija_id':E['office_y'],'naziv':'SYNTHETIC Y','brisanje_zapoceto':None}],
      'kancelarije':[{'id':E['office_x'],'admin_uid':E['owner_x'],'naziv':'SYNTHETIC OFFICE X','settings':{'memorandum':copy.deepcopy(MEMO)}},
          {'id':E['office_y'],'admin_uid':E['owner_y'],'naziv':'SYNTHETIC OFFICE Y','settings':{'memorandum':{**MEMO,'naziv':'SYNTHETIC OFFICE Y'}}}],
      'staging_memory':[{'id':E['draft_a'],'user_id':E['owner_x'],'predmet_id':E['matter_a'],'kancelarija_id':E['office_x'],
          'naziv':'Dopis A','tip':'odgovor_klijentu','tekst':E['text_revision_2'],'status':'pending','quality_detail':qd},
          {'id':E['draft_b'],'user_id':E['owner_x'],'predmet_id':E['matter_b'],'naziv':'Dopis B','tip':'odgovor_klijentu',
           'tekst':E['draft_b_text'],'status':'pending','quality_detail':{'n06_rev':1,'n06_text_sha256':sha(E['draft_b_text'])}}],
      'audit_immutable':[]}
    c,b=harness.pripremi(monkeypatch,tables)
    import shared.audit_immutable as audit
    async def write(action,**kw):
        assert action in audit.AUDITABLE_ACTIONS
        row={'id':str(uuid.uuid4()),'seq':b.sledeci_audit_seq(),'action':action,**copy.deepcopy(kw)}
        b.tabele['audit_immutable'].append(row);return row['id']
    monkeypatch.setattr(audit,'log_action',write)
    yield c,b,monkeypatch
    c.close();harness.ocisti()
