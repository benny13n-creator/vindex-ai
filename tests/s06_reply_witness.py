"""Local transport double. Ledger stores counters/hash/booleans, never text."""
import hashlib,json
from http.server import HTTPServer,BaseHTTPRequestHandler
from pathlib import Path

def run(pipe,path):
    ledger=Path(path);ledger.write_text(json.dumps({'calls':0,'registered_origin':False}),encoding='utf-8')
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_POST(self):
            length=int(self.headers['Content-Length']);assert 0<length<=100000
            raw=self.rfile.read(length);data=json.loads(raw)
            previous=json.loads(ledger.read_text(encoding='utf-8'))
            previous.update(calls=previous['calls']+1,prompt_sha256=hashlib.sha256(raw).hexdigest(),
                registered_origin=previous['registered_origin'] or 'REGISTROVANA' in data['messages'][1]['content'])
            ledger.write_text(json.dumps(previous),encoding='utf-8')
            content=(json.dumps({'edits':[{'old':'18.000','new':'20.000'}]}) if '"edits"' in data['messages'][0]['content']
                else 'Poštovani, primili smo dokument. Iznos je 18.000 dinara. Dokument nije poslat.')
            if 'document_type' in data['messages'][0]['content']:
                content=json.dumps({'document_type':'other','confidence':.99})
            elif '"judge"' in data['messages'][0]['content']:
                values={'judge':'Ana Ilić','plaintiff':'Marko Petrović','defendant':'Test DOO','court':'Osnovni sud u Beogradu','law_cited':'Zakon o parničnom postupku'}
                assert all(x in data['messages'][1]['content'] for x in values.values())
                content=json.dumps({k:{'value':v,'confidence':.99} for k,v in values.items()})
            reply={'id':'synthetic','object':'chat.completion','created':1,'model':'gpt-4o-mini',
                'choices':[{'index':0,'finish_reason':'stop','message':{'role':'assistant','content':content}}],
                'usage':{'prompt_tokens':10,'completion_tokens':10,'total_tokens':20}}
            wire=json.dumps(reply).encode();self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(wire)));self.end_headers();self.wfile.write(wire)
    server=HTTPServer(('127.0.0.1',0),Handler)
    pipe.send(server.server_address[1]);pipe.close();server.serve_forever()
