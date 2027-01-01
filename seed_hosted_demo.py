"""One-shot seed of a NEW, explicitly marked synthetic PostgreSQL demo database.
Runs the repo's deterministic fictional data generator in an isolated temp folder.
Never accepts a user database path or writes to production."""
import os,re,sqlite3,subprocess,sys,tempfile
from pathlib import Path
import postgres_store
if postgres_store.deployment_mode()!='demo':
    raise SystemExit('Refusing: VISITRELAY_MODE must be demo, with a separate demo DB.')
ROOT=Path(__file__).resolve().parent
TABLES=('businesses','customers','attendance','appointments','business_logos','outbox','chats','consent_events')
IDENTITY_TABLES=('businesses','customers','appointments','outbox','chats','consent_events')
EMAILS={f'{n}@visitrelay.invalid' for n in ('demo','cafe','salon','yoga','coaching','spa','pet','restaurant','clinic')}
postgres_store.migrate()
with postgres_store.connect() as c:
    if any(c.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0] for table in TABLES):
        raise SystemExit('Demo DB is not empty; refusing to overwrite existing records.')
with tempfile.TemporaryDirectory(prefix='visitrelay-fictional-') as tmp:
    folder=Path(tmp)/'VisitRelay-Demo'
    env={k:v for k,v in os.environ.items() if not k.startswith('WHATSAPP_') and k not in ('DATABASE_URL','LOCALENGAGE_DB')}
    env['WHATSAPP_ENABLE']='0'
    subprocess.run([sys.executable,'-B',str(ROOT/'demo/make_demo.py'),'--destination',str(folder)],env=env,check=True,stdout=subprocess.DEVNULL)
    with sqlite3.connect(str(folder/'data'/'visit-relay-demo.sqlite3')) as src:
        assert {x[0] for x in src.execute('SELECT email FROM businesses')}==EMAILS
        assert all(re.fullmatch(r'\+1(?:202|212|312|415)55501\d\d',x[0]) for x in src.execute('SELECT phone FROM customers'))
        assert not src.execute("SELECT COUNT(*) FROM outbox WHERE state IN ('sent','sending')").fetchone()[0]
        with postgres_store.connect() as target:
            # Recheck emptiness under the same cross-instance transaction lock.
            if any(target.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0] for table in TABLES):
                raise RuntimeError('Demo DB changed during seed preparation. Refusing.')
            for table in TABLES:
                cols=[r[1] for r in src.execute(f'PRAGMA table_info({table})')]
                if not all(re.fullmatch(r'[a-z_]+',col) for col in cols): raise RuntimeError('Unexpected synthetic schema')
                sql=f'INSERT INTO {table} ({",".join(cols)}) VALUES ({",".join(["%s"]*len(cols))})'
                target.conn.cursor().executemany(sql,src.execute(f'SELECT {",".join(cols)} FROM {table}').fetchall())
            for table in IDENTITY_TABLES:
                # Explicit imported IDs require identity sequence advancement.
                target.conn.execute(f"SELECT setval(pg_get_serial_sequence('{table}','id'),COALESCE(MAX(id),1),MAX(id) IS NOT NULL) FROM {table}")
            totals={table:target.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0] for table in TABLES}
            if totals['businesses']!=9 or totals['customers']!=340: raise RuntimeError('Unexpected synthetic counts')
print('Seeded synthetic demo only:',totals)
