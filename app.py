"""Vercel-compatible Flask WSGI entrypoint, separate from localhost HTTP server."""
import hmac
import hashlib
import io
import os
import re
import time
from urllib.parse import urlparse
from flask import Flask, Response, request
import postgres_store
import server

app=Flask(__name__,static_folder=None)
app.config['MAX_CONTENT_LENGTH']=server.MAX_LOGO_BODY

@app.after_request
def security_headers(response):
    response.headers['Cache-Control']='no-store'
    response.headers['Strict-Transport-Security']='max-age=31536000'
    response.headers['X-Content-Type-Options']='nosniff'
    response.headers['X-Frame-Options']='DENY'
    response.headers['Referrer-Policy']='no-referrer'
    return response
server.connect=postgres_store.connect
# Never use existing local single-tenant provider config in public hosting.
server.provider_ready=lambda business:False

def allowed_origin():
    origin=os.environ.get('VISITRELAY_ORIGIN','').rstrip('/')
    p=urlparse(origin)
    if p.scheme!='https' or not p.hostname or p.path or p.params or p.query or p.fragment or p.username or p.password: return None
    # Exact canonical origin is required, including when preview environments are used.
    return origin

def trusted():
    origin=allowed_origin()
    return bool(origin and request.host==urlparse(origin).netloc and
                (not request.headers.get('Origin') or request.headers['Origin']==origin))

def error(status,text):
    return Response('{"error":'+__import__('json').dumps(text)+'}',status,
                    {'Content-Type':'application/json','Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer','X-Frame-Options':'DENY'})

class HostedHandler(server.Handler):
    HOSTED=True
    def __init__(self):
        self.path=request.full_path.rstrip('?')
        self.headers=request.headers
        self.rfile=io.BytesIO(request.get_data(cache=False))
        self.wfile=io.BytesIO()
        self.response_headers=[]
        self.status=500
        # Vercel rewrites x-forwarded-for to the connecting public IP. Never
        # trust arbitrary client X-Real-IP/Forwarded headers or multiple hops.
        ip=request.headers.get('x-forwarded-for','') if os.environ.get('VERCEL') else request.remote_addr
        import ipaddress
        try: ip=str(ipaddress.ip_address(ip or ''))
        except ValueError: ip='unknown' # fail closed shared bucket
        self.client_address=(ip,0)
    def trusted(self): return trusted()
    def demo_mode(self): return postgres_store.deployment_mode()=='demo'
    def signup_enabled(self):
        return postgres_store.deployment_mode()=='production' and os.environ.get('VISITRELAY_SIGNUP_ENABLED')=='1'
    def reserve_rate(self,c,limits):
        secret=os.environ.get('VISITRELAY_RATE_SECRET','')
        if len(secret)<32: return False
        now=time.time()
        keys=[(hmac.new(secret.encode(),(scope+':'+value).encode(),hashlib.sha256).hexdigest(),limit) for scope,value,limit in limits]
        before=now-server.RATE_WINDOW
        for key,limit in keys:
            if c.execute('SELECT COUNT(*) FROM rate_attempts WHERE key=? AND attempted>?',(key,before)).fetchone()[0]>=limit:
                c.commit()
                return False
        for key,_ in keys: c.execute('INSERT INTO rate_attempts(key,attempted) VALUES(?,?)',(key,now))
        c.commit() # attempts survive failed auth and cross-instance restarts
        return True
    def send_response(self,status,*_): self.status=status
    def send_header(self,k,v): self.response_headers.append((k,v))
    def end_headers(self): pass
    def response(self): return Response(self.wfile.getvalue(),status=self.status,headers=self.response_headers)

@app.route('/', defaults={'path':''}, methods=['GET','POST'])
@app.route('/<path:path>', methods=['GET','POST'])
def dispatch(path):
    if not trusted(): return error(403,'Invalid origin.')
    if request.method=='POST' and request.headers.get('Origin')!=allowed_origin():
        return error(403,'Same-origin POST required.')
    handler=HostedHandler()
    if request.method=='POST':
        if postgres_store.deployment_mode()=='demo' and path not in ('api/login','api/logout','api/signup'):
            return error(403,'Synthetic demo is read-only; no personal data or messages may be added.')
        if request.content_length!=len(handler.rfile.getbuffer()): return error(400,'Invalid content length.')
        handler.do_POST()
    else:
        handler.do_GET()
    response=handler.response()
    if path=='' and response.status_code==200:
        html=response.get_data(as_text=True)
        demo=postgres_store.deployment_mode()=='demo'
        html=html.replace('Stored on this computer','Hosted PostgreSQL workspace').replace('Local database online','Hosted database online').replace('Local workspace</span>','Hosted workspace</span>')
        notice=('SYNTHETIC DEMO: read-only fictional profiles. Never enter real customer information.' if demo else 'Hosted staging workspace. Outbound messaging is disabled.')
        html=html.replace('Local workspace. No information is sent to a cloud service unless you explicitly configure and use one.',notice)
        if demo:
            html=html.replace('WELCOME TO VISIT RELAY','SYNTHETIC DEMO').replace('CUSTOMER EXPERIENCE</span>','SYNTHETIC DEMO · READ ONLY</span>')
        if demo or os.environ.get('VISITRELAY_SIGNUP_ENABLED')!='1':
            html=html.replace('id="auth-toggle" class="text-button"','id="auth-toggle" class="text-button" hidden')
        response.set_data(html)
    return response

@app.get('/health')
def health():
    if not trusted(): return error(403,'Invalid origin.')
    try:
        with postgres_store.connect() as c: c.execute('SELECT 1')
    except Exception: return error(503,'Database not ready.')
    return {'status':'ok','storage':'postgresql','outbound':'disabled'}

@app.get('/api/cron')
def cron():
    if not trusted(): return error(403,'Invalid origin.')
    secret=os.environ.get('CRON_SECRET','')
    if len(secret)<32 or not hmac.compare_digest(request.headers.get('Authorization',''),'Bearer '+secret):
        return error(401,'Unauthorized.')
    # Batch bounded scan of at most 20 tenants. Cursor persists across functions,
    # transaction lock prevents overlapping job runs and duplicate generation.
    with postgres_store.connect() as c:
        c.execute('DELETE FROM sessions WHERE expires<?',(time.time(),))
        c.execute('DELETE FROM rate_attempts WHERE attempted<?',(time.time()-server.RATE_WINDOW,))
        last=c.execute('SELECT last_business FROM scheduler_cursor WHERE id=1').fetchone()[0]
        # Commit a single tenant at a time, so interrupted invocations always
        # resume without losing all progress. Re-read cursor under lock each time.
        c.commit()
        processed=created=0
        started=time.monotonic()
        for _ in range(20):
            if time.monotonic()-started>15: break
            last=c.execute('SELECT last_business FROM scheduler_cursor WHERE id=1').fetchone()[0]
            b=server.row(c,'SELECT * FROM businesses WHERE id>? ORDER BY id LIMIT 1',(last,))
            if not b:
                c.execute('UPDATE scheduler_cursor SET last_business=0 WHERE id=1')
                c.commit()
                break
            created+=server.scan(c,b)
            c.execute('UPDATE scheduler_cursor SET last_business=? WHERE id=1',(b['id'],))
            c.commit()
            processed+=1
    return {'processed':processed,'created':created}

@app.get('/preview-ping')
def preview_ping():
    # Lightweight visible-tab signal only; no database query, session, or scheduler.
    if not trusted(): return error(403,'Invalid origin.')
    if postgres_store.deployment_mode()!='demo': return error(404,'Not found.')
    return Response(status=204)

@app.get('/health/live')
def health_live():
    # Public liveness for the isolated demo; no DB, session or job execution.
    if not trusted(): return error(403,'Invalid origin.')
    if postgres_store.deployment_mode()!='demo': return error(404,'Not found.')
    return {'status':'alive'}
