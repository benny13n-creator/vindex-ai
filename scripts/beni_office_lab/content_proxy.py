"""Independent witness forwarding to REAL lab services; never canned data."""
from collections import Counter
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from threading import Thread,Lock
import httpx
from scripts.beni_office_lab.isolation_observer import content_observation


@contextmanager
def witness(target='http://api-gw:8000',drop_attempt_settle=False,claim_barrier=None,credential_override=None,foreign_markers=(),response_gate=None):
    counts=Counter();lock=Lock()
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def forward(self):
            if self.path!='/auth/v1/user' and not self.path.startswith(('/rest/v1/','/storage/v1/object/intake-dokumenti/')):
                self.send_error(403);return
            size=int(self.headers.get('Content-Length','0'))
            if size>65536:self.send_error(413);return
            body=self.rfile.read(size) if size else None
            headers={k:v for k,v in self.headers.items() if k.lower() not in ('host','content-length','connection','accept-encoding')}
            if response_gate and response_gate.get('claim_barrier') and self.path == '/rest/v1/rpc/beni_office_queue':
                import json
                if json.loads(body or b'{}').get('action') == 'claim':
                    response_gate['claim_barrier'].wait(timeout=30)
            if claim_barrier is not None and self.path == '/rest/v1/rpc/beni_office_queue':
                import json
                if json.loads(body or b'{}').get('action') == 'claim':
                    claim_barrier['calls'] += 1
                    claim_barrier['entered'].set()
                    if not claim_barrier['release'].wait(45):self.send_error(504);return
            if credential_override and credential_override.get('active'):
                headers={k:v for k,v in headers.items() if k.lower()!='authorization'}
                headers['Authorization']='Bearer '+credential_override['token']
            if response_gate and response_gate.get('before'):
                import json
                request=json.loads(body or b'{}')
                if self.path == response_gate.get('path') and request.get('action') == response_gate.get('action') and request.get('a',{}).get('source_id') == response_gate.get('source_id'):
                    # The observer can prove this request was NOT forwarded.
                    # The application still must read back before retrying.
                    with lock:response_gate['dropped']=response_gate.get('dropped',0)+1
                    import socket
                    self.close_connection=True;self.connection.shutdown(socket.SHUT_RDWR);return
            r=httpx.request(self.command,target+self.path,headers=headers,content=body,timeout=15)
            # S03 test transport barrier: upstream has returned after a real
            # committed RPC. Independent DB reads run before this response is
            # released/dropped. No production/application implementation hook.
            if response_gate and not response_gate.get('before') and r.status_code == 200:
                import json
                request=json.loads(body or b'{}')
                if self.path == response_gate.get('path') and request.get('action') == response_gate.get('action') and request.get('a',{}).get('source_id') == response_gate.get('source_id'):
                    response_gate['entered'].set()
                    if not response_gate['release'].wait(40):self.close_connection=True;return
                    if response_gate.get('drop'):
                        import socket
                        self.close_connection=True;self.connection.shutdown(socket.SHUT_RDWR);return
            if credential_override and credential_override.get('active'):
                credential_override.setdefault('observed_status',[]).append(r.status_code)
            if self.path.startswith('/rest/v1/rpc/beni_office_attempt') and r.status_code==200:
                import json
                request=json.loads(body)
                with lock:
                    if request['action']=='status':counts['attempt_status_reads']+=1
                    drop=drop_attempt_settle and counts['lost_settle_responses']==0 and request['action']=='settle' and request['a'].get('outcome')=='KNOWN'
                    if drop:counts['lost_settle_responses']+=1
                if drop:
                    import socket
                    self.close_connection=True;self.connection.shutdown(socket.SHUT_RDWR);return
            if foreign_markers:
                observed=content_observation(r.content,foreign_markers)
                with lock:
                    for key,value in observed.items():counts[key]+=value
            if r.status_code==200:
                with lock:
                    if self.path.startswith('/storage/v1/object/'):
                        counts['object_reads']+=1;counts['content_bytes']+=len(r.content)
                    elif self.path.startswith('/rest/v1/rpc/beni_office_operation'):
                        value=r.json()
                        if isinstance(value,dict) and value.get('original_filename'):
                            counts['filename_reads']+=1;counts['filename_bytes']+=len(value['original_filename'].encode())
            self.send_response(r.status_code)
            self.send_header('Content-Type',r.headers.get('content-type','application/octet-stream'))
            self.send_header('Content-Length',str(len(r.content)));self.end_headers();self.wfile.write(r.content)
        do_POST=forward
        do_GET=forward
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    thread=Thread(target=server.serve_forever,daemon=True);thread.start()
    def snapshot():
        with lock:return {key:counts[key] for key in ('object_reads','content_bytes','filename_reads','filename_bytes','attempt_status_reads','lost_settle_responses',* (('response_bytes','foreign_marker_hits','foreign_content_bytes') if foreign_markers else ()))}
    stopped=False
    def stop():
        nonlocal stopped
        if not stopped:
            stopped=True;server.shutdown();server.server_close();thread.join(timeout=5)
    def resume():
        nonlocal stopped,server,thread
        if stopped:
            port=server.server_port
            server=ThreadingHTTPServer(('127.0.0.1',port),Handler)
            thread=Thread(target=server.serve_forever,daemon=True);thread.start();stopped=False
    stop.resume=resume
    try:yield 'http://127.0.0.1:'+str(server.server_port),snapshot,stop
    finally:stop()
