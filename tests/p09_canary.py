"""Synthetic loopback HTTP transport for existing SDKs. Not OpenAI/Pinecone/pgvector evidence."""
import json,threading
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit,parse_qs

class Canary:
 def __init__(self):
  self.hits=[];self.vectors={};self.callback=None;self.error=False
  owner=self
  class Handler(BaseHTTPRequestHandler):
   def log_message(self,*a):pass
   def do_GET(self):self.handle_json('GET')
   def do_POST(self):self.handle_json('POST')
   def handle_json(self,method):
    path=urlsplit(self.path).path
    body=json.loads(self.rfile.read(int(self.headers.get('Content-Length','0'))) or b'{}') if method=='POST' else {k:v if k=='ids' else v[0] for k,v in parse_qs(urlsplit(self.path).query).items()}
    owner.hits.append({'method':method,'path':path,'body':body})
    if owner.callback:owner.callback(path,body)
    if owner.error:return self.reply({'error':{'message':'SYNTHETIC_PRIVATE_ERROR_MARKER','type':'invalid_request_error'}},400)
    if path.endswith('/chat/completions'):
     messages=body.get('messages',[]);system='\n'.join(m.get('content','') for m in messages if m['role']=='system');message=next((m.get('content','') for m in messages if m['role']=='user'),'')
     text='SYNTHETIC accepted. Delivery and final deadline are not established.'
     if 'vindex.expert_review' in system:
      from tests.test_sprint08_office_profile import NEW_REPORT,NEW_EVIDENCE
      data=json.loads(message.split('\nDOSTAVLJENI PODACI:\n')[0]);main=data['nalaz_id'];other=next(x['dokument_id'] for x in data['izvori'] if x['dokument_id']!=main)
      text=json.dumps({'tvrdnje':[{'dokument_id':main,'citat':NEW_REPORT},{'dokument_id':other,'citat':NEW_EVIDENCE}],'pitanja':['Koja dokumentovana metoda objašnjava razliku?'],'ogranicenja':['Sintetički transport; stručni/pravni kvalitet nije proveren.'],'primedbe':[]})
     elif 'vindex.court_notice' in system:
      from tests.test_sprint08_office_profile import NEW_COURT
      data=json.loads(message.split('\nDOSTAVLJENI PODACI:\n')[0]);text=json.dumps({'klasa':'poziv_nalog','cinjenice':[{'vrsta':k,'dokument_id':data['sudski_dokument_id'],'citat':v,'atribucija':'tekst_dokumenta'} for k,v in NEW_COURT]})
     elif 'document_type' in system:text=json.dumps({'document_type':'other','confidence':0.5})
     elif all(k in system for k in ['judge','plaintiff','defendant']):text=json.dumps({k:{'value':None,'confidence':0} for k in ['judge','plaintiff','defendant','court','law_cited']})
     elif body.get('response_format',{}).get('type')=='json_object':text='{}'
     return self.reply({'id':'synthetic-p09','object':'chat.completion','created':1,'model':body.get('model','synthetic'),'choices':[{'index':0,'message':{'role':'assistant','content':text},'finish_reason':'stop'}],'usage':{'prompt_tokens':1,'completion_tokens':1,'total_tokens':2}})
    if path.endswith('/embeddings'):
     inp=body.get('input');n=len(inp) if isinstance(inp,list) and (not inp or isinstance(inp[0],(list,str))) else 1
     return self.reply({'object':'list','model':body.get('model'),'data':[{'object':'embedding','index':i,'embedding':[1.0]+[0.0]*3071} for i in range(n)],'usage':{'prompt_tokens':1,'total_tokens':1}})
    ns=body.get('namespace','')
    if path=='/vectors/upsert':
     for v in body['vectors']:owner.vectors[(ns,v['id'])]=v
     return self.reply({'upsertedCount':len(body['vectors'])})
    if path=='/query':
     matches=[]
     for (scope,vid),v in owner.vectors.items():
      if scope!=ns or not matches_filter(v.get('metadata',{}),body.get('filter',{})):continue
      matches.append({'id':vid,'score':0.9,'metadata':v.get('metadata',{}),'values':[]})
     return self.reply({'matches':matches[:body.get('topK',body.get('top_k',10))],'namespace':ns})
    if path=='/vectors/fetch':return self.reply({'vectors':{vid:owner.vectors[(ns,vid)] for vid in body.get('ids',[]) if (ns,vid) in owner.vectors},'namespace':ns})
    if path=='/vectors/delete':
     for key in list(owner.vectors):
      if key[0]==ns and (body.get('deleteAll') or key[1] in body.get('ids',[]) or (body.get('filter') and matches_filter(owner.vectors[key].get('metadata',{}),body['filter']))):owner.vectors.pop(key)
     return self.reply({})
    if path=='/describe_index_stats':return self.reply({'namespaces':{},'dimension':3072,'totalVectorCount':len(owner.vectors)})
    self.reply({'error':'UNIMPLEMENTED_SYNTHETIC_PROTOCOL_PATH'},400)
   def reply(self,data,status=200):
    raw=json.dumps(data).encode();self.send_response(status);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
  self.server=ThreadingHTTPServer(('127.0.0.1',0),Handler);self.base='http://127.0.0.1:'+str(self.server.server_port);self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
 def close(self):self.server.shutdown();self.server.server_close();self.thread.join(timeout=3)

def matches_filter(meta,filters):
 for key,value in filters.items():
  actual=meta.get(key)
  if isinstance(value,dict):
   if set(value)=={'$in'}:
    if actual not in value['$in']:return False
   elif set(value)=={'$eq'}:
    if actual!=value['$eq']:return False
   else:raise AssertionError('Unsupported canary filter: cannot silently ignore scope')
  elif actual!=value:return False
 return True
