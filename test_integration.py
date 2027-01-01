"""HTTP integration tests using a temporary, synthetic-only database; no messages sent."""
import contextlib, io, json, os, sqlite3, subprocess, sys, tempfile, threading, time, unittest
from datetime import date, timedelta, datetime, timezone
from http.cookiejar import CookieJar
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.request import build_opener, HTTPCookieProcessor, Request, urlopen
from urllib.error import HTTPError
ROOT=Path(__file__).resolve().parent
class Integration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory(prefix='localengage-test-')
        env=dict(os.environ);env['LOCALENGAGE_DB']=str(Path(cls.tmp.name)/'test.sqlite3');env['WHATSAPP_ENABLE']='0'
        cls.proc=subprocess.Popen([sys.executable,'-B','server.py','--port','0','--no-scheduler'],cwd=ROOT,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8')
        ready=cls.proc.stdout.readline().strip()
        assert ready.startswith('LocalEngage ready:'),ready
        cls.url=ready.split(' ',2)[2]
    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate();cls.proc.wait(timeout=15);cls.proc.stdout.close();cls.tmp.cleanup()
    def req(self,client,path,body=None,code=200,headers=None):
        h={'Content-Type':'application/json','X-CSRF-Token':getattr(client,'csrf',''),**(headers or {})}
        req=Request(self.url+path,data=json.dumps(body).encode() if body is not None else None,headers=h)
        try:
            with client.open(req,timeout=10) as r:
                self.assertEqual(r.status,code);out=json.loads(r.read())
                if 'csrf' in out:client.csrf=out['csrf'] or ''
                return out
        except HTTPError as e:
            with e: self.assertEqual(e.code,code,e.read())
            return {'error':True}
    def client(self):return build_opener(HTTPCookieProcessor(CookieJar()))
    def test_end_to_end(self):
        c=self.client(); other=self.client(); anon=self.client()
        self.assertEqual(self.req(c,'/health')['status'],'ok')
        self.req(anon,'/api/dashboard',code=401)
        for url in ('/','/styles.css','/app.js'):
            with urlopen(self.url+url) as r:self.assertEqual(r.status,200);self.assertGreater(len(r.read()),1000)
        pwd='synthetic-test-123!'
        self.req(c,'/api/signup',{'name':'Test Gym','kind':'gym','email':'gym@example.invalid','password':pwd})
        self.req(other,'/api/signup',{'name':'Test Cafe','kind':'cafe','email':'cafe@example.invalid','password':pwd})
        self.req(c,'/api/settings',{'hours':'6 am to 9 pm','address':'Synthetic location','faq':'Monthly membership INR 1000','offer':'Try our welcome offer','cutoff':0})
        d=datetime.now(timezone(timedelta(hours=5,minutes=30))).date();dd=d.isoformat()
        cust={'name':'Synthetic Customer','phone':'+12025550100','birthday':d.replace(year=d.year-20).isoformat(),'anniversary':dd,'joined':(d-timedelta(days=3)).isoformat(),'consent':True,'schedule':list(range(7)),'expiry':(d+timedelta(days=3)).isoformat(),'notes':''}
        one=self.req(c,'/api/customers',cust)
        off=self.req(c,'/api/customers',{**cust,'name':'Scheduled Rest','phone':'+12025550101'})
        private=self.req(c,'/api/customers',{**cust,'name':'No Consent','phone':'+12025550102','consent':False})
        self.req(other,'/api/attendance',{'id':one['id'],'day':dd,'status':'present'},code=400)
        self.req(other,'/api/customer/delete',{'id':one['id']},code=404)
        self.assertEqual(self.req(other,'/api/dashboard')['customers'],[])
        self.req(c,'/api/attendance',{'id':off['id'],'day':dd,'status':'off'})
        first=self.req(c,'/api/scan',{})['created']; self.assertGreaterEqual(first,6)
        self.assertEqual(self.req(c,'/api/scan',{})['created'],0)
        dash=self.req(c,'/api/dashboard');ms=[m for m in dash['outbox'] if m['customer_id']==one['id']]
        self.assertEqual(set(m['kind'] for m in ms),{'birthday','anniversary','missed','renewal'})
        self.assertFalse(any(m['kind']=='missed' and m['customer_id']==off['id'] for m in dash['outbox']))
        self.assertFalse(any(m['customer_id']==private['id'] for m in dash['outbox']))
        self.req(c,'/api/attendance',{'id':one['id'],'day':dd,'status':'present'})
        self.assertTrue(any(m['kind']=='missed' and m['customer_id']==one['id'] and m['state']=='cancelled' for m in self.req(c,'/api/dashboard')['outbox']))
        self.req(c,'/api/customers',{**cust,'id':one['id'],'consent':False})
        self.assertFalse(any(m['state']=='pending' and m['customer_id']==one['id'] for m in self.req(c,'/api/dashboard')['outbox']))
        self.assertIn('6 am to 9 pm',self.req(c,'/api/chat',{'message':'What are your opening hours?'})['reply'])
        cafe=self.req(other,'/api/customers',{**cust,'name':'Cafe Customer','phone':'+12025550103','joined':(d-timedelta(days=45)).isoformat(),'expiry':None})
        self.req(other,'/api/scan',{})
        self.assertTrue(any(m['kind']=='return' and m['state']=='pending' for m in self.req(other,'/api/dashboard')['outbox']))
        updated=self.req(other,'/api/visit',{'id':cafe['id'],'points':10});self.assertEqual(updated['points'],10);self.assertEqual(updated['last_visit'],dd)
        self.assertTrue(any(m['kind']=='return' and m['state']=='cancelled' for m in self.req(other,'/api/dashboard')['outbox']))
        self.req(other,'/api/visit',{'id':cafe['id'],'points':-11},code=400)
        self.req(other,'/api/visit',{'id':cafe['id'],'points':-10})
        self.req(c,'/api/scan',{},code=403,headers={'Origin':'https://evil.invalid'})
        self.req(c,'/api/scan',{},code=403,headers={'X-CSRF-Token':'bad'})
        self.req(c,'/api/scan',{},code=403,headers={'X-CSRF-Token':''})
        msg=next(m for m in self.req(c,'/api/dashboard')['outbox'] if m['state']=='pending')
        self.req(c,'/api/outbox',{'id':msg['id'],'action':'cloud','confirm':True},code=400)
        self.req(c,'/api/outbox',{'id':msg['id'],'action':'manual'},code=400)
        self.req(other,'/api/outbox',{'id':msg['id'],'action':'cancel'},code=404)
        self.req(c,'/api/logout',{});self.req(c,'/api/dashboard',code=401)
        self.req(c,'/api/login',{'email':'gym@example.invalid','password':pwd})
        self.assertEqual(len(self.req(c,'/api/dashboard')['customers']),3)
        self.req(c,'/api/customer/delete',{'id':private['id']})
        self.assertEqual(len(self.req(c,'/api/dashboard')['customers']),2)
        self.assertFalse(self.req(c,'/api/dashboard')['provider_ready'])
        self.assertIn('pending_count',self.req(c,'/api/dashboard'))

class SecurityRegressions(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='localengage-sec-')
        self.db_path=Path(self.tmp.name)/'sec.sqlite3'
        import importlib
        os.environ['LOCALENGAGE_DB']=str(self.db_path)
        os.environ['WHATSAPP_ENABLE']='0'
        import server
        self.server_mod=importlib.reload(server)
        self.server_mod.DB=self.db_path
        self.server_mod.setup()
        with self.server_mod.RATE_LOCK:
            self.server_mod.LOGIN_ATTEMPTS.clear()
            self.server_mod.LOGIN_IP_ATTEMPTS.clear()
            self.server_mod.SIGNUP_ATTEMPTS.clear()
        self.httpd=ThreadingHTTPServer(('127.0.0.1',0),self.server_mod.Handler)
        self.url=f'http://127.0.0.1:{self.httpd.server_port}'
        self.thread=threading.Thread(target=self.httpd.serve_forever,daemon=True)
        self.thread.start()
    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)
        self.tmp.cleanup()
    def client(self): return build_opener(HTTPCookieProcessor(CookieJar()))
    def req(self,client,path,body=None,code=200,headers=None):
        h={'Content-Type':'application/json','X-CSRF-Token':getattr(client,'csrf',''),**(headers or {})}
        req=Request(self.url+path,data=json.dumps(body).encode() if body is not None else None,headers=h)
        try:
            with client.open(req,timeout=10) as r:
                self.assertEqual(r.status,code)
                out=json.loads(r.read())
                if 'csrf' in out: client.csrf=out['csrf'] or ''
                return out
        except HTTPError as e:
            with e:
                payload=e.read()
                self.assertEqual(e.code,code,payload)
                return json.loads(payload)
    def test_validation_audit_and_settings_cancel(self):
        c=self.client()
        d=datetime.now(timezone(timedelta(hours=5,minutes=30))).date();dd=d.isoformat()
        self.req(c,'/api/signup',{'name':'WS','kind':'gym','email':'ws@example.invalid','password':'          '},code=400)
        self.req(c,'/api/signup',{'name':'Val Gym','kind':'gym','email':'val@example.invalid','password':'valid-password-123!'},headers={'Content-Type':'Application/JSON; charset=utf-8'})
        self.req(c,'/api/dashboard?day=not-a-date',code=400)
        cust={'name':'Alice\x07 Smith','phone':'+12025550110','birthday':d.replace(year=d.year-25).isoformat(),'anniversary':dd,'joined':(d-timedelta(days=2)).isoformat(),'expiry':(d+timedelta(days=5)).isoformat(),'consent':True,'schedule':list(range(7)),'notes':'hi\x00there'}
        self.req(c,'/api/customers',{**cust,'phone':1234567890},code=400)
        self.req(c,'/api/customers',{**cust,'expiry':(d-timedelta(days=10)).isoformat()},code=400)
        self.req(c,'/api/customers',{**cust,'anniversary':(d+timedelta(days=2)).isoformat()},code=400)
        saved=self.req(c,'/api/customers',cust)
        self.assertEqual(saved['name'],'Alice Smith')
        self.assertEqual(saved['notes'],'hithere')
        self.req(c,'/api/customers',{**cust,'id':saved['id'],'consent':False})
        self.req(c,'/api/customers',{**cust,'id':saved['id'],'consent':True})
        with self.server_mod.connect() as conn:
            events=conn.execute('SELECT consent FROM consent_events WHERE customer_id=? ORDER BY id',(saved['id'],)).fetchall()
            self.assertEqual([e[0] for e in events],[1,0,1])
            chat_cols={r[1]:r[3] for r in conn.execute('PRAGMA table_info(chats)')}
            self.assertEqual(chat_cols['business_id'],1)
        self.req(c,'/api/attendance',{'id':saved['id'],'day':dd,'status':'present'})
        self.assertEqual(self.req(c,'/api/dashboard')['customers'][0]['last_visit'],dd)
        self.req(c,'/api/attendance',{'id':saved['id'],'day':dd,'status':'absent'})
        self.assertIsNone(self.req(c,'/api/dashboard')['customers'][0]['last_visit'])
        self.req(c,'/api/scan',{})
        self.req(c,'/api/settings',{'hours':'7-9','address':'Addr','faq':'FAQ','offer':'New Offer\nLine 2','cutoff':21})
        outbox=self.req(c,'/api/dashboard')['outbox']
        bday=[m for m in outbox if m['kind']=='birthday']
        self.assertTrue(bday and bday[0]['state']=='cancelled')
    def test_persistent_csrf_and_legacy_migration(self):
        legacy_db=Path(self.tmp.name)/'legacy.sqlite3'
        with contextlib.closing(sqlite3.connect(legacy_db)) as conn:
            conn.executescript("""
CREATE TABLE businesses(id INTEGER PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL, email TEXT UNIQUE NOT NULL, password TEXT NOT NULL, salt TEXT NOT NULL, hours TEXT NOT NULL DEFAULT '9-5', address TEXT NOT NULL DEFAULT '', faq TEXT NOT NULL DEFAULT '', offer TEXT NOT NULL DEFAULT '', cutoff INTEGER NOT NULL DEFAULT 21, created TEXT NOT NULL);
CREATE TABLE sessions(token TEXT PRIMARY KEY, business_id INTEGER NOT NULL, expires REAL NOT NULL);
""")
            conn.execute("INSERT INTO businesses(id,name,kind,email,password,salt,created) VALUES(1,'Legacy','gym','l@example.invalid','x','00','2026-01-01T00:00:00+05:30')")
            conn.execute("INSERT INTO sessions(token,business_id,expires) VALUES('abc',1,?)",(time.time()+3600,))
            conn.commit()
        self.server_mod.DB=legacy_db
        self.server_mod.setup()
        with contextlib.closing(sqlite3.connect(legacy_db)) as conn:
            tok=conn.execute("SELECT csrf_token FROM sessions WHERE token='abc'").fetchone()[0]
            self.assertEqual(len(tok),64)
        self.server_mod.DB=self.db_path
        c=self.client()
        self.req(c,'/api/signup',{'name':'Sess1','kind':'gym','email':'s1@example.invalid','password':'password-12345!'})
        csrf1=c.csrf
        # Restart server on same DB and confirm CSRF survives
        self.httpd.shutdown(); self.httpd.server_close(); self.thread.join(timeout=5)
        self.httpd=ThreadingHTTPServer(('127.0.0.1',0),self.server_mod.Handler)
        self.url=f'http://127.0.0.1:{self.httpd.server_port}'
        self.thread=threading.Thread(target=self.httpd.serve_forever,daemon=True)
        self.thread.start()
        self.req(c,'/api/scan',{},code=200,headers={'X-CSRF-Token':csrf1})
        self.req(c,'/api/signup',{'name':'Sess2','kind':'gym','email':'s2@example.invalid','password':'password-12345!'})
        with self.server_mod.connect() as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM sessions').fetchone()[0],1)
    def test_rate_limit_no_cross_account_reset_and_signup_cap(self):
        victim=self.client(); attacker=self.client()
        self.req(victim,'/api/signup',{'name':'Victim','kind':'gym','email':'victim@example.invalid','password':'victim-password-1!'})
        self.req(attacker,'/api/signup',{'name':'Attacker','kind':'gym','email':'attacker@example.invalid','password':'attacker-password-1!'})
        for _ in range(9):
            self.req(victim,'/api/login',{'email':'victim@example.invalid','password':'wrong-password'},code=401)
        # Logging into attacker account from same IP must NOT reset victim counter
        self.req(attacker,'/api/login',{'email':'attacker@example.invalid','password':'attacker-password-1!'},code=200)
        self.req(victim,'/api/login',{'email':'victim@example.invalid','password':'wrong-password'},code=401)
        self.req(victim,'/api/login',{'email':'victim@example.invalid','password':'victim-password-1!'},code=429)
        # Signup throttle triggers 429 after MAX_SIGNUP_PER_IP
        for i in range(self.server_mod.MAX_SIGNUP_PER_IP-2):
            self.req(self.client(),'/api/signup',{'name':f'B{i}','kind':'cafe','email':f'b{i}@example.invalid','password':'password-12345!'},code=200)
        self.req(self.client(),'/api/signup',{'name':'Blocked','kind':'cafe','email':'blocked@example.invalid','password':'password-12345!'},code=429)
    def test_atomic_loyalty_and_last_visit(self):
        c=self.client()
        d=datetime.now(timezone(timedelta(hours=5,minutes=30))).date();dd=d.isoformat()
        self.req(c,'/api/signup',{'name':'Race Cafe','kind':'cafe','email':'race@example.invalid','password':'password-12345!'})
        cust=self.req(c,'/api/customers',{'name':'Bob','phone':'+12025550120','joined':(d-timedelta(days=40)).isoformat(),'consent':True})
        self.req(c,'/api/visit',{'id':cust['id'],'points':10})
        # Concurrent redemptions of -10 against 10 points -> exactly one 200 and one 400
        barrier=threading.Barrier(2);codes=[]
        def do_redeem():
            req=Request(self.url+'/api/visit',data=json.dumps({'id':cust['id'],'points':-10}).encode(),headers={'Content-Type':'application/json','X-CSRF-Token':c.csrf})
            barrier.wait()
            try:
                with c.open(req,timeout=10) as resp: codes.append(resp.status)
            except HTTPError as e:
                with e: codes.append(e.code)
        t1=threading.Thread(target=do_redeem);t2=threading.Thread(target=do_redeem)
        t1.start();t2.start();t1.join();t2.join()
        self.assertEqual(sorted(codes),[200,400])
        self.assertEqual(self.req(c,'/api/dashboard')['customers'][0]['points'],0)
        # Redemption alone does not overwrite an older last_visit
        with self.server_mod.connect() as conn:
            conn.execute('UPDATE customers SET points=20, last_visit=? WHERE id=?',((d-timedelta(days=5)).isoformat(),cust['id']))
        self.req(c,'/api/visit',{'id':cust['id'],'points':-5})
        self.assertEqual(self.req(c,'/api/dashboard')['customers'][0]['last_visit'],(d-timedelta(days=5)).isoformat())
    def test_outbox_races_binding_sanitization_and_reconciliation(self):
        c=self.client()
        d=datetime.now(timezone(timedelta(hours=5,minutes=30))).date();dd=d.isoformat()
        me=self.req(c,'/api/signup',{'name':'WA Gym','kind':'gym','email':'wa@example.invalid','password':'password-12345!'})
        bid=me['business']['id']
        self.req(c,'/api/settings',{'hours':'6-9','address':'Loc','faq':'FAQ','offer':'Line 1\nLine 2\t  extra','cutoff':0})
        cust=self.req(c,'/api/customers',{'name':'Cara','phone':'+12025550130','birthday':d.replace(year=d.year-20).isoformat(),'joined':dd,'consent':True,'schedule':[]})
        self.req(c,'/api/scan',{})
        oid=self.req(c,'/api/dashboard')['outbox'][0]['id']
        # Race manual vs cancel -> exactly one 200, one 409
        barrier=threading.Barrier(2);codes=[]
        def act(action):
            req=Request(self.url+'/api/outbox',data=json.dumps({'id':oid,'action':action,'confirm':True}).encode(),headers={'Content-Type':'application/json','X-CSRF-Token':c.csrf})
            barrier.wait()
            try:
                with c.open(req,timeout=10) as resp: codes.append(resp.status)
            except HTTPError as e:
                with e: codes.append(e.code)
        t1=threading.Thread(target=act,args=('manual',));t2=threading.Thread(target=act,args=('cancel',))
        t1.start();t2.start();t1.join();t2.join()
        self.assertEqual(sorted(codes),[200,409])
        # Reset to pending for fake provider tests
        with self.server_mod.connect() as conn:
            conn.execute("UPDATE outbox SET state='pending',sent_at=NULL,provider_ref=NULL,error=NULL WHERE id=?",(oid,))
        # Email-only env binding must NOT enable provider_ready
        env_base={'WHATSAPP_ENABLE':'1','WHATSAPP_BUSINESS_EMAIL':'wa@example.invalid','WHATSAPP_ACCESS_TOKEN':'fake-token','WHATSAPP_PHONE_NUMBER_ID':'123456','WHATSAPP_API_VERSION':'v21.0','WHATSAPP_TEMPLATE_BIRTHDAY':'bday_tpl','WHATSAPP_TEMPLATE_LANGUAGE':'en_US'}
        with patch.dict(os.environ,env_base,clear=False):
            self.assertFalse(self.req(c,'/api/dashboard')['provider_ready'])
        env_bound={**env_base,'WHATSAPP_BUSINESS_ID':str(bid)}
        captured=[]
        class FakeResp:
            def __init__(self,data): self._data=data
            def __enter__(self): return self
            def __exit__(self,*a): return False
            def read(self): return json.dumps(self._data).encode()
        def fake_400(req,timeout=20):
            captured.append(json.loads(req.data.decode()))
            raise HTTPError(req.full_url,400,'Bad Request',{},io.BytesIO(b'{"error":"bad"}'))
        with patch.dict(os.environ,env_bound,clear=False), patch.object(self.server_mod,'urlopen',side_effect=fake_400):
            self.assertTrue(self.req(c,'/api/dashboard')['provider_ready'])
            self.req(c,'/api/outbox',{'id':oid,'action':'cloud','confirm':True},code=502)
            # 4xx rejection moves to 'failed' (not stuck in 'sending')
            self.assertEqual(self.req(c,'/api/dashboard')['outbox'][0]['state'],'failed')
            # Template params are sanitized single-line text
            params=[p['text'] for p in captured[0]['template']['components'][0]['parameters']]
            self.assertTrue(all('\n' not in p and '\r' not in p and '\t' not in p and '  ' not in p for p in params))
        # Empty messages list -> uncertain outcome stays 'sending' without crashing
        def fake_empty(req,timeout=20): return FakeResp({'messages':[]})
        with patch.dict(os.environ,env_bound,clear=False), patch.object(self.server_mod,'urlopen',side_effect=fake_empty):
            self.req(c,'/api/outbox',{'id':oid,'action':'cloud','confirm':True},code=502)
            self.assertEqual(self.req(c,'/api/dashboard')['outbox'][0]['state'],'sending')
        # Direct cancel/manual blocked while 'sending'
        self.req(c,'/api/outbox',{'id':oid,'action':'cancel'},code=409)
        self.req(c,'/api/outbox',{'id':oid,'action':'manual','confirm':True},code=409)
        # Reconciliation requires explicit confirm
        self.req(c,'/api/outbox',{'id':oid,'action':'reconcile_failed'},code=400)
        self.req(c,'/api/outbox',{'id':oid,'action':'reconcile_failed','confirm':True},code=200)
        self.assertEqual(self.req(c,'/api/dashboard')['outbox'][0]['state'],'failed')

    def _make_png(self, w=2, h=2, extra=b''):
        import struct, zlib
        def chunk(tag, data):
            return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)
        ihdr = struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)
        raw = b''.join(b'\x00' + b'\xff\x00\x00' * min(w, 2) for _ in range(min(h, 2)))
        return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', ihdr) + chunk(b'IDAT', zlib.compress(raw)) + extra + chunk(b'IEND', b'')

    def _make_jpeg(self, w=2, h=2):
        import struct
        sof0 = b'\xff\xc0' + struct.pack('>H B H H B', 8 + 3, 8, h, w, 1) + b'\x01\x11\x00'
        return b'\xff\xd8\xff\xe0\x00\x04\x00\x00' + sof0 + b'\xff\xd9'

    def _make_webp_vp8x(self, w=4, h=4):
        import struct
        vp8x = b'VP8X' + struct.pack('<I', 10) + b'\x00\x00\x00\x00' + (w - 1).to_bytes(3, 'little') + (h - 1).to_bytes(3, 'little')
        payload = b'WEBP' + vp8x + b'\x00\x00\x00\x00'
        return b'RIFF' + struct.pack('<I', len(payload)) + payload

    def test_all_business_types_workflows_clinic_privacy_and_isolation(self):
        import base64
        d=datetime.now(timezone(timedelta(hours=5,minutes=30))).date()
        dd=d.isoformat()
        tomorrow=(d+timedelta(days=1)).isoformat()
        types_resp=self.req(self.client(),'/api/types')
        keys=[t['key'] for t in types_resp['types']]
        self.assertEqual(set(keys),{'gym','cafe','salon','yoga','coaching','spa','pet_grooming','restaurant','clinic'})

        # Salon: appointments, 24h reminder, idempotency, rebooking after 28 days, no opt-in bypass
        salon=self.client()
        self.req(salon,'/api/signup',{'name':'Trim Salon','kind':'salon','email':'salon@example.invalid','password':'password-12345!'})
        s_cust=self.req(salon,'/api/customers',{'name':'Sonia','phone':'+12025550201','joined':(d-timedelta(days=40)).isoformat(),'consent':True})
        s_nocons=self.req(salon,'/api/customers',{'name':'NoOpt','phone':'+12025550202','joined':dd,'consent':False})
        appt=self.req(salon,'/api/appointments',{'customer_id':s_cust['id'],'title':'Haircut','starts_at':tomorrow+'T11:30','duration_min':45,'status':'scheduled'})
        self.req(salon,'/api/appointments',{'customer_id':s_nocons['id'],'title':'Trim','starts_at':tomorrow+'T12:00','duration_min':30,'status':'scheduled'})
        self.assertGreaterEqual(self.req(salon,'/api/scan',{})['created'],1)
        self.assertEqual(self.req(salon,'/api/scan',{})['created'],0)
        s_out=self.req(salon,'/api/dashboard')['outbox']
        self.assertTrue(any(m['kind']=='appointment' and m['customer_id']==s_cust['id'] for m in s_out))
        self.assertFalse(any(m['customer_id']==s_nocons['id'] for m in s_out))
        # Reschedule cancels old appointment reminder
        self.req(salon,'/api/appointments',{'id':appt['id'],'customer_id':s_cust['id'],'title':'Haircut','starts_at':(d-timedelta(days=35)).isoformat()+'T10:00','duration_min':45,'status':'completed'})
        s_out=self.req(salon,'/api/dashboard')['outbox']
        self.assertTrue(all(m['state']=='cancelled' for m in s_out if m['kind']=='appointment'))
        # 35 days after completed appointment with no upcoming -> rebook reminder queued
        self.req(salon,'/api/scan',{})
        self.assertTrue(any(m['kind']=='rebook' and m['state']=='pending' for m in self.req(salon,'/api/dashboard')['outbox']))
        # Scheduling a new appointment cancels pending rebook reminder
        self.req(salon,'/api/appointments',{'customer_id':s_cust['id'],'title':'Followup','starts_at':tomorrow+'T15:00','duration_min':30,'status':'scheduled'})
        self.assertTrue(all(m['state']=='cancelled' for m in self.req(salon,'/api/dashboard')['outbox'] if m['kind']=='rebook'))

        # Yoga: class attendance & renewal
        yoga=self.client()
        self.req(yoga,'/api/signup',{'name':'Flow Yoga','kind':'yoga','email':'yoga@example.invalid','password':'password-12345!'})
        yc=self.req(yoga,'/api/customers',{'name':'Mira','phone':'+12025550203','joined':(d-timedelta(days=2)).isoformat(),'expiry':(d+timedelta(days=3)).isoformat(),'consent':True,'schedule':list(range(7))})
        self.req(yoga,'/api/attendance',{'id':yc['id'],'day':dd,'status':'off'})
        self.req(yoga,'/api/scan',{})
        self.assertTrue(any(m['kind']=='renewal' for m in self.req(yoga,'/api/dashboard')['outbox']))
        self.assertFalse(any(m['kind']=='missed' and m['occurrence']==dd for m in self.req(yoga,'/api/dashboard')['outbox']))

        # Coaching: attendance + upcoming sessions + fee renewal
        coach=self.client()
        self.req(coach,'/api/signup',{'name':'Apex Coaching','kind':'coaching','email':'coach@example.invalid','password':'password-12345!'})
        cc=self.req(coach,'/api/customers',{'name':'Rohan','phone':'+12025550204','joined':dd,'expiry':(d+timedelta(days=2)).isoformat(),'consent':True,'schedule':list(range(7))})
        self.req(coach,'/api/attendance',{'id':cc['id'],'day':dd,'status':'off'})
        self.req(coach,'/api/appointments',{'customer_id':cc['id'],'title':'Math Batch','starts_at':tomorrow+'T09:00','duration_min':60})
        self.req(coach,'/api/scan',{})
        c_kinds={m['kind'] for m in self.req(coach,'/api/dashboard')['outbox']}
        self.assertEqual(c_kinds,{'renewal','appointment'})
        self.assertIn('fee',next(m['body'] for m in self.req(coach,'/api/dashboard')['outbox'] if m['kind']=='renewal'))

        # Restaurant: loyalty + 30-day repeat-order offer
        rest=self.client()
        self.req(rest,'/api/signup',{'name':'Spice Bistro','kind':'restaurant','email':'rest@example.invalid','password':'password-12345!'})
        rc=self.req(rest,'/api/customers',{'name':'Dev','phone':'+12025550205','joined':(d-timedelta(days=45)).isoformat(),'consent':True})
        self.req(rest,'/api/scan',{})
        self.assertTrue(any(m['kind']=='return' for m in self.req(rest,'/api/dashboard')['outbox']))
        self.req(rest,'/api/visit',{'id':rc['id'],'points':20})
        self.assertEqual(self.req(rest,'/api/dashboard')['customers'][0]['points'],20)

        # Spa & Pet grooming: signup + appointments + tenant isolation
        spa=self.client(); pet=self.client()
        self.req(spa,'/api/signup',{'name':'Calm Spa','kind':'spa','email':'spa@example.invalid','password':'password-12345!'})
        self.req(pet,'/api/signup',{'name':'Paws Groom','kind':'pet_grooming','email':'pet@example.invalid','password':'password-12345!'})
        self.req(spa,'/api/appointment/delete',{'id':appt['id']},code=404)
        self.req(spa,'/api/appointments',{'customer_id':s_cust['id'],'title':'Cross','starts_at':tomorrow+'T10:00','duration_min':30},code=404)
        self.req(pet,'/api/visit',{'id':rc['id'],'points':5},code=400)

        # Clinic: admin-only, rejects notes, ignores occasions/offers, generic reminders, no medical advice
        clinic=self.client()
        self.req(clinic,'/api/signup',{'name':'City Clinic','kind':'clinic','email':'clinic@example.invalid','password':'password-12345!'})
        self.req(clinic,'/api/customers',{'name':'Pat','phone':'+12025550206','joined':dd,'consent':True,'notes':'sensitive symptom'},code=400)
        clc=self.req(clinic,'/api/customers',{'name':'Pat','phone':'+12025550206','joined':dd,'birthday':d.replace(year=d.year-30).isoformat(),'consent':True})
        self.assertIsNone(clc['birthday'])
        self.req(clinic,'/api/appointments',{'customer_id':clc['id'],'title':'SECRET_LABEL','starts_at':tomorrow+'T10:15','duration_min':20,'notes':'private'},code=400)
        self.req(clinic,'/api/appointments',{'customer_id':clc['id'],'title':'SECRET_LABEL','starts_at':tomorrow+'T10:15','duration_min':20})
        self.req(clinic,'/api/scan',{})
        cl_out=self.req(clinic,'/api/dashboard')['outbox']
        self.assertEqual({m['kind'] for m in cl_out},{'appointment'})
        self.assertNotIn('SECRET_LABEL',cl_out[0]['body'])
        bot=self.req(clinic,'/api/chat',{'message':'What medicine should I take for a fever?'})['reply']
        self.assertIn('medical',bot.lower())
        self.assertIn('appointment administration',bot.lower())

    def test_legacy_businesses_check_migration(self):
        legacy_db=Path(self.tmp.name)/'legacy_kind.sqlite3'
        with contextlib.closing(sqlite3.connect(legacy_db)) as conn:
            conn.executescript("""
PRAGMA foreign_keys=ON;
CREATE TABLE businesses(
 id INTEGER PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('gym','cafe')),
 email TEXT UNIQUE NOT NULL, password TEXT NOT NULL, salt TEXT NOT NULL,
 hours TEXT NOT NULL DEFAULT '9-5', address TEXT NOT NULL DEFAULT '', faq TEXT NOT NULL DEFAULT '',
 offer TEXT NOT NULL DEFAULT 'Hi', cutoff INTEGER NOT NULL DEFAULT 21, created TEXT NOT NULL);
CREATE TABLE sessions(token TEXT PRIMARY KEY, business_id INTEGER NOT NULL REFERENCES businesses(id) ON DELETE CASCADE, expires REAL NOT NULL);
CREATE TABLE customers(id INTEGER PRIMARY KEY, business_id INTEGER NOT NULL REFERENCES businesses(id) ON DELETE CASCADE, name TEXT NOT NULL, phone TEXT NOT NULL, birthday TEXT, anniversary TEXT, joined TEXT NOT NULL, consent INTEGER NOT NULL DEFAULT 0, consent_at TEXT, schedule TEXT NOT NULL DEFAULT '0,1,2,3,4,5', expiry TEXT, points INTEGER NOT NULL DEFAULT 0, last_visit TEXT, notes TEXT NOT NULL DEFAULT '', UNIQUE(business_id,phone), UNIQUE(id,business_id));
CREATE TABLE outbox(id INTEGER PRIMARY KEY, business_id INTEGER NOT NULL, customer_id INTEGER NOT NULL, kind TEXT NOT NULL, occurrence TEXT NOT NULL, body TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'pending', created TEXT NOT NULL, sent_at TEXT, provider_ref TEXT, error TEXT, UNIQUE(business_id,customer_id,kind,occurrence), FOREIGN KEY(customer_id,business_id) REFERENCES customers(id,business_id) ON DELETE CASCADE);
INSERT INTO businesses(id,name,kind,email,password,salt,created) VALUES(7,'Old Gym','gym','old@gym.invalid','h','00','2026-01-01T00:00:00+05:30');
INSERT INTO businesses(id,name,kind,email,password,salt,created) VALUES(9,'Old Cafe','cafe','old@cafe.invalid','h','00','2026-01-01T00:00:00+05:30');
INSERT INTO customers(id,business_id,name,phone,joined,consent) VALUES(42,7,'Legacy Member','+12025550999','2026-01-01',1);
INSERT INTO outbox(id,business_id,customer_id,kind,occurrence,body,state,created) VALUES(100,7,42,'renewal','2026-01-10:week','Renew','pending','2026-01-01T00:00:00+05:30');
INSERT INTO sessions(token,business_id,expires) VALUES('oldtok',7,9999999999);
""")
            conn.commit()
        self.server_mod.DB=legacy_db
        self.server_mod.setup()
        with contextlib.closing(sqlite3.connect(legacy_db)) as conn:
            conn.execute('PRAGMA foreign_keys=ON')
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(),[])
            self.assertEqual(conn.execute('SELECT id,kind FROM businesses ORDER BY id').fetchall(),[(7,'gym'),(9,'cafe')])
            self.assertEqual(conn.execute('SELECT id,business_id FROM customers').fetchall(),[(42,7)])
            self.assertEqual(conn.execute('SELECT id,business_id,customer_id FROM outbox').fetchall(),[(100,7,42)])
            self.assertEqual(len(conn.execute("SELECT csrf_token FROM sessions WHERE token='oldtok'").fetchone()[0]),64)
            # New business kinds now allowed after migration
            conn.execute("INSERT INTO businesses(name,kind,email,password,salt,created) VALUES('New Salon','salon','ns@example.invalid','h','00','2026-01-01T00:00:00+05:30')")
            conn.execute("INSERT INTO businesses(name,kind,email,password,salt,created) VALUES('New Clinic','clinic','nc@example.invalid','h','00','2026-01-01T00:00:00+05:30')")
            conn.commit()

    def test_logo_upload_replace_remove_security_and_isolation(self):
        import base64
        png_url='data:image/png;base64,'+base64.b64encode(self._make_png(4,4)).decode()
        jpg_url='data:image/jpeg;base64,'+base64.b64encode(self._make_jpeg(6,6)).decode()
        webp_url='data:image/webp;base64,'+base64.b64encode(self._make_webp_vp8x(8,8)).decode()
        # Unauthenticated logo fetch -> 401
        self.req(self.client(),'/api/logo',code=401)
        # Signup with valid PNG logo
        a=self.client(); b=self.client()
        res=self.req(a,'/api/signup',{'name':'Logo Spa','kind':'spa','email':'logo@example.invalid','password':'password-12345!','logo':png_url})
        self.assertTrue(res['business']['has_logo'])
        with a.open(self.url+'/api/logo',timeout=10) as r:
            self.assertEqual(r.status,200)
            self.assertEqual(r.headers.get('Content-Type'),'image/png')
            self.assertEqual(r.headers.get('X-Content-Type-Options'),'nosniff')
            self.assertIn('sandbox',r.headers.get('Content-Security-Policy',''))
            self.assertIn('no-store',r.headers.get('Cache-Control',''))
            self.assertTrue(r.read().startswith(b'\x89PNG'))
        # Tenant B has no logo and cannot see tenant A's logo
        self.req(b,'/api/signup',{'name':'Other Salon','kind':'salon','email':'otherlogo@example.invalid','password':'password-12345!'})
        self.req(b,'/api/logo',code=404)
        # Replace with JPEG and WebP
        self.assertTrue(self.req(a,'/api/logo',{'data':jpg_url})['business']['has_logo'])
        with a.open(self.url+'/api/logo',timeout=10) as r:
            self.assertEqual(r.headers.get('Content-Type'),'image/jpeg')
        self.assertTrue(self.req(a,'/api/logo',{'data':webp_url})['business']['has_logo'])
        with a.open(self.url+'/api/logo',timeout=10) as r:
            self.assertEqual(r.headers.get('Content-Type'),'image/webp')
        # Invalid formats / SVG / HTML / mismatched MIME / oversized / bad dims rejected
        svg_url='data:image/svg+xml;base64,'+base64.b64encode(b'<svg xmlns="http://www.w3.org/2000/svg"></svg>').decode()
        fake_png='data:image/png;base64,'+base64.b64encode(b'<svg></svg>').decode()
        mime_mismatch='data:image/png;base64,'+base64.b64encode(self._make_jpeg(4,4)).decode()
        big_dims='data:image/png;base64,'+base64.b64encode(self._make_png(2000,10)).decode()
        big_bytes='data:image/png;base64,'+base64.b64encode(self._make_png(2,2,b'0'*(260*1024))).decode()
        for bad in (svg_url,fake_png,mime_mismatch,big_dims,big_bytes,'not-a-data-url','https://evil.invalid/logo.png'):
            self.req(a,'/api/logo',{'data':bad},code=400)
        # Remove logo -> fallback
        self.assertFalse(self.req(a,'/api/logo/delete',{})['business']['has_logo'])
        self.req(a,'/api/logo',code=404)
if __name__=='__main__':unittest.main(verbosity=2)
