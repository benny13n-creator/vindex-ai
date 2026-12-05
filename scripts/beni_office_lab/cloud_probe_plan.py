"""Prepare one frozen synthetic probe and cost bound; never calls a provider."""
import ast
import hashlib
import json
from pathlib import Path
from shared.office_destination import OPENAI_DESTINATION,MODEL,MAX_INPUT_BYTES,MAX_OUTPUT_TOKENS,cloud_request

CORPUS='SINTETIČKI TEST — NIJE KLIJENTSKI SPIS\nInterni broj: P 1234/2026.\nRok nije potvrđen. Dokument nije poslat.\nSud, sudija, stranke i pravni osnov nisu navedeni.\n'


def plan():
    root=Path(__file__).resolve().parents[2];requests=[]
    for filename,cap in [('intake_classify.py',100),('intake_extract.py',400)]:
        tree=ast.parse((root/'shared'/filename).read_text(encoding='utf-8'))
        system=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='_LLM_SYSTEM' for t in n.targets))
        args={'model':MODEL,'messages':[{'role':'system','content':system},{'role':'user','content':CORPUS}],'max_tokens':cap}
        size=cloud_request(args)
        requests.append({'phase':filename,'message_utf8_bytes':size,'input_token_conservative_bound':size+512,'output_token_cap':cap,
            'messages_sha256':hashlib.sha256(json.dumps(args['messages'],ensure_ascii=False,separators=(',',':')).encode()).hexdigest()})
    # UTF-8 byte count is a conservative token bound, with additional fixed
    # framing margin. It is not an invoice or exact tokenization measurement.
    estimated=sum(r['input_token_conservative_bound']*.15/1_000_000+r['output_token_cap']*.60/1_000_000 for r in requests)
    hard=5*((MAX_INPUT_BYTES+512)*.15+MAX_OUTPUT_TOKENS*.60)/1_000_000
    return {'outcome':'PREPARED_NOT_RUN','endpoint':OPENAI_DESTINATION,'model':MODEL,'corpus_characters':len(CORPUS),
        'corpus_bytes':len(CORPUS.encode()),'corpus_sha256':hashlib.sha256(CORPUS.encode()).hexdigest(),'requests':requests,
        'first_probe_requests':2,'persistent_job_attempt_ceiling':5,'automatic_unknown_retry':False,
        'first_probe_upper_usd_before_tax':round(estimated,8),'whole_job_upper_usd_before_tax':round(hard,8),
        'proposed_cap_usd_including_tax':.02,'approved_budget':False,'account_quota':'UNKNOWN',
        'price_snapshot':'2026-12-05: 0.15 USD input / 0.60 USD output per million tokens; account price must be confirmed',
        'model_shutdown_date':'2027-01-14 per official deprecations; account availability NOT_VERIFIED',
        'client_documents':False,'provider_calls':0}


if __name__=='__main__':print(json.dumps(plan(),ensure_ascii=True))
