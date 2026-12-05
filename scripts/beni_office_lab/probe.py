"""S02-02 measurement probe only. It does not implement the protected worker."""
import ipaddress
import json
import socket
import sys
from urllib.request import Request,urlopen
import psycopg


def main(path):
    with open(path,encoding='utf-8') as f: config=json.load(f)
    original=socket.socket.connect
    def local_only(sock,address):
        if not ipaddress.ip_address(address[0]).is_loopback: raise RuntimeError('NONLOCAL_EGRESS_DENIED')
        return original(sock,address)
    socket.socket.connect=local_only
    print(json.dumps({'ready':True}),flush=True)
    for line in sys.stdin:
        command=json.loads(line)
        if command=={'action':'idle'}:
            print('{"ok":true}',flush=True);continue
        if command!={'action':'measure'}: raise ValueError('Unknown measurement action')
        headers={'Authorization':'Bearer '+config['token']}
        with urlopen(Request(config['base']+'/objects/'+config['object_id'],headers=headers),timeout=5) as r: raw=r.read()
        with urlopen(Request(config['base']+'/processor',data=raw,headers=headers),timeout=5) as r: assert r.status==200
        with psycopg.connect(**config['database']) as conn:
            result=conn.execute("UPDATE public.intake_jobs SET status='preprocessing',attempts=attempts+1,claimed_at=now() WHERE id=%s RETURNING id",(config['job_id'],)).fetchall()
            assert len(result)==1
        print(json.dumps({'ok':True,'bytes':len(raw)}),flush=True)


if __name__=='__main__':
    try:main(sys.argv[1])
    except Exception as exc:
        print(json.dumps({'error':type(exc).__name__}),flush=True);sys.exit(1)
