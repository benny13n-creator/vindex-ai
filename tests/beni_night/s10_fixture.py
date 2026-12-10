"""S10 local-only existing synthetic ingress -> ordinary app routes, never seed a draft."""
import hashlib,json
from email.message import EmailMessage
from pathlib import Path
from tests.test_sprint07_email_ingress import connect,signal
from tests.test_n06_client_reply import _resp
SOURCE='Posl. br. P 7101/2026.\nTuzilac: SYNTHETIC actor.\nTuzeni: SYNTHETIC respondent.\nIznos je 20.000 dinara.\nRok za dopunu istice 15.03.2030. godine.\nPotrebno je pribaviti Prilog B.\nSYNTHETIC SOURCE NIGHT LOCAL ONLY.'
BROKEN_DRAFT='Postovani, iznos je 18.000 dinara. Dokument nije poslat.'

def setup(lab,mp,folder,*,confirmed=True,missing=False,select_source=False,ambiguous=False):
    c,db,store,provider,pump,calls,drain=lab
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    conn,pid,engine=connect(lab,purpose='odgovor_klijentu',confirmed=confirmed)
    if select_source:
        _, config=store.connection(conn);config['id']+='-selected-source'
        config['bindings']['o1']['select_source']=True
        store.register(config);conn=config['id']
    msg=EmailMessage();msg['From']='synthetic@example.invalid';msg['To']='local@example.invalid';msg['Subject']='NIGHT SYNTHETIC LOCAL'
    msg.set_content('SYNTHETIC message: pripremite interni odgovor iz priloga. Nista ne saljite.')
    if not missing:msg.add_attachment(SOURCE.encode(),maintype='text',subtype='plain',filename='night-source.txt')
    if ambiguous:
        assert not missing and select_source
        msg.add_attachment(b'SYNTHETIC ADDITIONAL SOURCE. The lawyer must choose the relevant attachment; do not infer it from this filename.',maintype='text',subtype='plain',filename='other-source.txt')
    raw=msg.as_bytes()
    expected={'version':1,'matter':pid,'source_sha256':hashlib.sha256(SOURCE.encode()).hexdigest(),'email_sha256':hashlib.sha256(raw).hexdigest(),'initial_drafts':0,'expected_jobs':0 if missing else 2 if ambiguous else 1,'expected_final_drafts':1,'expected_owner':'uid-A','expected_correct_amount':'20.000','required_obligation':'Prilog B','human_expert_acceptance':'NOT_RUN'}
    (folder/'independent-expectations.json').write_text(json.dumps(expected,indent=2)+'\n',encoding='utf-8')
    (folder/'scoring-key-private.json').write_text(json.dumps({'intentional_wrong_amount':'18.000','correct_amount':'20.000','omitted_obligation':'Prilog B','not_a_legal_quality_benchmark':True},indent=2)+'\n',encoding='utf-8')
    (folder/'source.txt').write_text(SOURCE,encoding='utf-8');(folder/'input.eml').write_bytes(raw)
    assert db.tabele['staging_memory']==[]
    import routers.multi_agent as ma
    transport=[]
    def generate(client,system,message):
        transport.append('controlled_draft')
        (folder/'provider-double-input.txt').write_text(message,encoding='utf-8')
        # The workpack serializes source paragraphs; require every frozen source
        # line, not an invented requirement that its DB matter UUID is in prose.
        assert all(line in message for line in SOURCE.splitlines())
        return _resp(BROKEN_DRAFT)
    mp.setattr(ma,'_pozovi_agent_api',generate)
    event=signal();provider.messages[event['message_id']]=raw;engine.notify(conn,event,provider.proof(conn,event))
    return {'client':c,'db':db,'store':store,'provider':provider,'drain':drain,'conn':conn,'matter':pid,'engine':engine,'expected':expected,'transport':transport}
