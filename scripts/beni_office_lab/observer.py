"""External local object/processor double. No content or credential logging."""
from collections import Counter
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json
import sys
import threading


def main(path):
    with open(path,encoding='utf-8') as f: config=json.load(f)
    counters=Counter();lock=threading.Lock()
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def respond(self,status,body):
            self.send_response(status);self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
        def identity(self):
            token=self.headers.get('Authorization','').removeprefix('Bearer ')
            return next((o for o,v in config.items() if v['token']==token),None)
        def do_GET(self):
            if self.path=='/snapshot':
                with lock: body=json.dumps(dict(counters)).encode()
                return self.respond(200,body)
            office=self.identity()
            if not office or self.path!='/objects/'+config[office]['object_id']:
                return self.respond(403,b'')
            body=json.dumps(config[office]['content'],ensure_ascii=False).encode('utf-8')
            with lock:
                counters[office+'.object_reads']+=1;counters[office+'.object_bytes']+=len(body)
            self.respond(200,body)
        def do_POST(self):
            office=self.identity()
            if not office or self.path!='/processor': return self.respond(403,b'')
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<=65536: return self.respond(413,b'')
            body=self.rfile.read(size)
            expected=json.dumps(config[office]['content'],ensure_ascii=False).encode('utf-8')
            if body!=expected: return self.respond(422,b'')
            with lock:
                counters[office+'.accepted_requests']+=1;counters[office+'.accepted_bytes']+=len(body)
            self.respond(200,b'{"ok":true}')
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    print(json.dumps({'port':server.server_port}),flush=True)
    server.serve_forever()


if __name__=='__main__':main(sys.argv[1])
