"""Run only against an EMPTY disposable PostgreSQL on loopback. Never a real DB."""
import os, sys, unittest
from datetime import timedelta
from urllib.parse import urlparse
if os.environ.get('VISITRELAY_TEST')!='1' or os.environ.get('VERCEL') or urlparse(os.environ.get('DATABASE_URL','')).hostname not in ('127.0.0.1','localhost','::1'):
    raise RuntimeError('Refusing tests unless explicitly configured for a disposable loopback database')
os.environ.update(VISITRELAY_ORIGIN='https://visitrelay.example.invalid',VISITRELAY_RATE_SECRET='test-only-rate-'+'r'*40,CRON_SECRET='test-only-cron-'+'c'*40,VISITRELAY_SIGNUP_ENABLED='1')
import postgres_store, app, server
# Fail rather than overwrite any existing schema or records.
with postgres_store.open_db() as c:
    if c.execute("SELECT EXISTS (SELECT 1 FROM pg_namespace WHERE nspname='visitrelay') AS present").fetchone()['present']:
        raise RuntimeError('Database is not fresh. Refusing synthetic test setup.')
postgres_store.migrate()
O=os.environ['VISITRELAY_ORIGIN']
class Hosted(unittest.TestCase):
    def signup(self,email,kind,client=None):
        c=client or app.app.test_client()
        r=c.post('/api/signup',base_url=O,headers={'Origin':O},json={'name':'Fictional '+kind,'kind':kind,'email':email,'password':'Synthetic-only-password!'})
        self.assertEqual(r.status_code,200,r.json)
        cookie=r.headers['Set-Cookie']
        for flag in ('Secure','HttpOnly','SameSite=Strict'): self.assertIn(flag,cookie)
        return c,r.json['csrf'],r.json['business']['id']
    def post(self,c,csrf,path,body,status=200):
        r=c.post(path,base_url=O,headers={'Origin':O,'X-CSRF-Token':csrf},json=body)
        self.assertEqual(r.status_code,status,r.json)
        return r.json
    def test_real_postgres_full_flow(self):
        anon=app.app.test_client()
        self.assertEqual(anon.get('/api/dashboard',base_url=O).status_code,401)
        self.assertEqual(anon.get('/health',base_url=O).json,{'status':'ok','storage':'postgresql','outbound':'disabled'})
        self.assertEqual(anon.get('/Visit-Relay-Logo.png',base_url=O).status_code,200)
        self.assertIn('Hosted PostgreSQL workspace',anon.get('/',base_url=O).get_data(as_text=True))
        postgres_store.migrate() # same-mode migration is safe to re-run
        c,csrf,bid=self.signup('gym@example.invalid','gym')
        other,othercsrf,obid=self.signup('cafe@example.invalid','cafe')
        salon,scsrf,sbid=self.signup('salon@example.invalid','salon')
        d=server.today();dd=(d-timedelta(days=1)).isoformat(); joined=(d-timedelta(days=45)).isoformat()
        data={'name':'Fictional member','phone':'+12025550101','joined':joined,'consent':True,'schedule':list(range(7))}
        member=self.post(c,csrf,'/api/customers',data)
        off=self.post(c,csrf,'/api/customers',{**data,'name':'Rest member','phone':'+12025550102'})
        self.post(c,'wrong','/api/attendance',{'id':member['id'],'day':dd,'status':'present'},403)
        self.post(other,othercsrf,'/api/customer/delete',{'id':member['id']},404)
        self.assertEqual(other.get('/api/dashboard',base_url=O).json['customers'],[])
        self.post(c,csrf,'/api/attendance',{'id':off['id'],'day':dd,'status':'off'})
        # Historical consent is synthetic, as if it was originally recorded.
        with postgres_store.connect() as db:
            db.execute('UPDATE customers SET consent_at=? WHERE business_id=?',(joined,bid))
        self.assertEqual(self.post(c,csrf,'/api/scan',{})['created'],1)
        self.assertEqual(self.post(c,csrf,'/api/scan',{})['created'],0)
        m=c.get('/api/dashboard',base_url=O).json['outbox']
        self.assertEqual([(x['kind'],x['occurrence'],x['customer_id']) for x in m],[('missed',dd,member['id'])])
        self.post(c,csrf,'/api/outbox',{'id':m[0]['id'],'action':'prepare'},403)
        self.post(c,csrf,'/api/outbox',{'id':m[0]['id'],'action':'cloud','confirm':True},403)
        self.post(c,csrf,'/api/attendance',{'id':member['id'],'day':dd,'status':'present'})
        self.assertEqual(c.get('/api/dashboard',base_url=O).json['outbox'][0]['state'],'cancelled')
        cafe=self.post(other,othercsrf,'/api/customers',data)
        self.assertEqual(self.post(other,othercsrf,'/api/visit',{'id':cafe['id'],'points':10})['points'],10)
        apc=self.post(salon,scsrf,'/api/customers',data)
        ap=self.post(salon,scsrf,'/api/appointments',{'customer_id':apc['id'],'title':'Synthetic booking','starts_at':(d+timedelta(days=1)).isoformat()+'T10:00','duration_min':30,'status':'scheduled'})
        self.assertIsInstance(ap['id'],int)
        self.assertEqual(app.app.test_client().get('/api/cron',base_url=O).status_code,401)
        self.assertEqual(app.app.test_client().get('/api/cron',base_url=O,headers={'Authorization':'Bearer '+os.environ['CRON_SECRET']}).status_code,200)
        self.assertEqual(app.app.test_client().get('/api/cron',base_url=O,headers={'Authorization':'Bearer '+os.environ['CRON_SECRET']}).status_code,200)
        self.assertEqual(c.get('/api/dashboard',base_url='https://wrong.invalid').status_code,403)
        self.assertEqual(c.post('/api/scan',base_url=O,headers={'Origin':'https://wrong.invalid'},json={}).status_code,403)
        # New WSGI client and new DB connection demonstrate durable session and records.
        cookie=c.get_cookie('session',domain='visitrelay.example.invalid')
        resumed=app.app.test_client()
        resumed.set_cookie('session',cookie.value,domain='visitrelay.example.invalid',secure=True)
        self.assertEqual(resumed.get('/api/dashboard',base_url=O).json['business']['id'],bid)
        self.post(resumed,csrf,'/api/logout',{})
        self.assertEqual(c.get('/api/dashboard',base_url=O).status_code,401)
        # Failed login reservations persist across independent clients.
        for i in range(server.MAX_LOGIN_PER_ACCOUNT):
            r=app.app.test_client().post('/api/login',base_url=O,headers={'Origin':O},json={'email':'not-real@example.invalid','password':'invalid'})
            self.assertEqual(r.status_code,401)
        r=app.app.test_client().post('/api/login',base_url=O,headers={'Origin':O},json={'email':'not-real@example.invalid','password':'invalid'})
        self.assertEqual(r.status_code,429)
        with postgres_store.connect() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM rate_attempts').fetchone()[0],3+2*server.MAX_LOGIN_PER_ACCOUNT)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM businesses').fetchone()[0],3)
if __name__=='__main__': unittest.main()
