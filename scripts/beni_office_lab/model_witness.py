"""External local OpenAI-protocol test double; records actual received bodies.

No internet, providers, legal-quality assertion or public body/log output.
"""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json
from threading import Thread,Lock,Event


@contextmanager
def model_witness():
    received=[];lock=Lock();settings={'mode':'normal','accepted':Event(),'release':Event()}
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_POST(self):
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<=65536:self.send_error(413);return
            raw=self.rfile.read(size);value=json.loads(raw)
            with lock:received.append({'path':self.path,'body':value,'bytes':len(raw)})
            if self.path!='/v1/chat/completions':self.send_error(400);return
            if settings['mode']=='lost':
                settings['accepted'].set();self.close_connection=True
                import socket
                self.connection.shutdown(socket.SHUT_RDWR);return
            if settings['mode']=='blocked':
                settings['accepted'].set()
                if not settings['release'].wait(timeout=30):self.close_connection=True;return
            if settings['mode']=='redirect':
                self.send_response(302);self.send_header('Location',settings['redirect_target']);self.send_header('Content-Length','0');self.end_headers();return
            if settings['mode']=='rejected':
                data=json.dumps({'error':{'message':'LEAK_SENTINEL_PRIVATE_MODEL_OUTPUT','type':'rate_limit_error','code':'rate_limit'}}).encode()
                self.send_response(429);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data);return
            if settings['mode']=='unavailable':
                self.send_response(503);self.send_header('Content-Length','0');self.end_headers();return
            system=value['messages'][0]['content']
            if settings['mode']=='invalid':content={'document_type':'LEAK_SENTINEL_PRIVATE_MODEL_OUTPUT','confidence':.5}
            elif 'document_type' in system:content={'document_type':'other','confidence':.5}
            else:content={k:{'value':None,'confidence':0} for k in ('judge','plaintiff','defendant','court','law_cited')}
            data=json.dumps({'id':'synthetic-local-response','object':'chat.completion','created':1,'model':'synthetic-local-double',
                'choices':[{'index':0,'message':{'role':'assistant','content':json.dumps(content)},'finish_reason':'stop'}],
                'usage':{'prompt_tokens':1,'completion_tokens':1,'total_tokens':2}}).encode()
            try:
                self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
            except (BrokenPipeError,ConnectionResetError):pass
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);thread=Thread(target=server.serve_forever,daemon=True);thread.start()
    try:yield 'http://127.0.0.1:'+str(server.server_port)+'/v1',received,settings
    finally:server.shutdown();server.server_close();thread.join(timeout=5)
