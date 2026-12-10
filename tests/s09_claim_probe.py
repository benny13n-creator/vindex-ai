"""Private bounded PostgreSQL claim probe; never a production worker."""
import json,os,sys
import psycopg

config=json.load(open(sys.argv[1],encoding='utf-8'))
assert config['host']=='127.0.0.1'
with psycopg.connect(**config) as c:
    assert c.execute('SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user').fetchone()==(False,False)
    c.commit()
    print(json.dumps({'ready':True,'pid':os.getpid()}),flush=True)
    for line in sys.stdin:
        command=json.loads(line)
        if command=={'action':'claim'}:
            row=c.execute("SELECT id::text FROM public.claim_intake_job('received','preprocessing')").fetchone()
            # Keep this own transaction open until BOTH processes report.
            print(json.dumps({'id':row[0] if row else None,'pid':os.getpid()}),flush=True)
        elif command=={'action':'commit'}:
            c.commit();print('{"committed":true}',flush=True)
        elif command=={'action':'exit'}:break
        else:raise ValueError('S09_PROBE_INVALID_COMMAND')
