"""Render-only entry point for an isolated, immutable, synthetic sales demo.

Not a production launcher. Never load an existing real database.
"""
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

ROOT=Path(__file__).resolve().parent
DB_NAME='visitrelay_demo'
EMAIL_KINDS={'demo':'gym','cafe':'cafe','salon':'salon','yoga':'yoga','coaching':'coaching','spa':'spa','pet':'pet_grooming','restaurant':'restaurant','clinic':'clinic'}
EXPECTED={name+'@visitrelay.invalid':kind for name,kind in EMAIL_KINDS.items()}
SEED_TABLES=('businesses','customers','attendance','appointments','business_logos','outbox','chats','consent_events')

def render_environment(environ):
    """Return normalized child env; never print credentials or weaken TLS."""
    env=dict(environ)
    if env.get('RENDER')!='true' or env.get('VISITRELAY_MODE')!='demo':
        raise RuntimeError('Render synthetic demo mode required.')
    if env.get('VISITRELAY_SIGNUP_ENABLED')!='0' or env.get('WHATSAPP_ENABLE')!='0':
        raise RuntimeError('Signup and outbound messaging must be disabled.')
    if env.get('VISITRELAY_TEST') or env.get('VERCEL'):
        raise RuntimeError('Test/Vercel environment is not a Render demo.')
    if env.get('IS_PULL_REQUEST')=='true':
        raise RuntimeError('Pull-request previews are disabled for the demo.')
    origin=env.get('RENDER_EXTERNAL_URL','').rstrip('/')
    url=urlsplit(origin)
    if (url.scheme!='https' or not url.hostname or not url.hostname.endswith('.onrender.com')
        or url.username or url.password or url.port is not None or url.path or url.query or url.fragment):
        raise RuntimeError('Render must supply its exact canonical HTTPS origin.')
    if env.get('VISITRELAY_ORIGIN','').rstrip('/') not in ('',origin):
        raise RuntimeError('Configured origin differs from Render.')
    env['VISITRELAY_ORIGIN']=origin
    rate,cron=env.get('VISITRELAY_RATE_SECRET',''),env.get('CRON_SECRET','')
    if len(rate)<32 or len(cron)<32 or rate==cron:
        raise RuntimeError('Independent Render-generated secrets are required.')
    dsn=urlsplit(env.get('DATABASE_URL',''))
    if dsn.scheme not in ('postgres','postgresql') or dsn.path!='/'+DB_NAME or not dsn.hostname or not dsn.username or not dsn.password or dsn.fragment:
        raise RuntimeError('A private, dedicated Render demo database URL is required.')
    params=parse_qsl(dsn.query,keep_blank_values=True)
    ssl=[value for key,value in params if key=='sslmode']
    if len(ssl)>1 or (ssl and ssl[0] not in ('require','verify-ca','verify-full')):
        raise RuntimeError('Database connection must enforce TLS.')
    # Render's internal Postgres supports TLS via self-signed certificates;
    # require is the documented TLS-only mode. Preserve stricter explicit modes.
    if not ssl: params.append(('sslmode','require'))
    env['DATABASE_URL']=urlunsplit((dsn.scheme,dsn.netloc,dsn.path,urlencode(params),''))
    port=env.get('PORT','10000')
    if not port.isascii() or not port.isdigit() or not 1<=int(port)<=65535:
        raise RuntimeError('Invalid Render PORT.')
    env['PORT']=str(int(port))
    # Render's default Gunicorn flags are not needed; argv is explicit.
    env['GUNICORN_CMD_ARGS']=''
    # Never use forwarded client headers from arbitrary sources for authorization.
    # The app deliberately uses the shared proxy bucket on non-Vercel hosts.
    env['FORWARDED_ALLOW_IPS']=''
    return env

def preflight(store):
    """Metadata only until we confirm an empty or marked dedicated demo DB."""
    with store.open_db() as conn:
        if conn.execute('SELECT current_database() AS name').fetchone()['name']!=DB_NAME:
            raise RuntimeError('Not the dedicated demo database.')
        outsiders=conn.execute("""SELECT 1 FROM pg_tables WHERE schemaname NOT IN
            ('pg_catalog','information_schema','visitrelay') AND schemaname NOT LIKE 'pg_toast%' LIMIT 1""").fetchone()
        if outsiders: raise RuntimeError('Unexpected tables outside the demo schema.')
        has_schema=conn.execute("SELECT to_regnamespace('visitrelay') IS NOT NULL AS present").fetchone()['present']
        if has_schema:
            marker=conn.execute("SELECT to_regclass('visitrelay.deployment_mode') IS NOT NULL AS present").fetchone()['present']
            if not marker: raise RuntimeError('Existing schema is not marked as a demo.')
            row=conn.execute('SELECT mode FROM visitrelay.deployment_mode WHERE id=1').fetchone()
            if not row or row['mode']!='demo':
                raise RuntimeError('Existing database is not marked as a demo.')

def valid_seed(store):
    """Return False only for wholly empty seed tables; reject any other content."""
    with store.connect() as c:
        if not any(c.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0] for table in SEED_TABLES):
            return False
        accounts={r['email']:r['kind'] for r in c.execute('SELECT email,kind FROM businesses').fetchall()}
        counts={r['email']:r['n'] for r in c.execute('SELECT b.email,COUNT(c.id) AS n FROM businesses b LEFT JOIN customers c ON c.business_id=b.id GROUP BY b.email').fetchall()}
        want={email:(100 if kind=='gym' else 30) for email,kind in EXPECTED.items()}
        if accounts!=EXPECTED or counts!=want:
            raise RuntimeError('Seed mismatch; refusing to overwrite an existing demo.')
        if any(not re.fullmatch(r'\+1(?:202|212|312|415)55501[0-9]{2}',r['phone']) for r in c.execute('SELECT phone FROM customers').fetchall()):
            raise RuntimeError('Nonfictional phone pattern detected; refusing to run.')
        if c.execute("SELECT 1 FROM outbox WHERE state IN ('sent','sending') LIMIT 1").fetchone():
            raise RuntimeError('Demo outbound state is not safe.')
        return True

def prepare_demo(store, run_seed):
    preflight(store)
    store.migrate()
    if not valid_seed(store):
        result=run_seed()
        # A concurrent first boot can seed while another instance is starting;
        # validate the entire marked demo again before allowing it to serve.
        if not valid_seed(store):
            raise RuntimeError('Synthetic seeding did not complete.')
        if result not in (0,):
            print('Existing verified synthetic demo reused after concurrent seed.',flush=True)
    print('Demo ready: 9 fictional business accounts, 340 fictional customers. Outbound disabled.',flush=True)

def gunicorn_argv(env):
    return [sys.executable,'-m','gunicorn','--bind','0.0.0.0:'+env['PORT'],
            '--workers','1','--threads','2','--timeout','60',
            '--access-logfile','-','--error-logfile','-','app:app']

def main():
    try:
        env=render_environment(os.environ)
        os.environ.update(env)
        import postgres_store
        def seed():
            # Do not surface raw provider/connection errors containing credentials.
            return subprocess.run([sys.executable,'-B',str(ROOT/'seed_hosted_demo.py')],cwd=ROOT,env=env,
                                  stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=False).returncode
        prepare_demo(postgres_store,seed)
    except Exception:
        print('Render demo startup refused. Check isolated visitrelay_demo database, TLS, generated secrets and demo-only settings. No data was overwritten.',file=sys.stderr,flush=True)
        raise SystemExit(1)
    # Exec replaces the bootstrap process, preserving normal Render shutdown signals.
    os.execvpe(sys.executable,gunicorn_argv(env),env)

if __name__=='__main__':main()
